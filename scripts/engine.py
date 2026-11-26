import json
import os
import random
import re
import time

# Local SDK client
from client import DataEaseClient

class DataEaseChartEngine:
    def __init__(self, base_url, ak, sk):
        self.client = DataEaseClient(base_url, ak, sk)
        self.base_url = base_url.rstrip('/')

    def resolve_dataset_id(self, name_or_id):
        """Resolve dataset name to ID using /datasetTree/tree if needed"""
        if str(name_or_id).isdigit() and len(str(name_or_id)) > 10:
            return name_or_id

        resp = self.client.post("/datasetTree/tree", {"busiFlag": "dataset"}, timeout=30)

        if resp.status_code != 200:
            raise Exception(f"Failed to fetch dataset tree: {resp.text}")

        nodes = resp.json().get('data', [])

        def find_in_tree(items, target_name):
            for item in items:
                if item.get('name') == target_name:
                    return item.get('id')
                children = item.get('children', [])
                if children:
                    found = find_in_tree(children, target_name)
                    if found: return found
            return None

        dataset_id = find_in_tree(nodes, name_or_id)
        if not dataset_id:
            raise ValueError(f"Dataset '{name_or_id}' not found in DataEase")

        return dataset_id

    def get_dataset_ctx(self, dataset_name_or_id, x_names, y_names):
        """Fetch dataset metadata and build rendering context"""
        dataset_id = self.resolve_dataset_id(dataset_name_or_id)

        resp = self.client.post(f"/datasetTree/details/{dataset_id}", timeout=30)
        data = resp.json().get("data") if resp.ok else None
        fields = data.get("allFields") if isinstance(data, dict) else None
        if not fields:
            resp = self.client.post(f"/datasetField/listByDatasetGroup/{dataset_id}", timeout=30)
            resp.raise_for_status()
            fields = resp.json().get("data")

        if not fields:
            raise ValueError(f"No fields found for dataset {dataset_id}")

        f_map = {f['name']: f for f in fields}

        # Get table/datasource IDs from the first field (they should be common)
        datasource_id = fields[0].get('datasourceId', "")
        table_id = fields[0].get('datasetTableId', "")

        ctx = {
            "DATASET_GROUP_ID": dataset_id,
            "DATASOURCE_ID": datasource_id,
            "DATASET_TABLE_ID": table_id,
            "XAXIS_FIELDS": [],
        }

        # Map axis fields (supports multi-measure if needed)
        for i, name in enumerate(x_names):
            suffix = "" if i == 0 else str(i+1)
            f = f_map.get(name)
            if not f: raise ValueError(f"X-Axis Field '{name}' not found")
            ctx[f"XAXIS{suffix}_FIELD_ID"] = f['id']
            ctx[f"XAXIS{suffix}_DE_NAME"] = f['dataeaseName']
            ctx["XAXIS_FIELDS"].append(f)

        for i, name in enumerate(y_names):
            suffix = "" if i == 0 else str(i+1)
            f = f_map.get(name)
            if not f: raise ValueError(f"Y-Axis Field '{name}' not found")
            ctx[f"YAXIS{suffix}_FIELD_ID"] = f['id']
            ctx[f"YAXIS{suffix}_DE_NAME"] = f['dataeaseName']
            ctx[f"YAXIS{suffix}_SERIES_ID"] = f"{f['id']}-yAxis"

            # Additional keys for deep parameterization
            if i == 0:
                ctx["YAXIS_FIELD_ID"] = f['id']
                ctx["YAXIS_DE_NAME"] = f['dataeaseName']
                ctx["YAXIS_SERIES_ID"] = f"{f['id']}-yAxis"
            elif i == 1:
                ctx["YAXIS2_FIELD_ID"] = f['id']
                ctx["YAXIS2_DE_NAME"] = f['dataeaseName']
                ctx["YAXIS2_SERIES_ID"] = f"{f['id']}-yAxis"

        return ctx

    def render_chart_template(self, chart_type, dataset_id, x_names, y_names, view_id, content_id):
        if chart_type == "table_info" and not x_names:
            raise ValueError("Detail tables require at least one column in x_axis")

        base_dir = os.path.dirname(os.path.abspath(__file__))
        tpl_dir = os.path.join(base_dir, "..", "templates", f"chart_{chart_type}")

        if not os.path.exists(tpl_dir):
            raise FileNotFoundError(f"Template directory {tpl_dir} not found")

        with open(os.path.join(tpl_dir, "template.j2"), encoding="utf-8") as f:
            template_str = f.read()
        with open(os.path.join(tpl_dir, "params.json"), encoding="utf-8") as f:
            raw_params = json.load(f)

        def flatten_dict(d):
            items = {}
            for k, v in d.items():
                if isinstance(v, dict):
                    items.update(flatten_dict(v))
                elif not k.startswith("_"):
                    items[k] = v
            return items

        dataset_ctx = self.get_dataset_ctx(dataset_id, x_names, y_names)
        ctx = flatten_dict(raw_params)
        ctx.update(dataset_ctx)
        ctx.update({"VIEW_ID": view_id, "CONTENT_ID": content_id, "SCENE_ID": "0"})

        def rep(m):
            k = m.group(1).strip()
            if k in ctx:
                return str(ctx[k])
            return m.group(0) # Keep placeholder if not found

        rendered = re.sub(r"\{\{\s*(\w+)\s*\}\}", rep, template_str)
        payload = json.loads(rendered)
        view_info = payload["canvasViewInfo"][view_id]

        if chart_type == "table_info":
            column_defaults = view_info["xAxis"][0]
            view_info["xAxis"] = [
                {
                    **column_defaults,
                    **field,
                    "fieldShortName": field.get("fieldShortName") or field["dataeaseName"],
                    "summary": "count" if field["deType"] in (0, 1, 7) else "sum",
                }
                for field in dataset_ctx["XAXIS_FIELDS"]
            ]
        else:
            self.update_chart_field_names(view_info, dataset_ctx, x_names, y_names)
        return payload

    @staticmethod
    def update_chart_field_names(view_info, dataset_ctx, x_names, y_names):
        def deep_update_field_names(obj, target_id, new_name):
            if isinstance(obj, dict):
                if str(obj.get("id")) == str(target_id):
                    obj["name"] = new_name
                    if "description" in obj:
                        obj["description"] = new_name
                    if "originName" in obj:
                        obj["originName"] = new_name
                    if "dbFieldName" in obj:
                        obj["dbFieldName"] = None
                    for key in ("optionLabel", "optionShowName"):
                        if key in obj:
                            _, delimiter, suffix = obj[key].partition("(")
                            obj[key] = new_name + delimiter + suffix
                for value in obj.values():
                    deep_update_field_names(value, target_id, new_name)
            elif isinstance(obj, list):
                for item in obj:
                    deep_update_field_names(item, target_id, new_name)

        for axis, names in (("X", x_names), ("Y", y_names)):
            for i, name in enumerate(names):
                suffix = "" if i == 0 else str(i + 1)
                field_id = dataset_ctx[f"{axis}AXIS{suffix}_FIELD_ID"]
                deep_update_field_names(view_info, field_id, name)

        def replace_sample_names(obj, replacements):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if isinstance(value, str):
                        for sample, name in replacements:
                            if sample in value:
                                obj[key] = value.replace(sample, name)
                    else:
                        replace_sample_names(value, replacements)
            elif isinstance(obj, list):
                for item in obj:
                    replace_sample_names(item, replacements)

        if x_names and y_names:
            replace_sample_names(view_info, (("访问平台", x_names[0]), ("访问次数", y_names[0]), ("浏览量", y_names[0])))

    def deploy(self, chart_type, title, dataset_id, x_names, y_names, layout=None):
        view_id, content_id = self.rand_id(), self.rand_id()
        payload = self.render_chart_template(chart_type, dataset_id, x_names, y_names, view_id, content_id)
        board_name = f"{title}_{int(time.time())}"
        payload["canvasViewInfo"][view_id]["title"] = title

        # If layout is provided, override it in componentData
        if "componentData" in payload:
            components = json.loads(payload["componentData"])
            if components:
                target = components[0]
                # Update component name to title
                target["name"] = title
                target["label"] = title

                # 单图表模式：充满整个画布
                if layout is None and len(components) == 1:
                    # DataEase 单图表网格 72x36，让图表充满整个画布
                    target["x"] = 1
                    target["y"] = 1
                    target["sizeX"] = 72
                    target["sizeY"] = 36
                    if "style" not in target:
                        target["style"] = {}
                    target["style"]["width"] = 1920
                    target["style"]["height"] = 1080
                    target["style"]["left"] = 0
                    target["style"]["top"] = 0
                elif layout:
                    if "x" in layout: target["x"] = layout["x"]
                    if "y" in layout: target["y"] = layout["y"]
                    if "sizeX" in layout: target["sizeX"] = layout["sizeX"]
                    if "sizeY" in layout: target["sizeY"] = layout["sizeY"]
                    if "style" not in target: target["style"] = {}
                    if "width" in layout: target["style"]["width"] = layout["width"]
                    if "height" in layout: target["style"]["height"] = layout["height"]
                    if "left" in layout: target["style"]["left"] = layout["left"]
                    if "top" in layout: target["style"]["top"] = layout["top"]
                payload["componentData"] = json.dumps(components, separators=(',', ':'), ensure_ascii=False)

        # Ensure canvasStyleData is also compact
        if "canvasStyleData" in payload:
            style = json.loads(payload["canvasStyleData"])
            payload["canvasStyleData"] = json.dumps(style, separators=(',', ':'), ensure_ascii=False)

        payload.update({
            "id": None,
            "name": board_name,
            "type": "dashboard",
            "status": 0,
            "dataState": "ready",
            "selfWatermarkStatus": True,
            "checkVersion": "2.10.20",
            "pid": "0",
            "mobileLayout": False
        })

        print(f"Deploying chart '{title}' (Type: {chart_type})...")
        return self.save_and_publish_dashboard(payload, [view_id])

    def save_and_publish_dashboard(self, payload, active_view_ids):
        def post_dashboard_command(command, body):
            response = self.client.post(f"/dataVisualization/{command}", body, timeout=30)
            try:
                result = response.json() if response.content else {}
            except ValueError as exc:
                response.raise_for_status()
                raise RuntimeError(f"{command} returned an invalid JSON response") from exc
            if not isinstance(result, dict):
                raise RuntimeError(f"{command} returned an unexpected response")
            if not response.ok or result.get("code", 0) not in (0, "0"):
                message = result.get("msg") or response.reason
                raise RuntimeError(f"{command} failed: {message}")
            return result.get("data")

        dashboard_id = post_dashboard_command("saveCanvas", payload)
        if not str(dashboard_id).isdigit():
            raise RuntimeError("saveCanvas did not return a dashboard ID")

        post_dashboard_command(
            "updatePublishStatus",
            {
                "id": str(dashboard_id),
                "name": payload["name"],
                "activeViewIds": active_view_ids,
                "status": 1,
                "type": "dashboard",
                "mobileLayout": payload["mobileLayout"],
            },
        )

        return str(dashboard_id), f"{self.base_url}/#/preview?dvId={dashboard_id}&dvType=dashboard&ignoreParams=true"

    @staticmethod
    def rand_id():
        return str(int(time.time() * 1000) + random.randint(1000, 9999))
