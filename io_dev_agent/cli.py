"""Command-Line Interface for IO Dev Agent (usable standalone OR by Antigravity subagents)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .orchestrator import OrchestratorAgent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="io-dev-agent",
        description="IO Dev Agent — Multi-Agent Electronics Library, Wiring Mapper & Landscape PDF Studio",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # list-dev
    sub.add_parser("list-dev", help="List all components cached in Dev/")

    # scout
    p_scout = sub.add_parser("scout", help="Find in Dev/ (cache-first) or research & add a new component")
    p_scout.add_argument("query", help="Component name (e.g. 'ESP32-C3', 'BME280', 'HC-SR04')")
    p_scout.add_argument("--refresh", action="store_true", help="Force re-research even if cached")

    # add-spec (used by Antigravity subagents!)
    p_add = sub.add_parser("add-spec", help="Ingest a verified component spec JSON, draw SVG, and save to Dev/")
    p_add.add_argument("spec_json", help="Path to JSON file (or '-' for stdin)")

    # new-project
    p_new = sub.add_parser("new-project", help="Create a project from components, optional wiring, and export PDF")
    p_new.add_argument("--name", required=True, help="Project name")
    p_new.add_argument("--components", required=True, help="Comma list, e.g. 'esp32 c3 as C3, dht22 as TEMP, buzzer as Bzr'")
    p_new.add_argument("--wires", default="", help="Optional newline or ';' separated wiring lines")
    p_new.add_argument("--auto-wire", action="store_true", help="Auto-suggest safe wiring for remaining accessories")
    p_new.add_argument("--pdf", action="store_true", help="Export Landscape PDF immediately")
    p_new.add_argument("--open-gui", action="store_true", help="Launch local Web GUI after creating project")

    # check-erc
    p_erc = sub.add_parser("check-erc", help="Run Electrical Rules Check on a saved project")
    p_erc.add_argument("project", help="Project slug or path to project.json")

    # export-pdf
    p_pdf = sub.add_parser("export-pdf", help="Export a saved project to A4 Landscape PDF")
    p_pdf.add_argument("project", help="Project slug or path to project.json")
    p_pdf.add_argument("--out", default="", help="Optional output PDF file path")

    # gui
    p_gui = sub.add_parser("gui", help="Launch the local Web GUI studio")
    p_gui.add_argument("--port", type=int, default=8765, help="Local port (default: 8765)")
    p_gui.add_argument("--project", default="", help="Optional project slug to open automatically")
    p_gui.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")

    args = parser.parse_args(argv)
    orch = OrchestratorAgent()

    if args.cmd == "list-dev":
        items = orch.library.list_components()
        print(f"Dev Library ({len(items)} components):")
        for it in items:
            v = "OK" if it["verified"] else "DRAFT"
            print(f"  - [{it['category']:9s}] {it['id']:22s} ({it['default_label']:5s}) | {it['name']} | {it['pin_count']} pins [{v}]")
        return 0

    if args.cmd == "scout":
        res = orch.scout.ensure_component(args.query, force_refresh=args.refresh)
        spec = res["spec"]
        print(json.dumps({"status": res["status"], "source": res["source"], "id": spec["id"], "name": spec["name"], "pins": len(spec.get("pins", []))}, indent=2))
        return 0

    if args.cmd == "add-spec":
        raw = sys.stdin.read() if args.spec_json == "-" else Path(args.spec_json).read_text(encoding="utf-8")
        spec = json.loads(raw)
        saved = orch.scout.ingest_spec(spec)
        print(json.dumps({"saved": saved["id"], "name": saved["name"], "pins": len(saved.get("pins", [])), "drawing": saved.get("drawing_file")}, indent=2))
        return 0

    if args.cmd == "new-project":
        comp_list = orch.parse_component_prompt(args.components)
        wire_lines = args.wires.replace(";", "\n")
        result = orch.create_project(
            args.name,
            comp_list,
            wiring_text=wire_lines,
            auto_suggest=args.auto_wire,
        )
        print(f"Project saved: {result['project_path']}")
        print("Components:")
        for s in result["scout_report"]:
            print(f"  - {s['name']} ({s['dev_id']}) -> {s['status']} [{s['source']}]")
        print(f"Wires added: {len(result['wire_report']['added'])}")
        for err in result["wire_report"]["errors"]:
            print(f"  ! Wire parse error: {err}")
        erc = result["erc"]
        print(f"ERC: {erc['counts']['errors']} errors, {erc['counts']['warnings']} warnings, {erc['counts']['tips']} tips")
        if args.pdf:
            pdf_path = orch.export_project_pdf(result["project"])
            print(f"Landscape PDF exported: {pdf_path}")
        if args.open_gui:
            from .server import run_server
            run_server(port=8765, initial_project=result["project"]["slug"], open_browser=True)
        return 0

    if args.cmd == "check-erc":
        proj = orch.load_project(args.project)
        if not proj:
            print(f"Project not found: {args.project}", file=sys.stderr)
            return 1
        print(json.dumps(orch.architect.run_erc(proj), indent=2))
        return 0

    if args.cmd == "export-pdf":
        proj = orch.load_project(args.project)
        if not proj:
            print(f"Project not found: {args.project}", file=sys.stderr)
            return 1
        pdf_path = orch.export_project_pdf(proj, out_path=args.out or None)
        print(f"Landscape PDF saved: {pdf_path}")
        return 0

    if args.cmd == "gui":
        from .server import run_server
        run_server(port=args.port, initial_project=args.project or None, open_browser=not args.no_browser)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
