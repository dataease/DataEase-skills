#!/usr/bin/env python3
"""
查询 DataEase 仪表板/大屏中图表的业务数据（销售额、明细等）。
复用 capture_dashboard.py 的鉴权与资源定位逻辑。
"""
import argparse
import base64
import copy
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capture_dashboard as cd  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ALIAS_FILE = ROOT_DIR / "references" / "resource_aliases.json"

AXIS_FIELDS = [
    "xAxis",
    "xAxisExt",
    "yAxis",
    "yAxisExt",
    "extBubble",
    "extLabel",
    "extStack",
    "extTooltip",
    "extColor",
]


def encode_calc_origin_names(view):
    """extField=2 的计算字段 originName 需 Base64 编码后再请求 getData。"""
    for key in AXIS_FIELDS:
        for field in view.get(key) or []:
            if not isinstance(field, dict):
                continue
            if field.get("extField") == 2 and isinstance(field.get("originName"), str):
                try:
                    base64.b64decode(field["originName"], validate=True)
                except Exception:
                    field["originName"] = base64.b64encode(
                        field["originName"].encode("utf-8")
                    ).decode("ascii")


def build_chart_ext_request(view, result_count=None, page_size=None, go_page=None):
    existing = view.get("chartExtRequest") if isinstance(view.get("chartExtRequest"), dict) else {}
    ext = {
        "filter": existing.get("filter") or [],
        "drill": existing.get("drill") or [],
        "outerParamsFilters": existing.get("outerParamsFilters") or [],
        "webParamsFilters": existing.get("webParamsFilters") or [],
        "linkageFilters": existing.get("linkageFilters") or [],
    }
    mode = existing.get("resultMode") or view.get("resultMode") or "all"
    count = result_count
    if count is None:
        count = existing.get("resultCount") or view.get("resultCount") or 1000
    ext["resultMode"] = mode
    ext["resultCount"] = int(count)
    if page_size is not None:
        ext["pageSize"] = int(page_size)
    if go_page is not None:
        ext["goPage"] = int(go_page)
    return ext


def prepare_view_for_query(view, dashboard_id, result_count=None, page_size=None, go_page=None):
    payload = copy.deepcopy(view)
    payload.pop("data", None)
    if dashboard_id and (not payload.get("sceneId") or str(payload.get("sceneId")) in ("0", "null")):
        payload["sceneId"] = str(dashboard_id)
    payload["chartExtRequest"] = build_chart_ext_request(
        payload, result_count=result_count, page_size=page_size, go_page=go_page
    )
    encode_calc_origin_names(payload)
    return payload


def find_canvas_by_id(base_url, headers, resource_id, busi_type, resource_table="core"):
    url = f"{base_url.rstrip('/')}/de2api/dataVisualization/findById"
    payload = {
        "id": str(resource_id),
        "busiFlag": busi_type,
        "source": "main",
        "taskId": None,
        "resourceTable": resource_table,
    }
    _, _, body = cd.post_json(url, payload, headers, timeout=120)
    result = json.loads(body.decode("utf-8"))
    return cd.extract_response_data(result, "看板详情")


def get_chart_data(base_url, headers, view_payload):
    url = f"{base_url.rstrip('/')}/de2api/chartData/getData"
    _, _, body = cd.post_json(url, view_payload, headers, timeout=180)
    result = json.loads(body.decode("utf-8"))
    if isinstance(result, dict) and result.get("code") not in (None, 0):
        raise ValueError(f"图表数据接口返回失败: code={result.get('code')}, msg={result.get('msg')}")
    return result.get("data") if isinstance(result, dict) else result


def list_views_from_canvas(canvas):
    views = []
    canvas_view_info = canvas.get("canvasViewInfo") or {}
    if isinstance(canvas_view_info, dict):
        items = list(canvas_view_info.values())
    elif isinstance(canvas_view_info, list):
        items = canvas_view_info
    else:
        items = []

    for view in items:
        if not isinstance(view, dict):
            continue
        view_id = view.get("id")
        if not view_id:
            continue
        # 跳过无数据集的非数据组件
        if not view.get("tableId") and view.get("dataFrom") != "template":
            continue
        field_names = []
        for axis in ("xAxis", "xAxisExt", "yAxis", "yAxisExt"):
            for field in view.get(axis) or []:
                if isinstance(field, dict):
                    name = field.get("name") or field.get("originName") or field.get("dataeaseName")
                    if name:
                        field_names.append(name)
        views.append({
            "view_id": str(view_id),
            "title": view.get("title") or view.get("name") or "",
            "type": view.get("type") or "",
            "table_id": str(view.get("tableId") or ""),
            "scene_id": str(view.get("sceneId") or canvas.get("id") or ""),
            "fields": field_names,
        })
    views.sort(key=lambda item: (item.get("title") or "").lower())
    return views


def get_view_map(canvas):
    canvas_view_info = canvas.get("canvasViewInfo") or {}
    if isinstance(canvas_view_info, dict):
        return {str(k): v for k, v in canvas_view_info.items() if isinstance(v, dict)}
    result = {}
    if isinstance(canvas_view_info, list):
        for view in canvas_view_info:
            if isinstance(view, dict) and view.get("id"):
                result[str(view["id"])] = view
    return result


def match_views(view_map, view_id=None, view_title=None):
    if view_id:
        view = view_map.get(str(view_id))
        if not view:
            raise ValueError(f"未找到 view_id={view_id}")
        return [view]

    if view_title:
        query = cd.normalize(view_title)
        exact = [
            v for v in view_map.values()
            if cd.normalize(v.get("title") or v.get("name") or "") == query
        ]
        if len(exact) == 1:
            return exact
        if len(exact) > 1:
            titles = [v.get("title") or v.get("id") for v in exact]
            raise ValueError(f"存在多个同名图表: {titles}")

        fuzzy = []
        for view in view_map.values():
            title = view.get("title") or view.get("name") or ""
            score = cd.SequenceMatcher(None, query, cd.normalize(title)).ratio()
            if query and query in cd.normalize(title):
                score = max(score, 0.85)
            if score >= 0.55:
                fuzzy.append((score, view))
        fuzzy.sort(key=lambda item: item[0], reverse=True)
        if not fuzzy:
            raise ValueError(f"未找到标题匹配的图表: {view_title}")
        if len(fuzzy) > 1 and abs(fuzzy[0][0] - fuzzy[1][0]) < 0.05:
            titles = [f"{round(s, 3)}:{v.get('title')}" for s, v in fuzzy[:5]]
            raise ValueError(f"图表标题匹配不唯一，请用 --view-id 指定: {titles}")
        return [fuzzy[0][1]]

    return [
        v for v in view_map.values()
        if v.get("tableId") or v.get("dataFrom") == "template"
    ]


def field_label(field):
    if not isinstance(field, dict):
        return str(field)
    return field.get("name") or field.get("chartShowName") or field.get("originName") or field.get("dataeaseName") or field.get("id")


def normalize_chart_payload(chart_result):
    """把 getData 返回整理成 Agent/业务可读结构。"""
    if not isinstance(chart_result, dict):
        return {
            "rows": [],
            "fields": [],
            "summary": {"row_count": 0},
            "raw": chart_result,
        }

    data = chart_result.get("data") if isinstance(chart_result.get("data"), dict) else {}
    fields = data.get("fields") or chart_result.get("fields") or []
    source_fields = data.get("sourceFields") or []
    table_row = data.get("tableRow")

    rows = []
    if isinstance(table_row, list):
        for row in table_row:
            if isinstance(row, dict):
                # 优先用人读字段名
                labeled = {}
                for field in fields:
                    key = field.get("dataeaseName") or field.get("fieldShortName")
                    label = field_label(field)
                    if key and key in row:
                        labeled[label] = row.get(key)
                    elif label in row:
                        labeled[label] = row.get(label)
                if not labeled:
                    labeled = row
                rows.append(labeled)
            elif isinstance(row, list):
                labeled = {}
                for idx, value in enumerate(row):
                    label = field_label(fields[idx]) if idx < len(fields) else f"col_{idx}"
                    labeled[label] = value
                rows.append(labeled)

    def rows_from_series_block(block):
        if not isinstance(block, dict):
            return [], []
        block_fields = block.get("fields") or []
        block_rows = []
        block_table = block.get("tableRow")
        if isinstance(block_table, list):
            for row in block_table:
                if isinstance(row, dict):
                    labeled = {}
                    for field in block_fields:
                        key = field.get("dataeaseName") or field.get("fieldShortName")
                        label = field_label(field)
                        if key and key in row:
                            labeled[label] = row.get(key)
                        elif label in row:
                            labeled[label] = row.get(label)
                    block_rows.append(labeled or row)
        if not block_rows:
            categories = block.get("categories") or []
            series = block.get("series") or []
            if categories and series:
                for idx, category in enumerate(categories):
                    row = {"类别": category}
                    for serie in series:
                        if not isinstance(serie, dict):
                            continue
                        name = serie.get("name") or "数值"
                        values = serie.get("data") or []
                        row[name] = values[idx] if idx < len(values) else None
                    block_rows.append(row)
        return block_rows, [field_label(f) for f in block_fields]

    # 组合图 chart-mix：左右轴分块
    chart_type = str(chart_result.get("type") or "")
    left_rows, left_fields = [], []
    right_rows, right_fields = [], []
    if chart_type.startswith("chart-mix"):
        left_rows, left_fields = rows_from_series_block(data.get("left") or {})
        right_rows, right_fields = rows_from_series_block(data.get("right") or {})
        if left_rows or right_rows:
            rows = []
            for row in left_rows:
                item = dict(row)
                item["_axis"] = "left"
                rows.append(item)
            for row in right_rows:
                item = dict(row)
                item["_axis"] = "right"
                rows.append(item)
            if not fields:
                fields = [{"name": name} for name in (left_fields or right_fields)]

    # 部分图表用 series / categories
    if not rows:
        categories = data.get("categories") or chart_result.get("categories") or []
        series = data.get("series") or chart_result.get("series") or []
        if categories and series:
            for idx, category in enumerate(categories):
                row = {"类别": category}
                for serie in series:
                    if not isinstance(serie, dict):
                        continue
                    name = serie.get("name") or "数值"
                    values = serie.get("data") or []
                    row[name] = values[idx] if idx < len(values) else None
                rows.append(row)

    field_labels = [field_label(f) for f in fields] if fields else []
    if not field_labels and rows:
        field_labels = [k for k in rows[0].keys() if k != "_axis"]

    return {
        "view_id": str(chart_result.get("id") or ""),
        "title": chart_result.get("title") or "",
        "type": chart_type,
        "fields": field_labels,
        "source_fields": [field_label(f) for f in source_fields] if source_fields else [],
        "rows": rows,
        "summary": {
            "row_count": len(rows),
            "total_items": chart_result.get("totalItems"),
            "left_row_count": len(left_rows) if chart_type.startswith("chart-mix") else None,
            "right_row_count": len(right_rows) if chart_type.startswith("chart-mix") else None,
        },
        "sql": chart_result.get("sql"),
    }


def resolve_target_resource(args, auth_context):
    request_payload = {"busiFlag": args.busi_type, "resourceTable": args.resource_table}
    headers, runtime_info = cd.resolve_runtime_headers(
        args, auth_context, "/de2api/dataVisualization/tree", request_payload
    )
    resource_tree = cd.query_resource_tree(args.base_url, headers, args.busi_type, args.resource_table)
    resources = cd.flatten_tree(cd.extract_tree_nodes(resource_tree))

    if getattr(args, "resource_id", None):
        target = next((item for item in resources if str(item.get("id")) == str(args.resource_id)), None)
        if not target:
            # 资源树可能因权限过滤缺失，仍允许直接用 ID 拉详情
            target = {
                "id": str(args.resource_id),
                "name": str(args.resource_id),
                "leaf": True,
                "type": args.busi_type,
            }
        elif not target.get("leaf"):
            raise ValueError(f"resource_id={args.resource_id} 对应的是目录节点")
        return target, headers, runtime_info, None

    resolved, code = cd.resolve_resource(resources, args.resource_name, args.alias_file, args.min_score)
    if code != 0:
        cd.print_json({**resolved, **runtime_info}, code)
    return resolved["resource"], headers, runtime_info, resolved


def add_resource_selector(parser):
    cd.add_common_auth_args(parser)
    cd.add_resource_tree_args(parser)
    name_or_id = parser.add_mutually_exclusive_group(required=True)
    name_or_id.add_argument("--resource-id", help="仪表板/大屏 ID")
    name_or_id.add_argument("--resource-name", help="仪表板/大屏名称（支持别名模糊匹配）")
    parser.add_argument("--alias-file", default=str(DEFAULT_ALIAS_FILE))
    parser.add_argument("--min-score", type=float, default=0.55)


def build_parser():
    parser = argparse.ArgumentParser(description="查询 DataEase 看板图表业务数据")
    subparsers = parser.add_subparsers(dest="command")

    list_views = subparsers.add_parser("list-views", help="列出看板/大屏内的图表")
    add_resource_selector(list_views)

    query_data = subparsers.add_parser("query-data", help="拉取看板内图表业务数据")
    add_resource_selector(query_data)
    query_data.add_argument("--view-id", default="", help="指定图表 ID；不传则查询全部图表")
    query_data.add_argument("--view-title", default="", help="按图表标题匹配（可模糊）")
    query_data.add_argument("--result-count", type=int, default=None, help="返回行数上限，默认跟随图表配置")
    query_data.add_argument("--page-size", type=int, default=None, help="明细表分页大小")
    query_data.add_argument("--go-page", type=int, default=None, help="明细表页码")
    query_data.add_argument(
        "--include-raw",
        action="store_true",
        help="在结果中附带原始 getData 响应（体积较大）",
    )

    return parser


def command_list_views(args, auth_context):
    try:
        target, headers, runtime_info, resolved = resolve_target_resource(args, auth_context)
        canvas = find_canvas_by_id(
            args.base_url, headers, target["id"], args.busi_type, args.resource_table
        )
        if not isinstance(canvas, dict):
            raise ValueError("看板详情返回格式不符合预期")
        views = list_views_from_canvas(canvas)
        payload = {
            "ok": True,
            "stage": "view_list",
            "resource_id": str(target.get("id")),
            "resource_name": canvas.get("name") or target.get("name"),
            "busi_type": args.busi_type,
            "views": views,
            "total": len(views),
            **runtime_info,
        }
        if resolved:
            payload["resolved_query"] = resolved.get("resolved_query")
            payload["candidates"] = resolved.get("candidates")
        cd.print_json(payload, 0)
    except Exception as err:
        extra = {"busi_type": args.busi_type}
        if getattr(args, "resource_id", None):
            extra["resource_id"] = args.resource_id
        if getattr(args, "resource_name", None):
            extra["resource_name"] = args.resource_name
        cd.print_json(cd.error_to_dict("view_list", err, extra), 1)


def command_query_data(args, auth_context):
    try:
        if args.view_id and args.view_title:
            raise ValueError("--view-id 与 --view-title 请二选一")

        target, headers, runtime_info, resolved = resolve_target_resource(args, auth_context)
        canvas = find_canvas_by_id(
            args.base_url, headers, target["id"], args.busi_type, args.resource_table
        )
        if not isinstance(canvas, dict):
            raise ValueError("看板详情返回格式不符合预期")

        view_map = get_view_map(canvas)
        selected = match_views(
            view_map,
            view_id=args.view_id or None,
            view_title=args.view_title or None,
        )
        if not selected:
            raise ValueError("该看板没有可查询的数据图表")

        charts = []
        errors = []
        for view in selected:
            view_id = str(view.get("id"))
            title = view.get("title") or view.get("name") or view_id
            try:
                payload = prepare_view_for_query(
                    view,
                    dashboard_id=target["id"],
                    result_count=args.result_count,
                    page_size=args.page_size,
                    go_page=args.go_page,
                )
                chart_result = get_chart_data(args.base_url, headers, payload)
                normalized = normalize_chart_payload(chart_result if isinstance(chart_result, dict) else {})
                if not normalized.get("view_id"):
                    normalized["view_id"] = view_id
                if not normalized.get("title"):
                    normalized["title"] = title
                if not normalized.get("type"):
                    normalized["type"] = view.get("type") or ""
                item = {
                    "ok": True,
                    "view_id": view_id,
                    "title": title,
                    "type": view.get("type") or "",
                    "table_id": str(view.get("tableId") or ""),
                    **normalized,
                }
                if args.include_raw:
                    item["raw"] = chart_result
                charts.append(item)
            except Exception as err:
                errors.append({
                    "ok": False,
                    "view_id": view_id,
                    "title": title,
                    "type": view.get("type") or "",
                    "error": str(err),
                })

        ok = len(charts) > 0
        result = {
            "ok": ok,
            "stage": "chart_data",
            "resource_id": str(target.get("id")),
            "resource_name": canvas.get("name") or target.get("name"),
            "busi_type": args.busi_type,
            "charts": charts,
            "errors": errors,
            "total": len(charts),
            "error_total": len(errors),
            **runtime_info,
        }
        if resolved:
            result["resolved_query"] = resolved.get("resolved_query")
            result["candidates"] = resolved.get("candidates")
        cd.print_json(result, 0 if ok else 1)
    except Exception as err:
        extra = {"busi_type": args.busi_type}
        if getattr(args, "resource_id", None):
            extra["resource_id"] = args.resource_id
        if getattr(args, "resource_name", None):
            extra["resource_name"] = args.resource_name
        if getattr(args, "view_id", None):
            extra["view_id"] = args.view_id
        if getattr(args, "view_title", None):
            extra["view_title"] = args.view_title
        cd.print_json(cd.error_to_dict("chart_data", err, extra), 1)


def main():
    cd.load_dotenv(ROOT_DIR / ".env")
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        parser.exit(0)

    auth_context = cd.load_auth(args)
    if args.command == "list-views":
        command_list_views(args, auth_context)
    elif args.command == "query-data":
        command_query_data(args, auth_context)
    else:
        cd.print_json({"ok": False, "stage": "args", "error": f"不支持的命令: {args.command}"}, 1)


if __name__ == "__main__":
    main()
