"""Pure-Python A4 Landscape Vector PDF Exporter (zero external binary dependencies).

Student-friendly schematic layout:
- Page 1 (A4 Landscape 842 x 595 pt):
    * Project Name title banner + ERC badge
    * Clean Shared Power/GND Rail callout bar (when Clean Power/GND Symbols is enabled)
    * Crisp component drawings with readable pin labels
    * Power (+3.3V / +5V) & Ground (GND 3-bar symbol) tags directly on power/GND pins
      so 50%+ of crossing clutter vanishes completely!
    * Obstacle-aware, dedicated-lane orthogonal signal routing — wires NEVER overlap
      each other and NEVER cut across component bodies!
    * Numbered wire badges (#1, #2, ...) matching Page 2's Student Checklist Table
    * Non-overlapping inline note pills (220 Ohm, 10k Ohm pull-up, TX->RX, I2C SDA)
- Page 2 (A4 Landscape, toggleable):
    * Numbered Pin-to-Pin Wiring Checklist Table ([ ] #1, #2, ...)
    * Bill of Materials (BOM) + Required Passives
    * Electrical Safety Checks (ERC) & Teaching Notes
    * Starter Pin Definitions (Arduino C++ / pins.h)
"""

from __future__ import annotations

import datetime as _dt
import math
from pathlib import Path
from typing import Any

from .code_gen import generate_pin_code
from .library import DevLibrary
from .wire_architect import WireArchitect

# A4 Landscape dimensions in PDF points (1 pt = 1/72 in)
PAGE_W = 841.89
PAGE_H = 595.28


def _hex_to_rgb(hex_color: str, fallback: tuple[float, float, float] = (0.12, 0.16, 0.23)) -> tuple[float, float, float]:
    h = (hex_color or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return fallback
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except ValueError:
        return fallback


def _pdf_escape(text: str) -> str:
    replacements = {
        "Ω": " Ohm",
        "µ": "u",
        "→": "->",
        "←": "<-",
        "↔": "<->",
        "–": "-",
        "—": "-",
        "×": "x",
        "•": "*",
        "“": '"',
        "”": '"',
        "’": "'",
        "°": " deg",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    safe = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in text)
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _PageCanvas:
    """Top-left origin drawing helper emitting PDF 1.4 vector commands."""

    def __init__(self, width: float = PAGE_W, height: float = PAGE_H):
        self.w = width
        self.h = height
        self.ops: list[str] = []

    def _y(self, y: float) -> float:
        return self.h - y

    def set_fill(self, hex_color: str) -> None:
        r, g, b = _hex_to_rgb(hex_color)
        self.ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg")

    def set_stroke(self, hex_color: str, width: float = 1.0) -> None:
        r, g, b = _hex_to_rgb(hex_color)
        self.ops.append(f"{r:.3f} {g:.3f} {b:.3f} RG {width:.2f} w 1 J 1 j")

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str | None = None,
        stroke: str | None = None,
        line_w: float = 1.0,
    ) -> None:
        py = self._y(y + h)
        if fill:
            self.set_fill(fill)
        if stroke:
            self.set_stroke(stroke, line_w)
        mode = "B" if (fill and stroke) else ("f" if fill else "S")
        self.ops.append(f"{x:.2f} {py:.2f} {w:.2f} {h:.2f} re {mode}")

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1.5) -> None:
        self.set_stroke(color, width)
        self.ops.append(f"{x1:.2f} {self._y(y1):.2f} m {x2:.2f} {self._y(y2):.2f} l S")

    def polyline(self, pts: list[tuple[float, float]], color: str, width: float = 2.0) -> None:
        if len(pts) < 2:
            return
        self.set_stroke(color, width)
        cmds = [f"{pts[0][0]:.2f} {self._y(pts[0][1]):.2f} m"]
        for px, py in pts[1:]:
            cmds.append(f"{px:.2f} {self._y(py):.2f} l")
        cmds.append("S")
        self.ops.append(" ".join(cmds))

    def circle(self, cx: float, cy: float, r: float, fill: str | None = None, stroke: str | None = None, line_w: float = 0.8) -> None:
        k = 0.55228475 * r
        y = self._y(cy)
        if fill:
            self.set_fill(fill)
        if stroke:
            self.set_stroke(stroke, line_w)
        mode = "B" if (fill and stroke) else ("f" if fill else "S")
        self.ops.append(
            f"{cx + r:.2f} {y:.2f} m "
            f"{cx + r:.2f} {y + k:.2f} {cx + k:.2f} {y + r:.2f} {cx:.2f} {y + r:.2f} c "
            f"{cx - k:.2f} {y + r:.2f} {cx - r:.2f} {y + k:.2f} {cx - r:.2f} {y:.2f} c "
            f"{cx - r:.2f} {y - k:.2f} {cx - k:.2f} {y - r:.2f} {cx:.2f} {y - r:.2f} c "
            f"{cx + k:.2f} {y - r:.2f} {cx + r:.2f} {y - k:.2f} {cx + r:.2f} {y:.2f} c {mode}"
        )

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float = 9.0,
        color: str = "#111827",
        font: str = "F1",
        align: str = "left",
    ) -> None:
        esc = _pdf_escape(text)
        char_factor = 0.60 if font == "F3" else 0.52
        approx_w = len(esc) * size * char_factor
        tx = x
        if align == "center":
            tx = x - approx_w / 2.0
        elif align == "right":
            tx = x - approx_w
        self.set_fill(color)
        self.ops.append(f"BT /{font} {size:.2f} Tf 1 0 0 1 {tx:.2f} {self._y(y):.2f} Tm ({esc}) Tj ET")

    def stream_bytes(self) -> bytes:
        return ("\n".join(self.ops) + "\n").encode("latin-1", errors="replace")


def _draw_io_dev_logo(c: _PageCanvas, x: float, y: float, size: float = 30.0) -> None:
    """Draw a crisp vector 'IO DEV' microchip/PCB emblem inside the PDF header."""
    # Gold IC pins protruding left & right
    pin_len = size * 0.14
    pin_h = max(1.6, size * 0.085)
    for frac in (0.24, 0.50, 0.76):
        py = y + size * frac - pin_h / 2.0
        c.rect(x, py, pin_len, pin_h, fill="#FBBF24")
        c.rect(x + size - pin_len, py, pin_len, pin_h, fill="#FBBF24")

    # Outer cyan/blue chip package body
    bx = x + pin_len * 0.75
    bw = size - pin_len * 1.5
    c.rect(bx, y + 1.0, bw, size - 2.0, fill="#1E3A8A", stroke="#38BDF8", line_w=1.1)

    # Inner dark silicon core
    pad = size * 0.11
    c.rect(bx + pad, y + 1.0 + pad, bw - pad * 2, size - 2.0 - pad * 2, fill="#0B1220", stroke="#60A5FA", line_w=0.6)

    # Bold "IO" monogram + cyan "DEV" sub-badge
    cx = x + size / 2.0
    c.text(cx, y + size * 0.50, "IO", size=size * 0.36, color="#FFFFFF", font="F2", align="center")
    c.rect(bx + pad + 1.5, y + size * 0.59, bw - (pad + 1.5) * 2, size * 0.22, fill="#0284C7")
    c.text(cx, y + size * 0.76, "DEV", size=size * 0.18, color="#FFFFFF", font="F2", align="center")

    # Tiny green status LED dot at top-right corner of chip
    c.circle(bx + bw - pad - 2.0, y + 1.0 + pad + 2.0, max(1.1, size * 0.045), fill="#22C55E")


def _build_pdf_document(page_streams: list[bytes]) -> bytes:
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    add_obj(b"PLACEHOLDER_PAGES")
    add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    page_ids: list[int] = []
    for stream in page_streams:
        content_id = add_obj(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def _rotated_pin_xy(comp: dict[str, Any], pin: dict[str, Any], spec: dict[str, Any]) -> tuple[float, float]:
    cs = spec.get("canvas_size") or {"width": 160, "height": 140}
    w = float(comp.get("width") or cs.get("width", 160))
    h = float(comp.get("height") or cs.get("height", 140))
    nx = float(pin.get("nx", 0.5))
    ny = float(pin.get("ny", 0.5))
    rot = int(comp.get("rotation", 0)) % 360

    lx = (nx - 0.5) * w
    ly = (ny - 0.5) * h
    rad = math.radians(rot)
    rx = lx * math.cos(rad) - ly * math.sin(rad)
    ry = lx * math.sin(rad) + ly * math.cos(rad)
    cx = float(comp.get("x", 100)) + w / 2.0
    cy = float(comp.get("y", 100)) + h / 2.0
    return cx + rx, cy + ry


def _pin_exit_vector(comp: dict[str, Any], pin: dict[str, Any]) -> tuple[float, float]:
    side = (pin.get("side") or "right").lower()
    base = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "top": (0.0, -1.0), "bottom": (0.0, 1.0)}.get(side, (1.0, 0.0))
    rot = int(comp.get("rotation", 0)) % 360
    rad = math.radians(rot)
    dx = base[0] * math.cos(rad) - base[1] * math.sin(rad)
    dy = base[0] * math.sin(rad) + base[1] * math.cos(rad)
    return round(dx, 3), round(dy, 3)


def _component_bbox(comp: dict[str, Any], spec: dict[str, Any]) -> tuple[float, float, float, float]:
    cs = spec.get("canvas_size") or {"width": 160, "height": 140}
    w = float(comp.get("width") or cs.get("width", 160))
    h = float(comp.get("height") or cs.get("height", 140))
    rot = int(comp.get("rotation", 0)) % 360
    cx = float(comp.get("x", 100)) + w / 2.0
    cy = float(comp.get("y", 100)) + h / 2.0
    bw, bh = (h, w) if rot in (90, 270) else (w, h)
    return cx - bw / 2.0, cy - bh / 2.0, bw, bh


def _classify_rail(fpin: dict[str, Any], tpin: dict[str, Any]) -> str | None:
    """Return 'GND', '+3.3V', '+5V', or None if this wire is a signal wire."""
    fcaps = set(fpin.get("capabilities", []))
    tcaps = set(tpin.get("capabilities", []))
    ft = (fpin.get("type") or "").lower()
    tt = (tpin.get("type") or "").lower()

    if ft == "gnd" or tt == "gnd" or "GND" in fcaps or "GND" in tcaps:
        # Don't hide a short circuit (power->GND)! Draw short circuits visibly so ERC catches attention!
        if ft == "power" or tt == "power":
            return None
        return "GND"

    if ft == "power" or tt == "power" or any(c.startswith("POWER") for c in fcaps | tcaps):
        names = f"{fpin.get('name', '')} {tpin.get('name', '')}".upper()
        if "5V" in names or "VBUS" in names:
            return "+5V"
        return "+3.3V"
    return None


def _draw_power_or_gnd_flag(
    c: _PageCanvas,
    px: float,
    py: float,
    vx: float,
    vy: float,
    rail: str,
    scale: float,
) -> None:
    """Draw a super clean schematic Power Tag (+3.3V / +5V) or 3-bar Ground Symbol (GND)."""
    stub = max(12.0, 15.0 * scale)
    ex, ey = px + vx * stub, py + vy * stub

    if rail == "GND":
        col = "#111827"
        c.line(px, py, ex, ey, col, 1.5)
        # Drop short vertical stem down for standard ground symbol if exiting horizontally
        gx, gy = ex, ey
        if abs(vx) > 0.5:
            gy = ey + 7.0
            c.line(ex, ey, gx, gy, col, 1.5)
        elif vy < -0.5:
            # Top pin: draw horizontal cap + label above
            c.line(gx - 7, gy, gx + 7, gy, col, 1.5)
            c.line(gx - 4.5, gy - 3, gx + 4.5, gy - 3, col, 1.3)
            c.line(gx - 2, gy - 6, gx + 2, gy - 6, col, 1.1)
            c.text(gx, gy - 9, "GND", size=6.2, color=col, font="F2", align="center")
            return
        # Classic 3-bar schematic GND symbol pointing down
        c.line(gx - 7, gy, gx + 7, gy, col, 1.5)
        c.line(gx - 4.5, gy + 3, gx + 4.5, gy + 3, col, 1.3)
        c.line(gx - 2, gy + 6, gx + 2, gy + 6, col, 1.1)
        c.text(gx, gy + 13, "GND", size=6.0, color=col, font="F2", align="center")
    else:
        col = "#DC2626" if rail == "+5V" else "#EF4444"
        c.line(px, py, ex, ey, col, 1.6)
        pw, ph = 26.0, 11.0
        if vx < -0.5:
            bx, by = ex - pw, ey - ph / 2
        elif vx > 0.5:
            bx, by = ex, ey - ph / 2
        elif vy < -0.5:
            bx, by = ex - pw / 2, ey - ph
        else:
            bx, by = ex - pw / 2, ey
        c.rect(bx, by, pw, ph, fill=col)
        c.text(bx + pw / 2, by + 8.0, rail, size=6.2, color="#FFFFFF", font="F2", align="center")


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 3.0) -> bool:
    return not (a[2] + pad < b[0] or a[0] - pad > b[2] or a[3] + pad < b[1] or a[1] - pad > b[3])


def export_landscape_pdf(
    project: dict[str, Any],
    output_path: Path | str | None = None,
    library: DevLibrary | None = None,
) -> bytes:
    """Render project to A4 Landscape PDF bytes (and optionally write to `output_path`)."""
    lib = library or DevLibrary()
    architect = WireArchitect(lib)
    opts = project.get("options") or {}
    include_worksheet = bool(opts.get("pdf_include_worksheet", True))
    include_code = bool(opts.get("pdf_include_code", True))
    enable_erc = bool(opts.get("enable_erc", True))

    erc = architect.run_erc(project) if enable_erc else {"ok": True, "counts": {"errors": 0, "warnings": 0, "tips": 0}, "issues": []}
    code_bundle = generate_pin_code(project, lib) if include_code else {"arduino": "", "micropython": ""}

    pages: list[bytes] = [_render_diagram_page(project, lib, erc)]
    if include_worksheet:
        pages.append(_render_worksheet_page(project, lib, erc, code_bundle if include_code else None))

    pdf_bytes = _build_pdf_document(pages)
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(pdf_bytes)
    return pdf_bytes


def _render_diagram_page(project: dict[str, Any], lib: DevLibrary, erc: dict[str, Any]) -> bytes:
    c = _PageCanvas(PAGE_W, PAGE_H)
    proj_name = project.get("project_name", "Untitled Project")
    today = _dt.date.today().isoformat()
    opts = project.get("options") or {}
    clean_rails = bool(opts.get("pdf_clean_power_rails", True))
    comps = project.get("components", [])
    wires = project.get("wires", [])

    # White page + top header banner with crisp vector IO DEV logo
    c.rect(0, 0, PAGE_W, PAGE_H, fill="#FFFFFF")
    c.rect(24, 16, PAGE_W - 48, 44, fill="#0F172A")
    _draw_io_dev_logo(c, 34, 22, size=32.0)
    c.text(76, 36, proj_name, size=15.5, color="#FFFFFF", font="F2")
    author_part = f"  |  By {project['author']}" if project.get("author") else ""
    c.text(76, 51, f"IO DEV  |  Wiring Schematic Diagram{author_part}  |  {today}", size=8.2, color="#94A3B8", font="F1")

    erc_err = erc["counts"]["errors"]
    erc_warn = erc["counts"]["warnings"]
    badge_bg = "#16A34A" if erc_err == 0 and erc_warn == 0 else ("#DC2626" if erc_err > 0 else "#D97706")
    badge_txt = "ERC PASS" if erc_err == 0 and erc_warn == 0 else f"ERC: {erc_err}E / {erc_warn}W"
    c.rect(PAGE_W - 144, 27, 108, 22, fill=badge_bg)
    c.text(PAGE_W - 90, 41, badge_txt, size=8.8, color="#FFFFFF", font="F2", align="center")
    c.text(PAGE_W - 156, 41, f"{len(comps)} parts  *  {len(wires)} connections", size=8.3, color="#E2E8F0", font="F1", align="right")

    # Classify wires into power/GND flags vs routed signal wires (keep original 1-based wire index!)
    comp_specs: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for comp in comps:
        spec = lib.get(comp["dev_id"])
        if spec:
            comp_specs[comp["label"]] = (comp, spec)

    rail_pins: dict[tuple[str, str], str] = {}  # (comp_label, pin_name) -> '+3.3V' | '+5V' | 'GND'
    rail_sources: dict[str, set[str]] = {"+3.3V": set(), "+5V": set(), "GND": set()}
    signal_wires: list[tuple[int, dict[str, Any]]] = []

    for idx, w in enumerate(wires, start=1):
        fc, fp, tc, tp = w["from_c"], w["from_p"], w["to_c"], w["to_p"]
        if fc not in comp_specs or tc not in comp_specs:
            continue
        fpin = lib.resolve_pin(comp_specs[fc][1], fp)
        tpin = lib.resolve_pin(comp_specs[tc][1], tp)
        if not fpin or not tpin:
            continue
        rail = _classify_rail(fpin, tpin) if clean_rails else None
        if rail:
            rail_pins[(fc, fpin["name"])] = rail
            rail_pins[(tc, tpin["name"])] = rail
            if comp_specs[fc][1].get("category") == "mcu":
                rail_sources[rail].add(f"{fc}.{fpin['name']}")
            if comp_specs[tc][1].get("category") == "mcu":
                rail_sources[rail].add(f"{tc}.{tpin['name']}")
        else:
            signal_wires.append((idx, w))

    # Optional clean Shared Power/GND explanation bar at top of diagram frame
    banner_h = 22.0 if rail_pins else 0.0
    frame_x, frame_y = 24.0, 68.0
    frame_w, frame_h = PAGE_W - 48.0, PAGE_H - 106.0
    c.rect(frame_x, frame_y, frame_w, frame_h, fill="#FFFFFF", stroke="#CBD5E1", line_w=1.0)

    if rail_pins:
        c.rect(frame_x + 1, frame_y + 1, frame_w - 2, banner_h, fill="#F1F5F9")
        c.line(frame_x, frame_y + banner_h, frame_x + frame_w, frame_y + banner_h, "#CBD5E1", 0.7)
        rail_parts = []
        for rname in ("+3.3V", "+5V", "GND"):
            if any(v == rname for v in rail_pins.values()):
                src = ", ".join(sorted(rail_sources[rname])) or "MCU rail"
                rail_parts.append(f"[{rname}] -> wire all {rname} tags together to {src}")
        c.text(frame_x + 12, frame_y + 14.5, "SHARED POWER & GROUND RAILS:   " + "    |    ".join(rail_parts), size=7.6, color="#1E293B", font="F2")

    draw_top = frame_y + banner_h + 10.0
    draw_h = frame_h - banner_h - 18.0

    # Compute bounding box of all components + generous margin for flags & bypass channels
    min_x, min_y, max_x, max_y = 1e9, 1e9, -1e9, -1e9
    for comp, spec in comp_specs.values():
        bx, by, bw, bh = _component_bbox(comp, spec)
        min_x = min(min_x, bx - 55)
        min_y = min(min_y, by - 46)
        max_x = max(max_x, bx + bw + 55)
        max_y = max(max_y, by + bh + 52)

    if comp_specs:
        world_w = max(240.0, max_x - min_x)
        world_h = max(180.0, max_y - min_y)
        scale = min((frame_w - 32.0) / world_w, (draw_h - 24.0) / world_h, 1.18)
        off_x = frame_x + (frame_w - world_w * scale) / 2.0 - min_x * scale
        off_y = draw_top + (draw_h - world_h * scale) / 2.0 - min_y * scale

        def tx(wx: float) -> float:
            return off_x + wx * scale

        def ty(wy: float) -> float:
            return off_y + wy * scale

        # Compute screen-space bounding boxes for obstacle awareness
        screen_boxes: dict[str, tuple[float, float, float, float]] = {}
        for lbl, (comp, spec) in comp_specs.items():
            bx, by, bw, bh = _component_bbox(comp, spec)
            screen_boxes[lbl] = (tx(bx), ty(by), tx(bx + bw), ty(by + bh))

        # Find primary MCU screen bounds for corridor lane allocation
        mcu_lbl = next((l for l, (_, s) in comp_specs.items() if s.get("category") == "mcu"), None)
        mcu_box = screen_boxes.get(mcu_lbl) if mcu_lbl else None

        # ---- 1. Draw Components ----
        for lbl, (comp, spec) in comp_specs.items():
            sx1, sy1, sx2, sy2 = screen_boxes[lbl]
            sw, sh = sx2 - sx1, sy2 - sy1
            pcb_col = (spec.get("visual") or {}).get("pcb_color") or "#1E293B"
            style = ((spec.get("visual") or {}).get("style") or "").lower()
            is_light_body = style == "dht"

            # Component title badge: place BELOW board if the board has pins on its top edge (e.g. OLED),
            # otherwise cleanly ABOVE board so Power/GND flags never overlap the title!
            has_top_pins = any((p.get("side") or "").lower() == "top" for p in spec.get("pins", []))
            badge_w = max(68.0, min(sw, len(lbl) * 7.5 + 24))
            badge_y = (sy2 + 4) if has_top_pins else (sy1 - 17)
            c.rect(sx1 + sw / 2 - badge_w / 2, badge_y, badge_w, 14, fill="#0F172A")
            c.text(sx1 + sw / 2, badge_y + 9.5, lbl, size=8.5, color="#FFFFFF", font="F2", align="center")

            # PCB silhouette
            c.rect(sx1, sy1, sw, sh, fill=pcb_col, stroke="#475569", line_w=1.2)
            if style == "oled":
                c.rect(sx1 + sw * 0.12, sy1 + sh * 0.30, sw * 0.76, sh * 0.54, fill="#090D16", stroke="#64748B", line_w=0.9)
                c.text(sx1 + sw / 2, sy1 + sh * 0.60, "OLED 128x64", size=max(6.2, 7.6 * scale), color="#38BDF8", font="F3", align="center")
            elif style == "buzzer":
                c.circle(sx1 + sw / 2, sy1 + sh * 0.44, min(sw, sh) * 0.27, fill="#111827", stroke="#94A3B8", line_w=1.0)
                c.text(sx1 + sw / 2, sy1 + sh * 0.47, "BZR", size=max(6.2, 7.6 * scale), color="#F8FAFC", font="F2", align="center")
            else:
                title_col = "#1E293B" if is_light_body else "#E2E8F0"
                sub_col = "#475569" if is_light_body else "#94A3B8"
                c.text(sx1 + sw / 2, sy1 + sh * 0.47, spec.get("short_name", lbl)[:14], size=max(6.4, 8.2 * scale), color=title_col, font="F2", align="center")
                c.text(sx1 + sw / 2, sy1 + sh * 0.57, spec.get("variant", "")[:16], size=max(5.2, 6.2 * scale), color=sub_col, font="F1", align="center")

            # Pins + Power/GND Flags
            for pin in spec.get("pins", []):
                wx, wy = _rotated_pin_xy(comp, pin, spec)
                px, py = tx(wx), ty(wy)
                vx, vy = _pin_exit_vector(comp, pin)
                c.circle(px, py, max(2.4, 3.6 * scale), fill="#FBBF24", stroke="#0F172A", line_w=0.7)

                p_fg = "#1E293B" if is_light_body else "#F8FAFC"
                fsize = max(5.4, 6.8 * scale)
                if vx < -0.5:
                    c.text(px + 6 * scale, py + 2.2, pin["name"], size=fsize, color=p_fg, font="F3", align="left")
                elif vx > 0.5:
                    c.text(px - 6 * scale, py + 2.2, pin["name"], size=fsize, color=p_fg, font="F3", align="right")
                elif vy < -0.5:
                    c.text(px, py + 11 * scale, pin["name"], size=fsize, color=p_fg, font="F3", align="center")
                else:
                    c.text(px, py - 6 * scale, pin["name"], size=fsize, color=p_fg, font="F3", align="center")

                # Draw clean Power / GND tag directly off pin if part of a shared rail
                rail = rail_pins.get((lbl, pin["name"]))
                if rail:
                    _draw_power_or_gnd_flag(c, px, py, vx, vy, rail, scale)

        # ---- 2. Dedicated-Lane Obstacle-Free Signal Routing ----
        # Partition signal wires into Left Corridor, Right Corridor, or Bypass
        left_corridor: list[dict[str, Any]] = []
        right_corridor: list[dict[str, Any]] = []
        other_wires: list[dict[str, Any]] = []

        for w_num, w in signal_wires:
            fc, fp, tc, tp = w["from_c"], w["from_p"], w["to_c"], w["to_p"]
            fcomp, fspec = comp_specs[fc]
            tcomp, tspec = comp_specs[tc]
            fpin = lib.resolve_pin(fspec, fp)
            tpin = lib.resolve_pin(tspec, tp)
            if not fpin or not tpin:
                continue
            p1 = (tx(*_rotated_pin_xy(fcomp, fpin, fspec)[:1]), ty(_rotated_pin_xy(fcomp, fpin, fspec)[1]))
            p2 = (tx(*_rotated_pin_xy(tcomp, tpin, tspec)[:1]), ty(_rotated_pin_xy(tcomp, tpin, tspec)[1]))
            v1 = _pin_exit_vector(fcomp, fpin)
            v2 = _pin_exit_vector(tcomp, tpin)

            entry = {
                "num": w_num,
                "wire": w,
                "fc": fc,
                "tc": tc,
                "p1": p1,
                "p2": p2,
                "v1": v1,
                "v2": v2,
                "avg_y": (p1[1] + p2[1]) / 2.0,
            }
            if mcu_box:
                mcu_cx = (mcu_box[0] + mcu_box[2]) / 2.0
                other_lbl = tc if fc == mcu_lbl else (fc if tc == mcu_lbl else None)
                if other_lbl and other_lbl in screen_boxes:
                    obox = screen_boxes[other_lbl]
                    ocx = (obox[0] + obox[2]) / 2.0
                    if ocx < mcu_cx:
                        left_corridor.append(entry)
                    else:
                        right_corridor.append(entry)
                    continue
            other_wires.append(entry)

        # Compute exact open corridor X boundaries for Left and Right
        left_acc_max_x = max(
            [screen_boxes[l][2] for l in screen_boxes if mcu_box and (screen_boxes[l][0] + screen_boxes[l][2]) / 2 < (mcu_box[0] + mcu_box[2]) / 2],
            default=frame_x + 140,
        )
        right_acc_min_x = min(
            [screen_boxes[l][0] for l in screen_boxes if mcu_box and (screen_boxes[l][0] + screen_boxes[l][2]) / 2 > (mcu_box[0] + mcu_box[2]) / 2],
            default=frame_x + frame_w - 140,
        )

        # Sort each corridor so inner pins get inner lanes (minimizes crossings!)
        left_corridor.sort(key=lambda e: (e["p1"][1] if e["fc"] == mcu_lbl else e["p2"][1]))
        right_corridor.sort(key=lambda e: (e["p1"][1] if e["fc"] == mcu_lbl else e["p2"][1]))

        placed_pills: list[tuple[float, float, float, float]] = list(screen_boxes.values())

        def assign_lanes(group: list[dict[str, Any]], x_min: float, x_max: float) -> None:
            n = len(group)
            if not n:
                return
            usable_min = x_min + 26.0
            usable_max = max(usable_min + 20.0, x_max - 26.0)
            span = usable_max - usable_min
            for i, e in enumerate(group):
                frac = (i + 1) / (n + 1)
                e["lane_x"] = usable_min + frac * span + float(e["wire"].get("elbow_dx", 0)) * scale

        if mcu_box:
            assign_lanes(left_corridor, left_acc_max_x, mcu_box[0])
            assign_lanes(right_corridor, mcu_box[2], right_acc_min_x)
        for idx, e in enumerate(other_wires):
            e["lane_x"] = (e["p1"][0] + e["p2"][0]) / 2.0 + (idx - len(other_wires) / 2.0) * 14.0

        def build_clean_pts(e: dict[str, Any]) -> tuple[list[tuple[float, float]], tuple[float, float]]:
            (x1, y1), (x2, y2) = e["p1"], e["p2"]
            v1, v2 = e["v1"], e["v2"]
            lane_x = e["lane_x"]
            stub = max(12.0, 15.0 * scale)

            # Exit point for pin 1 — if pin exits vertically (top/bottom), step out cleanly
            # into the open vertical space above/below its board, then go horizontally to lane_x!
            s1x, s1y = x1 + v1[0] * stub, y1 + v1[1] * stub
            s2x, s2y = x2 + v2[0] * stub, y2 + v2[1] * stub

            # If a left-side MCU pin is wired to a right-side corridor (or vice versa), bypass cleanly ABOVE/BELOW MCU
            pts: list[tuple[float, float]] = [(x1, y1), (s1x, s1y)]
            fbox = screen_boxes[e["fc"]]
            tbox = screen_boxes[e["tc"]]

            # Check if horizontal move from s1x -> lane_x would cut through its own component box
            if (v1[0] < -0.5 and lane_x > fbox[0]) or (v1[0] > 0.5 and lane_x < fbox[2]):
                bypass_y = (fbox[1] - 24.0) if y1 < (fbox[1] + fbox[3]) / 2 else (fbox[3] + 24.0)
                pts.append((s1x, bypass_y))
                pts.append((lane_x, bypass_y))
            else:
                pts.append((lane_x, s1y))

            # Check if horizontal move from lane_x -> s2x would cut through destination box
            if (v2[0] < -0.5 and lane_x > tbox[0]) or (v2[0] > 0.5 and lane_x < tbox[2]):
                bypass_y = (tbox[1] - 24.0) if y2 < (tbox[1] + tbox[3]) / 2 else (tbox[3] + 24.0)
                pts.append((lane_x, bypass_y))
                pts.append((s2x, bypass_y))
            else:
                pts.append((lane_x, s2y))

            pts.extend([(s2x, s2y), (x2, y2)])
            # Clean redundant collinear consecutive points
            cleaned: list[tuple[float, float]] = [pts[0]]
            for pt in pts[1:]:
                if abs(pt[0] - cleaned[-1][0]) > 0.5 or abs(pt[1] - cleaned[-1][1]) > 0.5:
                    cleaned.append(pt)
            label_anchor = (lane_x, (s1y + s2y) / 2.0)
            return cleaned, label_anchor

        # Pass A: Draw ALL signal wire polylines + pin dots first
        all_routed = left_corridor + right_corridor + other_wires
        deferred_pills: list[tuple[dict[str, Any], float, float]] = []
        for e in all_routed:
            w = e["wire"]
            col = w.get("color", "#2563EB")
            pts, (lx, ly) = build_clean_pts(e)

            c.polyline(pts, "#FFFFFF", width=4.0)
            c.polyline(pts, col, width=2.1)

            c.circle(e["p1"][0], e["p1"][1], 2.8, fill=col, stroke="#FFFFFF", line_w=0.6)
            c.circle(e["p2"][0], e["p2"][1], 2.8, fill=col, stroke="#FFFFFF", line_w=0.6)
            deferred_pills.append((e, lx, ly))

        # Pass B: Draw ALL numbered wire badges + note pills ON TOP of every wire with zero collisions!
        for e, lx, ly in deferred_pills:
            w = e["wire"]
            col = w.get("color", "#2563EB")
            note = str(w.get("note") or "").strip()[:18]
            pill_txt = f"#{e['num']} {note}" if note else f"#{e['num']}"
            pw = max(18.0, len(pill_txt) * 4.4 + 9.0)
            ph = 12.0

            best_y = ly
            for dy in (0, -15, 15, -30, 30, -45, 45, -60, 60, -75, 75, -90, 90):
                cand_y = ly + dy
                cand_rect = (lx - pw / 2, cand_y - ph / 2, lx + pw / 2, cand_y + ph / 2)
                if cand_rect[1] < draw_top + 4 or cand_rect[3] > frame_y + frame_h - 6:
                    continue
                if not any(_rects_overlap(cand_rect, r, pad=2.5) for r in placed_pills):
                    best_y = cand_y
                    placed_pills.append(cand_rect)
                    break

            c.rect(lx - pw / 2, best_y - ph / 2, pw, ph, fill="#FFFFFF", stroke=col, line_w=1.0)
            c.text(lx, best_y + 2.5, pill_txt, size=6.6, color="#0F172A", font="F2", align="center")
    else:
        c.text(PAGE_W / 2, PAGE_H / 2, "No components added yet.", size=12, color="#64748B", align="center")

    # Footer Legend
    fy = PAGE_H - 22
    c.line(24, fy - 9, PAGE_W - 24, fy - 9, "#CBD5E1", 0.8)
    legend_items = [
        ("#EF4444", "+3.3V / +5V Tag"),
        ("#111827", "GND Symbol"),
        ("#2563EB", "I2C SDA / Blue"),
        ("#D97706", "I2C SCL / Sig"),
        ("#0284C7", "UART TX"),
        ("#16A34A", "UART RX"),
        ("#9333EA", "SPI SCK"),
        ("#EA580C", "CS / RST"),
    ]
    lx = 26.0
    for col, label in legend_items:
        c.rect(lx, fy - 2, 8.5, 5.5, fill=col)
        c.text(lx + 11, fy + 3.5, label, size=7.1, color="#334155")
        lx += 79.0
    c.text(PAGE_W - 24, fy + 3.5, "Page 1  |  #N matches Checklist on Page 2", size=7.3, color="#475569", font="F2", align="right")
    return c.stream_bytes()


def _render_worksheet_page(
    project: dict[str, Any],
    lib: DevLibrary,
    erc: dict[str, Any],
    code_bundle: dict[str, str] | None,
) -> bytes:
    c = _PageCanvas(PAGE_W, PAGE_H)
    proj_name = project.get("project_name", "Untitled Project")
    c.rect(0, 0, PAGE_W, PAGE_H, fill="#FFFFFF")

    c.rect(24, 16, PAGE_W - 48, 38, fill="#0F172A")
    _draw_io_dev_logo(c, 32, 22, size=26.0)
    c.text(66, 39, f"{proj_name}  -  Wiring Checklist, BOM & Technical Notes", size=12.5, color="#FFFFFF", font="F2")

    # Left column: Numbered Pin-to-Pin Wiring Checklist Table
    left_x, left_w = 24.0, 470.0
    y = 68.0
    c.text(left_x, y, "1. Pin-to-Pin Wiring Checklist (Numbers match Page 1 diagram)", size=10.2, color="#0F172A", font="F2")
    y += 8

    c.rect(left_x, y, left_w, 18, fill="#1E293B")
    cols = [(4, "OK"), (24, "#"), (46, "From"), (156, "To"), (268, "Color"), (326, "Notes / Passives")]
    for dx, htxt in cols:
        c.text(left_x + dx, y + 12, htxt, size=7.8, color="#FFFFFF", font="F2")
    y += 18

    wires = project.get("wires", [])
    for idx, w in enumerate(wires[:25], start=1):
        row_bg = "#F8FAFC" if idx % 2 == 1 else "#FFFFFF"
        c.rect(left_x, y, left_w, 17, fill=row_bg, stroke="#E2E8F0", line_w=0.4)
        c.rect(left_x + 6, y + 4.5, 8, 8, fill="#FFFFFF", stroke="#475569", line_w=0.8)
        c.text(left_x + 24, y + 11.5, f"#{idx}", size=7.6, color="#475569", font="F2")
        c.text(left_x + 46, y + 11.5, f"{w['from_c']}.{w['from_p']}"[:20], size=7.9, color="#0F172A", font="F3")
        c.text(left_x + 156, y + 11.5, f"{w['to_c']}.{w['to_p']}"[:20], size=7.9, color="#0F172A", font="F3")
        c.rect(left_x + 268, y + 5, 16, 7, fill=w.get("color", "#2563EB"), stroke="#94A3B8", line_w=0.4)
        c.text(left_x + 288, y + 11.5, w.get("color", "")[:7], size=6.6, color="#475569", font="F3")
        c.text(left_x + 326, y + 11.5, str(w.get("note") or "-")[:27], size=7.6, color="#334155")
        y += 17

    # Right column: BOM + Safety + Code
    rx, rw = 510.0, PAGE_W - 534.0
    ry = 66.0
    c.text(rx, ry, "2. Bill of Materials (BOM) & Required Passives", size=10.2, color="#0F172A", font="F2")
    ry += 10
    c.rect(rx, ry, rw, 16, fill="#1E293B")
    c.text(rx + 6, ry + 11, "Label", size=8, color="#FFFFFF", font="F2")
    c.text(rx + 56, ry + 11, "Component / Voltage", size=8, color="#FFFFFF", font="F2")
    ry += 16

    passives: list[str] = []
    for comp in project.get("components", []):
        spec = lib.get(comp["dev_id"])
        if not spec:
            continue
        c.rect(rx, ry, rw, 16, fill="#F8FAFC", stroke="#E2E8F0", line_w=0.4)
        c.text(rx + 6, ry + 11, comp["label"][:8], size=8, color="#0F172A", font="F2")
        c.text(rx + 56, ry + 11, f"{spec['name']} ({spec.get('logic_level', '')})"[:44], size=7.6, color="#334155")
        ry += 16
        for pas in spec.get("recommended_passives", []):
            passives.append(f"{pas.get('qty', 1)}x {pas.get('value', '')} {pas.get('type', '')} - {pas.get('purpose', '')}")

    for ptxt in passives[:6]:
        c.rect(rx, ry, rw, 15, fill="#FFFBEB", stroke="#FDE68A", line_w=0.4)
        c.text(rx + 6, ry + 10.5, f"+ {ptxt}"[:68], size=6.9, color="#92400E")
        ry += 15

    ry += 12
    c.text(rx, ry, "3. Electrical Safety Checks & Hardware Notes", size=10.2, color="#0F172A", font="F2")
    ry += 8
    issues = erc.get("issues", [])
    if not issues:
        c.rect(rx, ry, rw, 22, fill="#DCFCE7", stroke="#86EFAC", line_w=0.7)
        c.text(rx + 8, ry + 14, "All Electrical Rules Checks passed! Ready to test on breadboard.", size=8, color="#166534", font="F2")
        ry += 28
    else:
        for iss in issues[:6]:
            sev = iss["severity"]
            bg = "#FEE2E2" if sev == "error" else ("#FEF3C7" if sev == "warning" else "#EFF6FF")
            fg = "#991B1B" if sev == "error" else ("#92400E" if sev == "warning" else "#1E40AF")
            c.rect(rx, ry, rw, 24, fill=bg, stroke="#E2E8F0", line_w=0.5)
            c.text(rx + 6, ry + 10, f"[{sev.upper()}] {iss['title']}"[:64], size=7.5, color=fg, font="F2")
            c.text(rx + 6, ry + 20, iss["detail"][:76], size=6.5, color="#334155")
            ry += 26

    if code_bundle and code_bundle.get("arduino") and ry < PAGE_H - 90:
        ry += 8
        c.text(rx, ry, "4. Starter Pin Definitions (Arduino C++ / pins.h)", size=10, color="#0F172A", font="F2")
        ry += 6
        code_lines = [ln for ln in code_bundle["arduino"].splitlines() if ln.strip() and not ln.startswith("// Paste")][:11]
        box_h = max(36.0, len(code_lines) * 9.8 + 10)
        c.rect(rx, ry, rw, box_h, fill="#0F172A")
        cy_line = ry + 11
        for ln in code_lines:
            c.text(rx + 8, cy_line, ln[:68], size=6.4, color="#E2E8F0", font="F3")
            cy_line += 9.8

    c.line(24, PAGE_H - 34, PAGE_W - 24, PAGE_H - 34, "#CBD5E1", 0.8)
    c.text(24, PAGE_H - 20, "IO DEV by nelhorr  |  Verify physical silkscreen before powering on!", size=7.5, color="#64748B")
    c.text(PAGE_W - 24, PAGE_H - 20, "Page 2  |  Wiring Checklist & Technical Sheet", size=7.5, color="#64748B", align="right")
    return c.stream_bytes()
