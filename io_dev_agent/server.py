"""Local HTTP + JSON API Server for IO Dev Agent Web GUI Studio.

Uses Python's built-in ThreadingHTTPServer (zero external framework dependencies).
"""

from __future__ import annotations

import json
import mimetypes
import platform
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .code_gen import generate_pin_code
from .models import WEB_DIR, save_local_settings, slugify
from .orchestrator import OrchestratorAgent
from .pdf_exporter import export_landscape_pdf


class _APIHandler(BaseHTTPRequestHandler):
    orch: OrchestratorAgent = None  # type: ignore[assignment]
    initial_project: str | None = None

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console quiet except errors
        return

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        # ---- API Routes ----
        if path == "/api/health":
            return self._send_json({"ok": True, "initial_project": self.initial_project})

        if path == "/api/system/info":
            return self._send_json(
                {
                    "os": f"{platform.system()} {platform.release()}",
                    "machine": platform.machine(),
                    "python": platform.python_version(),
                }
            )

        if path == "/api/ai/settings":
            return self._send_json(self.orch.scout.get_ollama_status())

        if path == "/api/dev/all-specs":
            specs = []
            for item in self.orch.library.list_components():
                sp = self.orch.library.get(item["id"])
                if sp:
                    specs.append(sp)
            return self._send_json({"specs": specs})

        if path == "/api/dev":
            q = qs.get("q", [""])[0]
            cat = qs.get("category", ["all"])[0]
            items = self.orch.library.search(q) if q else self.orch.library.list_components(cat)
            if q and cat and cat.lower() != "all":
                items = [i for i in items if i.get("category", "").lower() == cat.lower()]
            return self._send_json({"components": items})

        if path.startswith("/api/dev/") and path.endswith("/svg"):
            dev_id = path[len("/api/dev/") : -len("/svg")].strip("/")
            svg = self.orch.library.get_svg(dev_id)
            if svg is None:
                return self._send_json({"error": "SVG not found"}, status=404)
            return self._send_bytes(svg.encode("utf-8"), "image/svg+xml; charset=utf-8")

        if path.startswith("/api/dev/"):
            dev_id = path[len("/api/dev/") :].strip("/")
            spec = self.orch.library.get(dev_id)
            if not spec:
                return self._send_json({"error": "Component not found"}, status=404)
            return self._send_json({"spec": spec})

        if path == "/api/projects":
            return self._send_json({"projects": self.orch.list_projects()})

        if path.startswith("/api/projects/"):
            slug = path[len("/api/projects/") :].strip("/")
            proj = self.orch.load_project(slug)
            if not proj:
                return self._send_json({"error": "Project not found"}, status=404)
            return self._send_json({"project": proj})

        # ---- Static Web Assets ----
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        asset = (WEB_DIR / rel).resolve()
        if not str(asset).startswith(str(WEB_DIR.resolve())) or not asset.is_file():
            return self._send_json({"error": "Not found"}, status=404)
        ctype, _ = mimetypes.guess_type(str(asset))
        return self._send_bytes(asset.read_bytes(), ctype or "application/octet-stream")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"error": f"Invalid JSON: {exc}"}, status=400)

        try:
            if path == "/api/ai/settings":
                save_local_settings(body)
                return self._send_json(self.orch.scout.get_ollama_status())

            if path == "/api/dev/scout":
                query = (body.get("query") or "").strip()
                if not query:
                    return self._send_json({"error": "Query is required"}, status=400)
                use_ollama = body.get("use_ollama")
                ollama_model = body.get("ollama_model")
                res = self.orch.scout.ensure_component(
                    query,
                    force_refresh=bool(body.get("force_refresh", False)),
                    save=bool(body.get("save", True)),
                    use_ollama=None if use_ollama is None else bool(use_ollama),
                    ollama_model=ollama_model if isinstance(ollama_model, str) else None,
                )
                return self._send_json(res)

            if path == "/api/dev/preview-svg":
                spec = body.get("spec")
                if not isinstance(spec, dict):
                    return self._send_json({"error": "spec object required"}, status=400)
                from .board_artist import generate_board_svg
                svg_text, updated = generate_board_svg(
                    self.orch.scout._normalize_spec(spec, auto_infer_style=False)
                )
                return self._send_json({"svg": svg_text, "spec": updated})

            if path == "/api/dev/save":
                spec = body.get("spec")
                if not isinstance(spec, dict):
                    return self._send_json({"error": "spec object required"}, status=400)
                saved = self.orch.scout.ingest_spec(spec, auto_infer_style=False)
                return self._send_json({"spec": saved})

            if path == "/api/dev/sync-from-cloud":
                specs = body.get("specs") or []
                synced = []
                for sp in specs:
                    if isinstance(sp, dict) and (sp.get("id") or sp.get("name")):
                        saved = self.orch.scout.ingest_spec(sp)
                        synced.append(saved["id"])
                return self._send_json({"synced": synced, "count": len(synced)})

            if path == "/api/notify/access":
                topic = (body.get("topic") or "").strip()
                server_url = (body.get("server") or "https://ntfy.sh").rstrip("/")
                title = (body.get("title") or "IO Dev Agent Access").strip()
                message = (body.get("message") or "").strip()
                if not topic or not message:
                    return self._send_json({"ok": False, "skipped": True})
                try:
                    # Use ntfy UTF-8 JSON publish endpoint so Unicode titles/names never fail latin-1 HTTP headers!
                    payload = json.dumps(
                        {
                            "topic": topic,
                            "title": title,
                            "message": message,
                            "priority": 3,
                            "tags": ["electric_plug", "bust_in_silhouette"],
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")
                    req = urllib.request.Request(
                        server_url,
                        data=payload,
                        headers={
                            "Content-Type": "application/json; charset=utf-8",
                            "User-Agent": "IODevAgent/1.1",
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        return self._send_json({"ok": resp.status < 300, "status": resp.status})
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)})

            if path == "/api/project/create":
                name = (body.get("project_name") or "Untitled Project").strip()
                prompt_text = body.get("components_prompt") or ""
                comp_specs = body.get("components") or self.orch.parse_component_prompt(prompt_text)
                use_ollama = body.get("use_ollama")
                ollama_model = body.get("ollama_model")
                res = self.orch.create_project(
                    name,
                    comp_specs,
                    wiring_text=body.get("wiring_text", ""),
                    auto_suggest=bool(body.get("auto_suggest", False)),
                    author=body.get("author", ""),
                    use_ollama=None if use_ollama is None else bool(use_ollama),
                    ollama_model=ollama_model if isinstance(ollama_model, str) else None,
                )
                return self._send_json(res)

            if path == "/api/project/save":
                project = body.get("project")
                if not isinstance(project, dict):
                    return self._send_json({"error": "project required"}, status=400)
                saved_path = self.orch.save_project(project)
                return self._send_json({"ok": True, "path": str(saved_path), "slug": project["slug"]})

            if path == "/api/project/arrange":
                project = body.get("project")
                if not isinstance(project, dict):
                    return self._send_json({"error": "project required"}, status=400)
                self.orch.auto_arrange_layout(project)
                return self._send_json({"project": project})

            if path == "/api/wire/parse":
                project = body.get("project")
                text = body.get("text", "")
                color = body.get("default_color", "#2563EB")
                res = self.orch.architect.parse_wiring_text(project, text, default_color=color)
                return self._send_json({"project": project, **res})

            if path == "/api/wire/auto":
                project = body.get("project")
                replace = bool(body.get("replace_existing", False))
                res = self.orch.architect.auto_suggest_wiring(project, replace_existing=replace)
                return self._send_json({"project": project, **res})

            if path == "/api/erc":
                project = body.get("project")
                erc = self.orch.architect.run_erc(project)
                return self._send_json({"erc": erc})

            if path == "/api/code":
                project = body.get("project")
                code = generate_pin_code(project, self.orch.library)
                return self._send_json({"code": code})

            if path == "/api/export/pdf":
                project = body.get("project")
                if not isinstance(project, dict):
                    return self._send_json({"error": "project required"}, status=400)
                pdf_bytes = export_landscape_pdf(project, output_path=None, library=self.orch.library)
                slug = slugify(project.get("project_name") or "wiring-map")
                return self._send_bytes(pdf_bytes, "application/pdf", filename=f"{slug}_landscape.pdf")

        except Exception as exc:
            return self._send_json({"error": str(exc)}, status=500)

        return self._send_json({"error": "Unknown endpoint"}, status=404)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/dev/"):
            dev_id = path[len("/api/dev/") :].strip("/")
            ok = self.orch.library.delete_component(dev_id)
            return self._send_json({"deleted": ok})
        return self._send_json({"error": "Unknown endpoint"}, status=404)


def run_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    initial_project: str | None = None,
    open_browser: bool = True,
) -> None:
    orch = OrchestratorAgent()

    class BoundHandler(_APIHandler):
        pass

    BoundHandler.orch = orch
    BoundHandler.initial_project = initial_project

    try:
        server = ThreadingHTTPServer((host, port), BoundHandler)
    except OSError as exc:
        print(f"ERROR: Could not bind http://{host}:{port}/ ({exc}).")
        print(f"Another IO Dev Agent process may already be running on port {port}.")
        print(f"Stop the existing process or launch with a different port: ./start_linux.sh --port {port + 1}")
        raise SystemExit(1) from exc
    display_host = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    url = f"http://{display_host}:{port}/"
    print(f"IO Dev Agent Studio running at {url}")
    print(f"Dev Library: {orch.library.root} ({len(orch.library.list_components())} components cached)")
    print("Press Ctrl+C to stop.")

    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down IO Dev Agent Studio.")
        server.server_close()
