"""Board Artist Subagent — Generates clean, lightweight custom SVG drawings for any
MCU, sensor, display, RF/LoRa module, or accessory, and computes exact pin coordinates.

Every generated SVG is a crisp, low-complexity schematic-like illustration that resembles
the real physical board while keeping pin pads mathematically aligned to spec["pins"].
"""

from __future__ import annotations

from html import escape
from typing import Any


PIN_TYPE_COLORS: dict[str, str] = {
    "power": "#EF4444",
    "gnd": "#1F2937",
    "gpio": "#F59E0B",
    "uart": "#0EA5E9",
    "i2c": "#3B82F6",
    "spi": "#A855F7",
    "adc": "#10B981",
    "pwm": "#F97316",
    "signal": "#EAB308",
    "analog": "#10B981",
    "reset": "#EC4899",
    "en": "#EC4899",
}


def _pin_color(pin: dict[str, Any]) -> str:
    ptype = (pin.get("type") or "gpio").lower()
    name = (pin.get("name") or "").strip().upper()
    if ptype == "power" or any(k in name for k in ("3V3", "3.3V", "5V", "VCC", "VIN", "VBUS")):
        return PIN_TYPE_COLORS["power"]
    if ptype == "gnd" or name in ("GND", "-", "VSS"):
        return PIN_TYPE_COLORS["gnd"]
    if name == "R":
        return "#EF4444"
    if name == "G":
        return "#22C55E"
    if name == "B":
        return "#3B82F6"
    return PIN_TYPE_COLORS.get(ptype, "#F59E0B")


def _layout_pins(
    pins: list[dict[str, Any]],
    width: float,
    height: float,
    pad_margin: float = 12.0,
    top_pad: float = 34.0,
    bottom_pad: float = 24.0,
) -> list[dict[str, Any]]:
    """Assign exact SVG (px, py) and normalized [nx, ny] coordinates to every pin."""
    sides: dict[str, list[dict[str, Any]]] = {"left": [], "right": [], "top": [], "bottom": []}

    # Auto-assign sides if not specified
    for idx, p in enumerate(pins):
        side = (p.get("side") or "").lower()
        if side not in sides:
            if len(pins) <= 6:
                side = "bottom"
            else:
                half = (len(pins) + 1) // 2
                side = "left" if idx < half else "right"
        p_copy = dict(p)
        p_copy["side"] = side
        sides[side].append(p_copy)

    positioned: list[dict[str, Any]] = []

    # Left column
    left_pins = sides["left"]
    if left_pins:
        usable_h = max(20.0, height - top_pad - bottom_pad)
        step = usable_h / max(1, len(left_pins) - 1) if len(left_pins) > 1 else 0.0
        start_y = top_pad if len(left_pins) > 1 else height / 2.0
        for i, p in enumerate(left_pins):
            px = pad_margin
            py = start_y + i * step
            p["svg_x"] = round(px, 2)
            p["svg_y"] = round(py, 2)
            p["nx"] = round(px / width, 4)
            p["ny"] = round(py / height, 4)
            positioned.append(p)

    # Right column
    right_pins = sides["right"]
    if right_pins:
        usable_h = max(20.0, height - top_pad - bottom_pad)
        step = usable_h / max(1, len(right_pins) - 1) if len(right_pins) > 1 else 0.0
        start_y = top_pad if len(right_pins) > 1 else height / 2.0
        for i, p in enumerate(right_pins):
            px = width - pad_margin
            py = start_y + i * step
            p["svg_x"] = round(px, 2)
            p["svg_y"] = round(py, 2)
            p["nx"] = round(px / width, 4)
            p["ny"] = round(py / height, 4)
            positioned.append(p)

    # Top row
    top_pins = sides["top"]
    if top_pins:
        usable_w = max(24.0, width - 48.0)
        step = usable_w / max(1, len(top_pins) - 1) if len(top_pins) > 1 else 0.0
        start_x = 24.0 if len(top_pins) > 1 else width / 2.0
        for i, p in enumerate(top_pins):
            px = start_x + i * step
            py = pad_margin
            p["svg_x"] = round(px, 2)
            p["svg_y"] = round(py, 2)
            p["nx"] = round(px / width, 4)
            p["ny"] = round(py / height, 4)
            positioned.append(p)

    # Bottom row
    bot_pins = sides["bottom"]
    if bot_pins:
        usable_w = max(24.0, width - 48.0)
        step = usable_w / max(1, len(bot_pins) - 1) if len(bot_pins) > 1 else 0.0
        start_x = 24.0 if len(bot_pins) > 1 else width / 2.0
        for i, p in enumerate(bot_pins):
            px = start_x + i * step
            py = height - pad_margin
            p["svg_x"] = round(px, 2)
            p["svg_y"] = round(py, 2)
            p["nx"] = round(px / width, 4)
            p["ny"] = round(py / height, 4)
            positioned.append(p)

    # Preserve original pin order while attaching computed coordinates
    by_key = {(p.get("num"), p.get("name")): p for p in positioned}
    ordered = []
    for p in pins:
        match = by_key.get((p.get("num"), p.get("name")))
        if match:
            ordered.append(match)
    return ordered


def generate_board_svg(spec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Generate a clean, lightweight custom SVG drawing for `spec`.

    Returns `(svg_text, updated_spec)` where `updated_spec` has exact `canvas_size`
    and synchronized pin `[nx, ny]` coordinates.
    """
    spec = dict(spec)
    visual = dict(spec.get("visual") or {})
    style = (visual.get("style") or spec.get("category") or "generic").lower()
    pcb_color = visual.get("pcb_color") or _default_pcb_color(style)
    accent_color = visual.get("accent_color") or "#60A5FA"
    silk_text = visual.get("silkscreen") or spec.get("short_name") or spec.get("name", "DEV")
    pins = list(spec.get("pins") or [])

    # Determine optimal SVG dimensions based on pin counts per side
    left_count = sum(1 for p in pins if (p.get("side") or "").lower() == "left")
    right_count = sum(1 for p in pins if (p.get("side") or "").lower() == "right")
    top_count = sum(1 for p in pins if (p.get("side") or "").lower() == "top")
    bot_count = sum(1 for p in pins if (p.get("side") or "").lower() == "bottom")
    if left_count == 0 and right_count == 0 and top_count == 0 and bot_count == 0:
        if len(pins) <= 6:
            bot_count = len(pins)
        else:
            left_count = (len(pins) + 1) // 2
            right_count = len(pins) - left_count

    max_side_v = max(left_count, right_count)
    max_side_h = max(top_count, bot_count)

    if style in ("esp32_devkit", "mcu_wide", "arduino_uno", "pico"):
        pin_pitch = 16 if max_side_v >= 16 else 18
        w = max(230 if max_side_v >= 16 else 210, 150 + max_side_h * 18)
        h = max(220, 68 + max_side_v * pin_pitch)
    elif style in ("esp32_mini", "mcu", "lora"):
        w = max(175, 130 + max_side_h * 18)
        h = max(170, 62 + max_side_v * 19)
    elif style == "oled":
        w, h = 176, 150
    elif style == "dht":
        w, h = 140, 165
    elif style == "buzzer":
        w, h = 136, 140
    elif style == "rgb":
        w, h = 152, 132
    elif style == "button":
        w, h = 136, 132
    elif style == "ttl":
        w = 188
        h = max(136, 48 + max_side_v * 20)
    elif style == "rf":
        w, h = 156, 136
    else:
        w = max(156, 70 + max_side_h * 26)
        h = max(126, 58 + max_side_v * 20)

    top_pad = 38.0 if style in ("esp32_devkit", "esp32_mini", "mcu", "arduino_uno", "lora") else 28.0
    bottom_pad = 26.0
    laid_out_pins = _layout_pins(pins, float(w), float(h), pad_margin=11.0, top_pad=top_pad, bottom_pad=bottom_pad)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        "  <defs>",
        '    <linearGradient id="pcbGrad" x1="0" y1="0" x2="0" y2="1">',
        f'      <stop offset="0%" stop-color="{pcb_color}" stop-opacity="1"/>',
        f'      <stop offset="100%" stop-color="{_darken_hex(pcb_color, 0.78)}" stop-opacity="1"/>',
        "    </linearGradient>",
        '    <linearGradient id="metalGrad" x1="0" y1="0" x2="1" y2="1">',
        '      <stop offset="0%" stop-color="#E2E8F0"/>',
        '      <stop offset="50%" stop-color="#94A3B8"/>',
        '      <stop offset="100%" stop-color="#CBD5E1"/>',
        "    </linearGradient>",
        "  </defs>",
    ]

    # 1. Board body silhouette
    if style == "dht":
        # White slotted DHT22 housing + pins sticking out bottom
        parts.append(f'  <rect x="14" y="10" width="{w - 28}" height="{h - 42}" rx="8" fill="#F8FAFC" stroke="#94A3B8" stroke-width="2"/>')
        # Mounting tab at top
        parts.append(f'  <circle cx="{w/2:.1f}" cy="22" r="6" fill="#CBD5E1" stroke="#64748B" stroke-width="1.5"/>')
        # Grille slots
        for gy in range(38, int(h - 48), 11):
            for gx in range(28, int(w - 36), 20):
                parts.append(f'  <rect x="{gx}" y="{gy}" width="13" height="6" rx="1.5" fill="#CBD5E1"/>')
        parts.append(f'  <text x="{w/2:.1f}" y="{h - 38}" text-anchor="middle" fill="#1E293B" font-family="Helvetica,Arial,sans-serif" font-size="11" font-weight="700">{escape(silk_text[:16])}</text>')
    else:
        # Standard PCB outline
        rx = 9 if style != "arduino_uno" else 5
        parts.append(f'  <rect x="4" y="4" width="{w - 8}" height="{h - 8}" rx="{rx}" fill="url(#pcbGrad)" stroke="#CBD5E1" stroke-opacity="0.45" stroke-width="1.8"/>')
        # Subtle inner border silkscreen
        parts.append(f'  <rect x="8" y="8" width="{w - 16}" height="{h - 16}" rx="{max(2, rx - 3)}" fill="none" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1"/>')

    # 2. Category-specific realistic low-complexity details
    parts.extend(_draw_board_details(style, w, h, silk_text, accent_color, visual))

    # 3. Pin pads + pin labels
    for p in laid_out_pins:
        px, py = p["svg_x"], p["svg_y"]
        side = p["side"]
        pcolor = _pin_color(p)
        pname = escape(str(p.get("name", "")))
        pnum = p.get("num")

        # Copper / gold pad ring + colored indicator core
        if style == "dht" and side == "bottom":
            parts.append(f'  <line x1="{px}" y1="{h - 32}" x2="{px}" y2="{py}" stroke="#94A3B8" stroke-width="3" stroke-linecap="round"/>')
        parts.append(f'  <circle cx="{px}" cy="{py}" r="5.2" fill="#FBBF24" stroke="#0F172A" stroke-width="1.1"/>')
        parts.append(f'  <circle cx="{px}" cy="{py}" r="2.6" fill="{pcolor}"/>')

        # Silkscreen label positioned inward from the pad
        label_fill = "#1E293B" if style == "dht" else "#F8FAFC"
        if side == "left":
            parts.append(
                f'  <text x="{px + 8:.1f}" y="{py + 3:.1f}" text-anchor="start" fill="{label_fill}" '
                f'font-family="monospace" font-size="8.5" font-weight="700">{pname}</text>'
            )
        elif side == "right":
            parts.append(
                f'  <text x="{px - 8:.1f}" y="{py + 3:.1f}" text-anchor="end" fill="{label_fill}" '
                f'font-family="monospace" font-size="8.5" font-weight="700">{pname}</text>'
            )
        elif side == "top":
            parts.append(
                f'  <text x="{px:.1f}" y="{py + 14:.1f}" text-anchor="middle" fill="{label_fill}" '
                f'font-family="monospace" font-size="8.5" font-weight="700">{pname}</text>'
            )
        else:  # bottom
            parts.append(
                f'  <text x="{px:.1f}" y="{py - 9:.1f}" text-anchor="middle" fill="{label_fill}" '
                f'font-family="monospace" font-size="8.5" font-weight="700">{pname}</text>'
            )

    parts.append("</svg>")
    svg_text = "\n".join(parts)

    # Sync exact normalized coords back into spec
    spec["canvas_size"] = {"width": w, "height": h}
    spec["pins"] = laid_out_pins
    return svg_text, spec


def _default_pcb_color(style: str) -> str:
    return {
        "esp32_devkit": "#1E2430",
        "esp32_mini": "#1D3557",
        "arduino_uno": "#0F766E",
        "pico": "#14532D",
        "mcu": "#1E293B",
        "oled": "#1E3A8A",
        "buzzer": "#1F2937",
        "rgb": "#1E293B",
        "button": "#334155",
        "ttl": "#991B1B",
        "rf": "#15803D",
        "lora": "#064E3B",
        "dht": "#F8FAFC",
    }.get(style, "#1E293B")


def _darken_hex(hex_color: str, factor: float = 0.8) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    try:
        r = max(0, min(255, int(int(h[0:2], 16) * factor)))
        g = max(0, min(255, int(int(h[2:4], 16) * factor)))
        b = max(0, min(255, int(int(h[4:6], 16) * factor)))
        return f"#{r:02x}{g:02x}{b:02x}"
    except ValueError:
        return hex_color


def _draw_board_details(
    style: str,
    w: float,
    h: float,
    silk_text: str,
    accent: str,
    visual: dict[str, Any],
) -> list[str]:
    cx, cy = w / 2.0, h / 2.0
    el: list[str] = []

    if style in ("esp32_devkit", "esp32_mini", "mcu", "pico"):
        # USB-C connector at bottom center
        uw, uh = 28, 16
        el.append(f'  <rect x="{cx - uw/2:.1f}" y="{h - uh - 2:.1f}" width="{uw}" height="{uh}" rx="4" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="{h - 7:.1f}" text-anchor="middle" fill="#1E293B" font-family="sans-serif" font-size="6.5" font-weight="700">USB</text>')
        # Ceramic or PCB Wi-Fi antenna at top
        if visual.get("has_antenna", True):
            el.append(f'  <rect x="{cx - 22:.1f}" y="8" width="44" height="16" rx="3" fill="#B91C1C" stroke="#FCA5A5" stroke-width="0.9"/>')
            el.append(f'  <path d="M {cx-16:.1f} 19 L {cx-16:.1f} 12 L {cx-8:.1f} 12 L {cx-8:.1f} 19 L {cx:.1f} 19 L {cx:.1f} 12 L {cx+8:.1f} 12 L {cx+8:.1f} 19 L {cx+16:.1f} 19" fill="none" stroke="#FDE68A" stroke-width="1.4"/>')
        # Metallic MCU shield / QFN chip
        cw = min(76, w * 0.42)
        ch = min(68, h * 0.30)
        chip_fill = "url(#metalGrad)" if style == "esp32_devkit" else "#111827"
        chip_fg = "#1E293B" if style == "esp32_devkit" else "#E2E8F0"
        el.append(f'  <rect x="{cx - cw/2:.1f}" y="{cy - ch/2 - 8:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="4" fill="{chip_fill}" stroke="#64748B" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="{cy - 10:.1f}" text-anchor="middle" fill="{chip_fg}" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:14])}</text>')
        if visual.get("subtitle"):
            el.append(f'  <text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle" fill="{chip_fg}" opacity="0.85" font-family="monospace" font-size="7.5">{escape(str(visual["subtitle"])[:16])}</text>')
        # Boot & Reset tactile buttons
        by = cy + ch / 2 + 10
        el.append(f'  <rect x="{cx - 22:.1f}" y="{by:.1f}" width="14" height="10" rx="2" fill="#E2E8F0" stroke="#475569" stroke-width="0.9"/>')
        el.append(f'  <circle cx="{cx - 15:.1f}" cy="{by + 5:.1f}" r="2.5" fill="#1E293B"/>')
        el.append(f'  <rect x="{cx + 8:.1f}" y="{by:.1f}" width="14" height="10" rx="2" fill="#E2E8F0" stroke="#475569" stroke-width="0.9"/>')
        el.append(f'  <circle cx="{cx + 15:.1f}" cy="{by + 5:.1f}" r="2.5" fill="#1E293B"/>')
        # Power LED
        el.append(f'  <circle cx="{cx:.1f}" cy="{by + 20:.1f}" r="3" fill="#22C55E"/>')

    elif style == "arduino_uno":
        # USB-B & DC Barrel Jack at top
        el.append(f'  <rect x="{cx - 46:.1f}" y="4" width="28" height="22" rx="2" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.2"/>')
        el.append(f'  <rect x="{cx + 18:.1f}" y="4" width="24" height="24" rx="3" fill="#111827" stroke="#475569" stroke-width="1.2"/>')
        # DIP ATmega328P chip
        el.append(f'  <rect x="{cx - 20:.1f}" y="{cy - 34:.1f}" width="40" height="72" rx="3" fill="#111827" stroke="#64748B" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="{cy - 4:.1f}" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">UNO R3</text>')
        el.append(f'  <text x="{cx:.1f}" y="{cy + 10:.1f}" text-anchor="middle" fill="#94A3B8" font-family="monospace" font-size="7">328P 5V</text>')
        # Reset button
        el.append(f'  <circle cx="{cx:.1f}" cy="{h - 22:.1f}" r="6" fill="#EF4444" stroke="#E2E8F0" stroke-width="1.5"/>')

    elif style == "oled":
        # 4 corner mounting holes
        for hx, hy in [(14, 14), (w - 14, 14), (14, h - 14), (w - 14, h - 14)]:
            el.append(f'  <circle cx="{hx}" cy="{hy}" r="4" fill="#0F172A" stroke="#FBBF24" stroke-width="1.3"/>')
        # Glass OLED screen
        el.append(f'  <rect x="18" y="38" width="{w - 36}" height="{h - 56}" rx="4" fill="#090D16" stroke="#475569" stroke-width="2"/>')
        el.append(f'  <rect x="23" y="43" width="{w - 46}" height="14" rx="2" fill="#FACC15" fill-opacity="0.18"/>')
        el.append(f'  <text x="{cx:.1f}" y="53" text-anchor="middle" fill="#FDE047" font-family="monospace" font-size="8.5" font-weight="700">SSD1306 OLED</text>')
        el.append(f'  <text x="{cx:.1f}" y="{cy + 16:.1f}" text-anchor="middle" fill="#38BDF8" font-family="monospace" font-size="11" font-weight="700">128 × 64</text>')
        el.append(f'  <text x="{cx:.1f}" y="{cy + 30:.1f}" text-anchor="middle" fill="#7DD3FC" font-family="monospace" font-size="8">I2C 0x3C</text>')

    elif style == "buzzer":
        # Black piezo cylinder
        el.append(f'  <circle cx="{cx:.1f}" cy="{cy - 10:.1f}" r="36" fill="#111827" stroke="#64748B" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="{cy - 10:.1f}" r="28" fill="none" stroke="#334155" stroke-width="1.2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="{cy - 10:.1f}" r="8" fill="#020617" stroke="#94A3B8" stroke-width="1.4"/>')
        el.append(f'  <text x="{cx - 18:.1f}" y="{cy - 22:.1f}" fill="#EF4444" font-family="sans-serif" font-size="13" font-weight="700">+</text>')
        el.append(f'  <text x="{cx:.1f}" y="{cy + 34:.1f}" text-anchor="middle" fill="#E2E8F0" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "rgb":
        # 5050 SMD LED package in center
        el.append(f'  <rect x="{cx - 22:.1f}" y="24" width="44" height="44" rx="5" fill="#F8FAFC" stroke="#94A3B8" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="46" r="15" fill="#E2E8F0" stroke="#CBD5E1" stroke-width="1"/>')
        el.append(f'  <circle cx="{cx - 6:.1f}" cy="43" r="4.5" fill="#EF4444"/>')
        el.append(f'  <circle cx="{cx + 6:.1f}" cy="43" r="4.5" fill="#22C55E"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="53" r="4.5" fill="#3B82F6"/>')
        # 3 tiny SMD resistor pads
        for rx in (cx - 22, cx - 5, cx + 12):
            el.append(f'  <rect x="{rx:.1f}" y="76" width="10" height="6" rx="1" fill="#0F172A" stroke="#CBD5E1" stroke-width="0.8"/>')
        el.append(f'  <text x="{cx:.1f}" y="95" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "button":
        # Tactile push switch
        el.append(f'  <rect x="{cx - 26:.1f}" y="20" width="52" height="52" rx="6" fill="#E2E8F0" stroke="#64748B" stroke-width="2"/>')
        for bx, by in [(cx - 20, 26), (cx + 20, 26), (cx - 20, 66), (cx + 20, 66)]:
            el.append(f'  <circle cx="{bx:.1f}" cy="{by:.1f}" r="3" fill="#475569"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="46" r="15" fill="#1E293B" stroke="#0F172A" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="46" r="9" fill="#334155"/>')
        el.append(f'  <text x="{cx:.1f}" y="88" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "ttl":
        # USB plug on left edge
        el.append(f'  <rect x="4" y="{cy - 18:.1f}" width="24" height="36" rx="3" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.2"/>')
        el.append(f'  <text x="16" y="{cy + 3:.1f}" text-anchor="middle" fill="#1E293B" font-family="sans-serif" font-size="7.5" font-weight="700">USB</text>')
        # UART bridge IC
        el.append(f'  <rect x="{cx - 24:.1f}" y="{cy - 22:.1f}" width="42" height="44" rx="3" fill="#111827" stroke="#94A3B8" stroke-width="1.1"/>')
        el.append(f'  <text x="{cx - 3:.1f}" y="{cy - 2:.1f}" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="8.5" font-weight="700">USB-TTL</text>')
        el.append(f'  <text x="{cx - 3:.1f}" y="{cy + 10:.1f}" text-anchor="middle" fill="#94A3B8" font-family="monospace" font-size="7">3.3V/5V</text>')
        # TX/RX LEDs
        el.append(f'  <circle cx="{cx - 12:.1f}" cy="{cy + 32:.1f}" r="3" fill="#38BDF8"/>')
        el.append(f'  <circle cx="{cx + 6:.1f}" cy="{cy + 32:.1f}" r="3" fill="#22C55E"/>')

    elif style in ("rf", "lora"):
        # Antenna port/coil at top
        el.append(f'  <rect x="{cx - 8:.1f}" y="4" width="16" height="14" rx="2" fill="#F59E0B" stroke="#78350F" stroke-width="1.1"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="11" r="3" fill="#78350F"/>')
        # Metallic RF Shield
        sw, sh = min(84, w * 0.52), min(76, h * 0.48)
        el.append(f'  <rect x="{cx - sw/2:.1f}" y="{cy - sh/2 + 2:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="4" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.4"/>')
        el.append(f'  <text x="{cx:.1f}" y="{cy - 2:.1f}" text-anchor="middle" fill="#0F172A" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:14])}</text>')
        freq = visual.get("subtitle") or "433 MHz"
        el.append(f'  <text x="{cx:.1f}" y="{cy + 12:.1f}" text-anchor="middle" fill="#334155" font-family="monospace" font-size="8" font-weight="700">{escape(str(freq)[:14])}</text>')

    elif style != "dht":
        # Clean generic breakout module
        el.append(f'  <rect x="{cx - 32:.1f}" y="{cy - 22:.1f}" width="64" height="36" rx="4" fill="#0F172A" stroke="{accent}" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="{cy - 2:.1f}" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:15])}</text>')
        if visual.get("subtitle"):
            el.append(f'  <text x="{cx:.1f}" y="{cy + 10:.1f}" text-anchor="middle" fill="#94A3B8" font-family="monospace" font-size="7.5">{escape(str(visual["subtitle"])[:16])}</text>')

    return el
