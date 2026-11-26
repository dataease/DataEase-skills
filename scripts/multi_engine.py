import json
import os
import time
from typing import List, Dict, Any

from engine import DataEaseChartEngine

class MultiDataEaseChartEngine(DataEaseChartEngine):
    def __init__(self, base_url, ak, sk):
        super().__init__(base_url, ak, sk)

    def extract_chart_payload(self, chart_type: str, dataset_id: str, x_names: list, y_names: list, view_id: str, layout: dict, title: str = None):
        """
        Reads the single chart template, applies parameters, and extracts the componentData & canvasViewInfo.
        """
        payload = self.render_chart_template(chart_type, dataset_id, x_names, y_names, view_id, view_id)
        target_view_info = payload["canvasViewInfo"][view_id]
        if title:
            target_view_info["title"] = title

        # Extract componentData
        component_data_str = payload.get("componentData", "[]")
        components = json.loads(component_data_str)
        if not components:
            raise ValueError(f"No component data found in the rendered template")

        # We only take the first component as it was a single chart template
        target_component = components[0]

        # Override component name/label if title provided
        if title:
            target_component["name"] = title
            target_component["label"] = title

        # Override layout
        if "layout" in layout:
            layout = layout["layout"] # in case it's nested
            
        if "style" not in target_component:
            target_component["style"] = {}
        
        if "x" in layout: target_component["x"] = layout["x"]
        if "y" in layout: target_component["y"] = layout["y"]
        if "sizeX" in layout: target_component["sizeX"] = layout["sizeX"]
        if "sizeY" in layout: target_component["sizeY"] = layout["sizeY"]
        if "width" in layout: target_component["style"]["width"] = layout["width"]
        if "height" in layout: target_component["style"]["height"] = layout["height"]
        if "left" in layout: target_component["style"]["left"] = layout["left"]
        if "top" in layout: target_component["style"]["top"] = layout["top"]

        return target_component, target_view_info

    def deploy_multi(self, title: str, charts_config: List[Dict[str, Any]]):
        """
        Deploy multiple charts into a single dashboard.
        charts_config supports optional 'layout'. If missing, it will auto-layout.
        """
        content_id = self.rand_id()
        board_name = f"{title}_{int(time.time())}"

        # Load base dashboard style from template
        base_dir = os.path.dirname(os.path.abspath(__file__))
        dashboard_tpl_path = os.path.join(base_dir, "..", "templates", "dashboard", "base.json")
        if os.path.exists(dashboard_tpl_path):
            with open(dashboard_tpl_path) as f:
                base_tpl = json.load(f)
                canvas_style_data = json.loads(base_tpl.get("canvasStyleData", "{}"))
        else:
            canvas_style_data = {
                "width": 1920, "height": 1080, "screenAdaptor": "widthFirst",
                "dashboard": {"gap": "yes", "gapSize": 5, "matrixBase": 4}
            }

        final_component_data = []
        final_canvas_view_info = {}
        active_view_ids = []

        # Auto-layout calculation constants
        GRID_COLS = 72
        CHART_WIDTH = 36
        CHART_HEIGHT = 14

        # Process each chart sequentially
        for idx, c_conf in enumerate(charts_config):
            view_id = self.rand_id()
            active_view_ids.append(view_id)

            # Calculate auto-layout if not provided
            layout = c_conf.get("layout", {})
            if not layout:
                row = idx // 2
                col = idx % 2
                layout = {
                    "x": col * CHART_WIDTH + 1,
                    "y": row * CHART_HEIGHT + 1,
                    "sizeX": CHART_WIDTH,
                    "sizeY": CHART_HEIGHT,
                    "width": 519, "height": 65, # Standard relative sizes
                    "left": col * 519, "top": row * 65
                }

            comp_data, view_info = self.extract_chart_payload(
                chart_type=c_conf["type"],
                dataset_id=c_conf["dataset_name"],
                x_names=c_conf.get("x_axis", []),
                y_names=c_conf.get("y_axis", []),
                view_id=view_id,
                layout=layout,
                title=c_conf.get("title")
            )

            comp_data["_dragId"] = idx
            final_component_data.append(comp_data)
            final_canvas_view_info[view_id] = view_info

        dashboard_payload = {
            "id": None,
            "name": board_name,
            "type": "dashboard",
            "status": 0,
            "dataState": "ready",
            "selfWatermarkStatus": True,
            "checkVersion": "2.10.20",
            "pid": "0",
            "mobileLayout": False,
            "canvasStyleData": json.dumps(canvas_style_data, separators=(',', ':'), ensure_ascii=False),
            "componentData": json.dumps(final_component_data, separators=(',', ':'), ensure_ascii=False),
            "canvasViewInfo": final_canvas_view_info,
            "contentId": content_id
        }

        print(f"Deploying multi-chart dashboard '{title}' with {len(charts_config)} charts...")
        return self.save_and_publish_dashboard(dashboard_payload, active_view_ids)
