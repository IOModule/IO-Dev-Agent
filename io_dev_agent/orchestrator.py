"""Lead Orchestrator Agent — Coordinates Dev Library, Pinout Scout, Board Artist,
Wire Architect, Code Generator, Project Persistence, and Landscape PDF Publisher.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .code_gen import generate_pin_code
from .library import DevLibrary
from .models import PROJECTS_DIR, ensure_dirs, make_empty_project, slugify
from .pdf_exporter import export_landscape_pdf
from .pinout_scout import PinoutScout
from .seed_library import seed_starter_library
from .wire_architect import WireArchitect


class OrchestratorAgent:
    """Top-level multi-agent coordinator for IO Dev Agent."""

    def __init__(self, library: DevLibrary | None = None):
        ensure_dirs()
        self.library = library or DevLibrary()
        seed_starter_library(self.library, overwrite=False)
        self.scout = PinoutScout(self.library)
        self.architect = WireArchitect(self.library)

    # ---- Step 1: Project Creation & Component Sourcing ----
    def create_project(
        self,
        project_name: str,
        component_specs: list[dict[str, str]] | None = None,
        *,
        wiring_text: str = "",
        auto_suggest: bool = False,
        author: str = "",
        use_ollama: bool | None = None,
        ollama_model: str | None = None,
    ) -> dict[str, Any]:
        """End-to-end project builder:
        1. Initialize project with name
        2. Ensure every requested component exists in Dev/ (cache-first, scout if new)
        3. Arrange components neatly on the canvas (MCU left/center, accessories right)
        4. Apply text wiring and/or auto-suggest wiring
        5. Run Electrical Rules Check (ERC) and generate starter code
        """
        project = make_empty_project(project_name, author=author)
        scout_report: list[dict[str, Any]] = []
        used_labels: set[str] = set()

        for item in component_specs or []:
            query = item.get("query") or item.get("name") or item.get("dev_id") or ""
            if not query.strip():
                continue
            res = self.scout.ensure_component(
                query,
                use_ollama=use_ollama,
                ollama_model=ollama_model,
            )
            spec = res["spec"]
            scout_report.append(
                {
                    "query": query,
                    "dev_id": spec["id"],
                    "name": spec["name"],
                    "status": res["status"],
                    "source": res["source"],
                }
            )
            desired_label = (item.get("label") or spec.get("default_label") or spec["id"].upper()[:6]).strip()
            label = desired_label
            suffix = 2
            while label in used_labels:
                label = f"{desired_label}{suffix}"
                suffix += 1
            used_labels.add(label)

            cs = spec.get("canvas_size") or {"width": 160, "height": 140}
            project["components"].append(
                {
                    "label": label,
                    "dev_id": spec["id"],
                    "x": 100,
                    "y": 100,
                    "rotation": 0,
                    "width": cs.get("width", 160),
                    "height": cs.get("height", 140),
                }
            )

        wire_report: dict[str, Any] = {"added": [], "errors": [], "explanations": []}
        if wiring_text.strip():
            parsed = self.architect.parse_wiring_text(project, wiring_text)
            wire_report["added"].extend(parsed["added"])
            wire_report["errors"].extend(parsed["errors"])
        if auto_suggest:
            sugg = self.architect.auto_suggest_wiring(project, replace_existing=False)
            wire_report["added"].extend(sugg["wires"])
            wire_report["explanations"].extend(sugg["explanations"])

        # Arrange AFTER wiring so each accessory sits directly across from its MCU signal pins!
        self.auto_arrange_layout(project)

        erc = self.architect.run_erc(project)
        code = generate_pin_code(project, self.library)
        saved_path = self.save_project(project)

        return {
            "project": project,
            "project_path": str(saved_path),
            "scout_report": scout_report,
            "wire_report": wire_report,
            "erc": erc,
            "code": code,
        }

    def parse_component_prompt(self, text: str) -> list[dict[str, str]]:
        """Parse comma/newline lists like:
            esp32 c3 as C3, dht22 as TEMP, buzzer as Bzr, oled
        """
        items: list[dict[str, str]] = []
        for chunk in re.split(r"[\n,;]+", text):
            chunk = chunk.strip()
            if not chunk:
                continue
            m = re.match(r"^(.*?)\s+(?:as|=|:)\s+([A-Za-z0-9_\-]+)$", chunk, flags=re.IGNORECASE)
            if m:
                items.append({"query": m.group(1).strip(), "label": m.group(2).strip()})
            else:
                items.append({"query": chunk, "label": ""})
        return items

    def auto_arrange_layout(self, project: dict[str, Any]) -> None:
        """Wire-aware clean student layout:
        - Places the primary MCU in the center with wide open wiring corridors on both sides.
        - Inspects signal wires to put left-pin accessories on the LEFT and right-pin
          accessories on the RIGHT, sorted top-to-bottom by their MCU pin Y order!
        """
        mcus = []
        others = []
        spec_by_label: dict[str, dict[str, Any]] = {}
        for c in project.get("components", []):
            spec = self.library.get(c["dev_id"])
            if spec:
                spec_by_label[c["label"]] = spec
            if spec and spec.get("category") == "mcu":
                mcus.append(c)
            else:
                others.append(c)

        if not mcus:
            for idx, o in enumerate(others):
                o["x"] = 80 + (idx % 3) * 290
                o["y"] = 80 + (idx // 3) * 220
            return

        primary_mcu = mcus[0]
        mcu_lbl = primary_mcu["label"]
        mcu_spec = spec_by_label.get(mcu_lbl, {})

        # Score each accessory by which side of the MCU its SIGNAL pins connect to, and their avg ny
        side_scores: dict[str, tuple[str, float]] = {}
        for o in others:
            olbl = o["label"]
            left_nys: list[float] = []
            right_nys: list[float] = []
            for w in project.get("wires", []):
                if w["from_c"] == mcu_lbl and w["to_c"] == olbl:
                    mp = self.library.resolve_pin(mcu_spec, w["from_p"])
                elif w["to_c"] == mcu_lbl and w["from_c"] == olbl:
                    mp = self.library.resolve_pin(mcu_spec, w["to_p"])
                else:
                    continue
                if not mp:
                    continue
                if (mp.get("type") or "").lower() in ("power", "gnd"):
                    continue
                side = (mp.get("side") or "right").lower()
                ny = float(mp.get("ny", 0.5))
                if side == "left":
                    left_nys.append(ny)
                else:
                    right_nys.append(ny)

            if left_nys or right_nys:
                if len(left_nys) >= len(right_nys):
                    side_scores[olbl] = ("left", sum(left_nys) / len(left_nys))
                else:
                    side_scores[olbl] = ("right", sum(right_nys) / len(right_nys))

        left_items: list[tuple[float, dict[str, Any]]] = []
        right_items: list[tuple[float, dict[str, Any]]] = []
        unwired: list[dict[str, Any]] = []
        for o in others:
            if o["label"] in side_scores:
                s, avg_ny = side_scores[o["label"]]
                (left_items if s == "left" else right_items).append((avg_ny, o))
            else:
                unwired.append(o)

        for o in unwired:
            if len(left_items) <= len(right_items):
                left_items.append((0.9, o))
            else:
                right_items.append((0.9, o))

        # Sort top-to-bottom matching MCU pin order -> eliminates wire crossings!
        left_items.sort(key=lambda t: t[0])
        right_items.sort(key=lambda t: t[0])

        # Compute column heights and center everything vertically
        v_gap = 78
        left_h = sum(int(o.get("height", 145)) for _, o in left_items) + max(0, len(left_items) - 1) * v_gap
        right_h = sum(int(o.get("height", 145)) for _, o in right_items) + max(0, len(right_items) - 1) * v_gap
        mcu_total_h = sum(int(m.get("height", 220)) for m in mcus) + max(0, len(mcus) - 1) * 70
        total_h = max(left_h, right_h, mcu_total_h, 360)

        # Wide 220px corridors between columns so every wire gets its own dedicated lane!
        left_max_w = max([int(o.get("width", 160)) for _, o in left_items], default=160)
        mcu_max_w = max([int(m.get("width", 190)) for m in mcus], default=190)
        corridor_w = 230

        left_x = 60
        mcu_x = left_x + left_max_w + corridor_w
        right_x = mcu_x + mcu_max_w + corridor_w

        cur_y = 60 + (total_h - left_h) // 2
        for _, o in left_items:
            o["x"] = left_x + (left_max_w - int(o.get("width", 160)))  # Align right edges cleanly to corridor
            o["y"] = cur_y
            cur_y += int(o.get("height", 145)) + v_gap

        cur_y = 60 + (total_h - mcu_total_h) // 2
        for m in mcus:
            m["x"] = mcu_x
            m["y"] = cur_y
            cur_y += int(m.get("height", 220)) + 70

        cur_y = 60 + (total_h - right_h) // 2
        for _, o in right_items:
            o["x"] = right_x
            o["y"] = cur_y
            cur_y += int(o.get("height", 145)) + v_gap

    # ---- Persistence ----
    def save_project(self, project: dict[str, Any]) -> Path:
        ensure_dirs()
        slug = slugify(project.get("project_name") or project.get("slug") or "untitled")
        project["slug"] = slug
        pdir = PROJECTS_DIR / slug
        pdir.mkdir(parents=True, exist_ok=True)
        pfile = pdir / "project.json"
        pfile.write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")
        return pfile

    def load_project(self, slug_or_path: str) -> dict[str, Any] | None:
        p = Path(slug_or_path)
        if not p.exists():
            p = PROJECTS_DIR / slugify(slug_or_path) / "project.json"
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def list_projects(self) -> list[dict[str, Any]]:
        ensure_dirs()
        out = []
        for child in sorted(PROJECTS_DIR.iterdir()):
            pf = child / "project.json"
            if child.is_dir() and pf.exists():
                try:
                    data = json.loads(pf.read_text(encoding="utf-8"))
                    out.append(
                        {
                            "slug": data.get("slug", child.name),
                            "project_name": data.get("project_name", child.name),
                            "component_count": len(data.get("components", [])),
                            "wire_count": len(data.get("wires", [])),
                        }
                    )
                except Exception:
                    continue
        return out

    def export_project_pdf(self, project: dict[str, Any], out_path: Path | str | None = None) -> Path:
        slug = slugify(project.get("project_name") or "project")
        target = Path(out_path) if out_path else (PROJECTS_DIR / slug / f"{slug}_landscape.pdf")
        export_landscape_pdf(project, output_path=target, library=self.library)
        return target
