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


def infer_board_style(spec: dict[str, Any]) -> str:
    """Infer the closest physical drawing style from a component's name, id, aliases, and category."""
    visual = spec.get("visual") or {}
    explicit = (visual.get("style") or "").strip().lower()
    if explicit and explicit not in ("generic", "auto"):
        return explicit

    haystack = " ".join(
        [
            str(spec.get("id") or ""),
            str(spec.get("name") or ""),
            str(spec.get("short_name") or ""),
            str(spec.get("variant") or ""),
            " ".join(str(a) for a in (spec.get("aliases") or [])),
        ]
    ).lower()
    cat = (spec.get("category") or "").lower()

    # Order matters: check specific hardware silhouettes first
    rules: list[tuple[tuple[str, ...], str]] = [
        (("servo", "sg90", "mg90", "mg995", "mg996"), "servo"),
        (("ultrasonic", "hc-sr04", "hcsr04", "sr04", "jsn-sr04"), "ultrasonic"),
        (("relay", "srd-05", "optocoupler relay"), "relay"),
        (("pir", "sr501", "sr505", "am312", "motion sensor"), "pir"),
        (("ldr", "photoresistor", "photosensitive", "light sensor", "bh1750", "ky-018"), "ldr"),
        (("hall", "a3144", "ky-003", "ky003", "magnetic sensor", "reed"), "hall"),
        (("oled", "ssd1306", "sh1106"), "oled"),
        (("lcd", "1602", "16x2", "2004", "20x4", "tft", "ili9341", "st7789", "e-paper", "epaper"), "lcd"),
        (("rfid", "rc522", "mfrc522", "pn532", "nfc"), "rfid"),
        (("gps", "neo-6m", "neo-7m", "neo-8m", "gnss", "u-blox"), "gps"),
        (("mpu6050", "mpu9250", "bmi160", "bno055", "adxl", "imu", "gyro", "accelerometer"), "imu"),
        (("dht11", "dht22", "am2302"), "dht"),
        (("buzzer", "piezo", "speaker", "beeper"), "buzzer"),
        (("rgb", "neopixel", "ws2812", "ky-009"), "rgb"),
        (("button", "switch", "tactile", "ky-004", "limit switch"), "button"),
        (("potentiometer", "rotary", "encoder", "ky-040", "trimpot", "knob", "joystick"), "potentiometer"),
        (("mq-2", "mq2", "mq-135", "mq135", "mq-7", "mq-4", "gas sensor", "smoke", "co2", "ccs811"), "sensor_gas"),
        (("ds18b20", "bme280", "bmp280", "bme680", "aht10", "aht20", "sht31", "sht40", "thermistor", "lm35", "temp"), "temp_probe"),
        (("stepper", "dc motor", "28byj", "nema", "brushless", "fan", "pump", "motor"), "motor"),
        (("buck", "boost", "lm2596", "tp4056", "xl6009", "mt3608", "ams1117", "battery", "lipo", "power supply", "regulator"), "power_module"),
        (("ft232", "cp2102", "ch340", "usb-ttl", "usb ttl", "uart adapter", "ttl"), "ttl"),
        (("lora", "sx1278", "sx1262", "ra-02", "nrf24", "nrf24l01", "cc1101"), "lora"),
        (("rf433", "fs1000a", "433 mhz", "433mhz", "315mhz", "xy-mk-5v", "rf "), "rf"),
        (("arduino uno", "uno r3"), "arduino_uno"),
        (("esp32-s3", "esp32 s3", "devkit"), "esp32_devkit"),
        (("esp32-c3", "supermini", "xiao", "nano", "d1 mini", "esp8266"), "esp32_mini"),
        (("raspberry pi", "pico", "rp2040", "stm32"), "pico"),
        (("led", "lamp", "laser", "diode"), "led"),
    ]
    for keywords, st in rules:
        if any(k in haystack for k in keywords):
            return st

    if cat == "mcu":
        return "mcu"
    if cat == "display":
        return "oled"
    if cat == "rf":
        return "rf"
    if cat == "power":
        return "power_module"
    return explicit or "generic"


def generate_board_svg(spec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Generate a clean, lightweight custom SVG drawing for `spec`.

    Returns `(svg_text, updated_spec)` where `updated_spec` has exact `canvas_size`
    and synchronized pin `[nx, ny]` coordinates.
    """
    spec = dict(spec)
    visual = dict(spec.get("visual") or {})
    raw_style = (visual.get("style") or "").strip().lower()
    style = infer_board_style(spec) if raw_style in ("", "auto") else raw_style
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
    elif style == "servo":
        w, h = 156, 152
    elif style == "ultrasonic":
        w, h = 186, 132
    elif style == "relay":
        w, h = 164, 154
    elif style == "pir":
        w, h = 156, 152
    elif style == "ldr":
        w, h = 166, 140
    elif style == "hall":
        w, h = 152, 140
    elif style == "lcd":
        w, h = 198, 136
    elif style == "rfid":
        w, h = max(172, 70 + max_side_h * 24), 148
    elif style == "gps":
        w, h = 168, 146
    elif style == "imu":
        w, h = max(164, 70 + max_side_h * 24), 136
    elif style == "motor":
        w, h = 156, 148
    elif style == "potentiometer":
        w, h = 148, 144
    elif style == "led":
        w, h = 140, 140
    elif style == "sensor_gas":
        w, h = 156, 146
    elif style == "temp_probe":
        w, h = 156, 140
    elif style == "power_module":
        w, h = 172, 136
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
    elif style == "servo":
        # Translucent blue SG90 micro servo housing with mounting flanges + white horn
        parts.append(f'  <rect x="14" y="42" width="{w - 28}" height="12" rx="3" fill="#0284C7" stroke="#7DD3FC" stroke-width="1.4"/>')
        parts.append(f'  <circle cx="22" cy="48" r="3" fill="#0F172A" stroke="#BAE6FD" stroke-width="1"/>')
        parts.append(f'  <circle cx="{w - 22}" cy="48" r="3" fill="#0F172A" stroke="#BAE6FD" stroke-width="1"/>')
        # Main rectangular servo gearbox body
        parts.append(f'  <rect x="28" y="30" width="{w - 56}" height="{h - 68}" rx="6" fill="url(#pcbGrad)" stroke="#7DD3FC" stroke-width="1.8"/>')
        parts.append(f'  <rect x="33" y="54" width="{w - 66}" height="{h - 97}" rx="3" fill="#0369A1" fill-opacity="0.45" stroke="#BAE6FD" stroke-opacity="0.35" stroke-width="1"/>')
        # Bottom wire-harness strain relief bar
        parts.append(f'  <rect x="16" y="{h - 36}" width="{w - 32}" height="32" rx="6" fill="#0F172A" fill-opacity="0.72" stroke="#334155" stroke-width="1.2"/>')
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
        elif style == "servo" and side == "bottom":
            parts.append(f'  <line x1="{px}" y1="{h - 38}" x2="{px}" y2="{py}" stroke="{pcolor}" stroke-width="3.2" stroke-linecap="round"/>')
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
        "lcd": "#14532D",
        "buzzer": "#1F2937",
        "rgb": "#1E293B",
        "button": "#334155",
        "ttl": "#991B1B",
        "rf": "#15803D",
        "lora": "#064E3B",
        "dht": "#F8FAFC",
        "servo": "#0284C7",
        "ultrasonic": "#1D4ED8",
        "relay": "#1E3A8A",
        "pir": "#15803D",
        "ldr": "#0F766E",
        "hall": "#1E3A8A",
        "rfid": "#1D4ED8",
        "gps": "#1E3A8A",
        "imu": "#1D4ED8",
        "motor": "#334155",
        "potentiometer": "#1E3A8A",
        "led": "#1E293B",
        "sensor_gas": "#1F2937",
        "temp_probe": "#4C1D95",
        "power_module": "#1E3A8A",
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

    elif style == "servo":
        # Upper round gearbox turret + iconic white rotating servo horn arm
        el.append(f'  <circle cx="{cx - 10:.1f}" cy="28" r="18" fill="#0369A1" stroke="#7DD3FC" stroke-width="1.6"/>')
        el.append(f'  <circle cx="{cx + 12:.1f}" cy="31" r="10" fill="#0284C7" stroke="#7DD3FC" stroke-width="1.2"/>')
        # White servo horn arm extending to the right
        el.append(f'  <path d="M {cx - 18:.1f} 20 L {cx + 46:.1f} 23 A 5 5 0 0 1 {cx + 46:.1f} 33 L {cx - 18:.1f} 36 A 8 8 0 0 1 {cx - 18:.1f} 20 Z" fill="#F8FAFC" stroke="#475569" stroke-width="1.6"/>')
        # Horn mounting holes & center drive screw
        el.append(f'  <circle cx="{cx - 10:.1f}" cy="28" r="5" fill="#CBD5E1" stroke="#334155" stroke-width="1.3"/>')
        el.append(f'  <line x1="{cx - 13:.1f}" y1="28" x2="{cx - 7:.1f}" y2="28" stroke="#334155" stroke-width="1.1"/>')
        for hx in (cx + 10, cx + 22, cx + 34):
            el.append(f'  <circle cx="{hx:.1f}" cy="28" r="2.1" fill="#64748B"/>')
        # Label sticker on servo body
        el.append(f'  <rect x="38" y="62" width="{w - 76}" height="32" rx="3" fill="#0F172A" fill-opacity="0.72" stroke="#38BDF8" stroke-width="1"/>')
        el.append(f'  <text x="{cx:.1f}" y="76" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:14])}</text>')
        el.append(f'  <text x="{cx:.1f}" y="89" text-anchor="middle" fill="#7DD3FC" font-family="monospace" font-size="7.5">Micro Servo 180°</text>')

    elif style == "ultrasonic":
        # Two iconic silver cylindrical transducers (T & R) + crystal oscillator
        for tx, lbl in ((cx - 46, "T"), (cx + 46, "R")):
            el.append(f'  <circle cx="{tx:.1f}" cy="52" r="30" fill="url(#metalGrad)" stroke="#475569" stroke-width="2"/>')
            el.append(f'  <circle cx="{tx:.1f}" cy="52" r="22" fill="#1E293B" stroke="#94A3B8" stroke-width="1.4"/>')
            el.append(f'  <circle cx="{tx:.1f}" cy="52" r="14" fill="none" stroke="#64748B" stroke-width="1.1" stroke-dasharray="3 2"/>')
            el.append(f'  <circle cx="{tx:.1f}" cy="52" r="5" fill="#94A3B8"/>')
            el.append(f'  <text x="{tx:.1f}" y="94" text-anchor="middle" fill="#BFDBFE" font-family="monospace" font-size="8.5" font-weight="700">{lbl}</text>')
        # Silver crystal oscillator between transducers
        el.append(f'  <rect x="{cx - 9:.1f}" y="18" width="18" height="10" rx="5" fill="url(#metalGrad)" stroke="#475569" stroke-width="1"/>')
        el.append(f'  <text x="{cx:.1f}" y="60" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="8.5" font-weight="700">{escape(silk_text[:10])}</text>')

    elif style == "relay":
        # Green 3-way screw terminal block at top (NO / COM / NC)
        el.append(f'  <rect x="26" y="10" width="{w - 52}" height="24" rx="3" fill="#15803D" stroke="#86EFAC" stroke-width="1.3"/>')
        for tx, tlbl in ((cx - 32, "NO"), (cx, "COM"), (cx + 32, "NC")):
            el.append(f'  <circle cx="{tx:.1f}" cy="20" r="5.5" fill="url(#metalGrad)" stroke="#1E293B" stroke-width="1.1"/>')
            el.append(f'  <line x1="{tx - 3.5:.1f}" y1="20" x2="{tx + 3.5:.1f}" y2="20" stroke="#1E293B" stroke-width="1.2"/>')
            el.append(f'  <text x="{tx:.1f}" y="32" text-anchor="middle" fill="#DCFCE7" font-family="monospace" font-size="6.5" font-weight="700">{tlbl}</text>')
        # Iconic Songle bright-blue cube relay block
        el.append(f'  <rect x="24" y="40" width="{w - 48}" height="56" rx="4" fill="#0284C7" stroke="#BAE6FD" stroke-width="1.6"/>')
        el.append(f'  <text x="{cx:.1f}" y="62" text-anchor="middle" fill="#FFFFFF" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">SRD-05VDC</text>')
        el.append(f'  <text x="{cx:.1f}" y="76" text-anchor="middle" fill="#E0F2FE" font-family="monospace" font-size="7.5">10A 250VAC</text>')
        el.append(f'  <text x="{cx:.1f}" y="89" text-anchor="middle" fill="#BAE6FD" font-family="monospace" font-size="7">{escape(silk_text[:14])}</text>')
        # Optocoupler + red/green LEDs
        el.append(f'  <rect x="28" y="102" width="22" height="12" rx="2" fill="#111827" stroke="#94A3B8" stroke-width="0.9"/>')
        el.append(f'  <circle cx="{w - 42}" cy="108" r="3.5" fill="#EF4444"/>')
        el.append(f'  <circle cx="{w - 28}" cy="108" r="3.5" fill="#22C55E"/>')

    elif style == "pir":
        # Iconic white geodesic Fresnel lens dome on green PCB
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="38" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="27" fill="none" stroke="#CBD5E1" stroke-width="1.2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="15" fill="#E2E8F0" stroke="#94A3B8" stroke-width="1.1"/>')
        # Facet spokes on dome
        for dx, dy in ((38, 0), (-38, 0), (0, 38), (0, -38), (27, 27), (-27, 27), (27, -27), (-27, -27)):
            el.append(f'  <line x1="{cx:.1f}" y1="56" x2="{cx + dx:.1f}" y2="{56 + dy:.1f}" stroke="#CBD5E1" stroke-width="1"/>')
        # Two orange delay/sensitivity trimpots
        for px in (22, w - 22):
            el.append(f'  <rect x="{px - 7}" y="96" width="14" height="14" rx="2" fill="#EA580C" stroke="#FED7AA" stroke-width="1"/>')
            el.append(f'  <circle cx="{px}" cy="103" r="3.5" fill="#FDE68A"/>')
        el.append(f'  <text x="{cx:.1f}" y="108" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:12])}</text>')

    elif style == "ldr":
        # Iconic round orange LDR photoresistor disc with zigzag track at top
        el.append(f'  <circle cx="{cx - 26:.1f}" cy="44" r="22" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1.8"/>')
        el.append(f'  <circle cx="{cx - 26:.1f}" cy="44" r="17" fill="#EA580C" stroke="#FDBA74" stroke-width="1"/>')
        el.append(f'  <path d="M {cx - 38:.1f} 38 L {cx - 14:.1f} 38 L {cx - 38:.1f} 44 L {cx - 14:.1f} 44 L {cx - 38:.1f} 50 L {cx - 14:.1f} 50" fill="none" stroke="#FEF08A" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
        # Blue square threshold trimpot + LM393 chip
        el.append(f'  <rect x="{cx + 12:.1f}" y="24" width="32" height="32" rx="3" fill="#2563EB" stroke="#93C5FD" stroke-width="1.3"/>')
        el.append(f'  <circle cx="{cx + 28:.1f}" cy="40" r="8" fill="#E2E8F0" stroke="#1E3A8A" stroke-width="1.1"/>')
        el.append(f'  <line x1="{cx + 23:.1f}" y1="40" x2="{cx + 33:.1f}" y2="40" stroke="#1E3A8A" stroke-width="1.6"/>')
        el.append(f'  <rect x="{cx + 14:.1f}" y="64" width="28" height="18" rx="2" fill="#111827" stroke="#94A3B8" stroke-width="1"/>')
        el.append(f'  <text x="{cx + 28:.1f}" y="76" text-anchor="middle" fill="#CBD5E1" font-family="monospace" font-size="6.5">LM393</text>')
        el.append(f'  <text x="{cx - 26:.1f}" y="82" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="8.5" font-weight="700">{escape(silk_text[:12])}</text>')

    elif style == "hall":
        # Black TO-92 A3144 Hall sensor package at top + magnetic field arcs
        el.append(f'  <path d="M {cx - 24:.1f} 32 A 24 24 0 0 1 {cx + 24:.1f} 32" fill="none" stroke="#38BDF8" stroke-width="1.4" stroke-dasharray="3 2"/>')
        el.append(f'  <path d="M {cx - 34:.1f} 36 A 34 34 0 0 1 {cx + 34:.1f} 36" fill="none" stroke="#38BDF8" stroke-opacity="0.55" stroke-width="1.2" stroke-dasharray="3 3"/>')
        el.append(f'  <rect x="{cx - 14:.1f}" y="26" width="28" height="22" rx="4" fill="#111827" stroke="#94A3B8" stroke-width="1.6"/>')
        el.append(f'  <text x="{cx:.1f}" y="40" text-anchor="middle" fill="#E2E8F0" font-family="monospace" font-size="7.5" font-weight="700">3144</text>')
        for lx in (cx - 8, cx, cx + 8):
            el.append(f'  <line x1="{lx:.1f}" y1="48" x2="{lx:.1f}" y2="62" stroke="#CBD5E1" stroke-width="1.8"/>')
        el.append(f'  <circle cx="{cx - 26:.1f}" cy="70" r="4" fill="#EF4444"/>')
        el.append(f'  <rect x="{cx + 14:.1f}" y="66" width="16" height="8" rx="1.5" fill="#0F172A" stroke="#CBD5E1" stroke-width="0.9"/>')
        el.append(f'  <text x="{cx:.1f}" y="94" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "lcd":
        # Classic green-yellow backlit 16x2 character LCD display
        for hx, hy in [(12, 12), (w - 12, 12), (12, h - 12), (w - 12, h - 12)]:
            el.append(f'  <circle cx="{hx}" cy="{hy}" r="3.5" fill="#0F172A" stroke="#FBBF24" stroke-width="1.2"/>')
        el.append(f'  <rect x="18" y="16" width="{w - 36}" height="74" rx="4" fill="#111827" stroke="#64748B" stroke-width="1.8"/>')
        el.append(f'  <rect x="26" y="24" width="{w - 52}" height="58" rx="2" fill="#84CC16" stroke="#3F6212" stroke-width="1.5"/>')
        el.append(f'  <text x="{cx:.1f}" y="48" text-anchor="middle" fill="#1A2E05" font-family="monospace" font-size="11" font-weight="700">IO DEV LCD 16x2</text>')
        el.append(f'  <text x="{cx:.1f}" y="68" text-anchor="middle" fill="#1A2E05" font-family="monospace" font-size="9.5" font-weight="700">I2C READY 0x27</text>')

    elif style == "rfid":
        # Spiral rectangular 13.56MHz RFID copper coil antenna
        el.append(f'  <rect x="18" y="14" width="{w - 36}" height="78" rx="6" fill="none" stroke="#FBBF24" stroke-width="2"/>')
        el.append(f'  <rect x="25" y="21" width="{w - 50}" height="64" rx="4" fill="none" stroke="#FBBF24" stroke-width="1.6"/>')
        el.append(f'  <rect x="32" y="28" width="{w - 64}" height="50" rx="3" fill="#0F172A" fill-opacity="0.4" stroke="#FBBF24" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="52" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="10" font-weight="700">RFID 13.56MHz</text>')
        el.append(f'  <text x="{cx:.1f}" y="66" text-anchor="middle" fill="#93C5FD" font-family="monospace" font-size="8">{escape(silk_text[:14])}</text>')

    elif style == "gps":
        # Tan ceramic patch GPS antenna + u-blox metallic module
        el.append(f'  <rect x="{cx - 48:.1f}" y="16" width="52" height="52" rx="4" fill="#D6B28D" stroke="#FDE68A" stroke-width="1.6"/>')
        el.append(f'  <circle cx="{cx - 22:.1f}" cy="42" r="5" fill="url(#metalGrad)" stroke="#78350F" stroke-width="1"/>')
        el.append(f'  <rect x="{cx + 12:.1f}" y="18" width="38" height="48" rx="3" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.3"/>')
        el.append(f'  <text x="{cx + 31:.1f}" y="44" text-anchor="middle" fill="#0F172A" font-family="monospace" font-size="7.5" font-weight="700">NEO-6M</text>')
        el.append(f'  <text x="{cx:.1f}" y="88" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "imu":
        # MEMS QFN chip + X/Y/Z axis arrows
        el.append(f'  <rect x="{cx - 16:.1f}" y="28" width="32" height="32" rx="3" fill="#111827" stroke="#94A3B8" stroke-width="1.5"/>')
        el.append(f'  <circle cx="{cx - 9:.1f}" cy="35" r="2" fill="#E2E8F0"/>')
        # X and Y axis arrows
        el.append(f'  <line x1="{cx + 22:.1f}" y1="54" x2="{cx + 50:.1f}" y2="54" stroke="#38BDF8" stroke-width="2"/>')
        el.append(f'  <text x="{cx + 55:.1f}" y="57" fill="#38BDF8" font-family="monospace" font-size="8.5" font-weight="700">X</text>')
        el.append(f'  <line x1="{cx + 22:.1f}" y1="54" x2="{cx + 22:.1f}" y2="26" stroke="#22C55E" stroke-width="2"/>')
        el.append(f'  <text x="{cx + 22:.1f}" y="22" text-anchor="middle" fill="#22C55E" font-family="monospace" font-size="8.5" font-weight="700">Y</text>')
        el.append(f'  <text x="{cx:.1f}" y="82" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "motor":
        # Cylindrical DC / Stepper motor body + center shaft
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="36" fill="url(#metalGrad)" stroke="#475569" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="24" fill="#334155" stroke="#94A3B8" stroke-width="1.3"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="56" r="8" fill="#E2E8F0" stroke="#0F172A" stroke-width="1.6"/>')
        el.append(f'  <text x="{cx:.1f}" y="106" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "potentiometer":
        # Rotary potentiometer / encoder dial with pointer notch
        el.append(f'  <circle cx="{cx:.1f}" cy="54" r="34" fill="#1E293B" stroke="#94A3B8" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="54" r="24" fill="url(#metalGrad)" stroke="#334155" stroke-width="1.6"/>')
        el.append(f'  <line x1="{cx:.1f}" y1="54" x2="{cx + 15:.1f}" y2="38" stroke="#0F172A" stroke-width="3" stroke-linecap="round"/>')
        el.append(f'  <text x="{cx:.1f}" y="102" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "led":
        # Single glowing LED dome + resistor
        el.append(f'  <circle cx="{cx:.1f}" cy="46" r="24" fill="#EF4444" fill-opacity="0.25"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="46" r="16" fill="#EF4444" stroke="#FCA5A5" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx - 5:.1f}" cy="40" r="4.5" fill="#FECACA" fill-opacity="0.8"/>')
        el.append(f'  <rect x="{cx - 14:.1f}" y="72" width="28" height="8" rx="2" fill="#D97706" stroke="#FDE68A" stroke-width="1"/>')
        el.append(f'  <text x="{cx:.1f}" y="94" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "sensor_gas":
        # Metallic wire-mesh cylindrical MQ gas/smoke sensor
        el.append(f'  <circle cx="{cx:.1f}" cy="52" r="34" fill="#0F172A" stroke="#94A3B8" stroke-width="2"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="52" r="26" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.6"/>')
        for gx in (-14, -7, 0, 7, 14):
            el.append(f'  <line x1="{cx + gx:.1f}" y1="30" x2="{cx + gx:.1f}" y2="74" stroke="#475569" stroke-width="1" stroke-opacity="0.6"/>')
            el.append(f'  <line x1="{cx - 22:.1f}" y1="{52 + gx:.1f}" x2="{cx + 22:.1f}" y2="{52 + gx:.1f}" stroke="#475569" stroke-width="1" stroke-opacity="0.6"/>')
        el.append(f'  <text x="{cx:.1f}" y="100" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:14])}</text>')

    elif style == "temp_probe":
        # Metallic environmental / temperature sensor capsule
        el.append(f'  <rect x="{cx - 20:.1f}" y="20" width="40" height="44" rx="8" fill="url(#metalGrad)" stroke="#475569" stroke-width="1.6"/>')
        el.append(f'  <circle cx="{cx:.1f}" cy="38" r="7" fill="#1E293B" stroke="#94A3B8" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="82" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:14])}</text>')
        if visual.get("subtitle"):
            el.append(f'  <text x="{cx:.1f}" y="94" text-anchor="middle" fill="#CBD5E1" font-family="monospace" font-size="7.5">{escape(str(visual["subtitle"])[:16])}</text>')

    elif style == "power_module":
        # Buck/Boost power module: inductor + electrolytic caps + voltage trimpot
        el.append(f'  <circle cx="{cx - 38:.1f}" cy="46" r="16" fill="#111827" stroke="#94A3B8" stroke-width="1.8"/>')
        el.append(f'  <rect x="{cx - 12:.1f}" y="26" width="28" height="28" rx="4" fill="#334155" stroke="#CBD5E1" stroke-width="1.5"/>')
        el.append(f'  <text x="{cx + 2:.1f}" y="43" text-anchor="middle" fill="#F8FAFC" font-family="monospace" font-size="8" font-weight="700">330</text>')
        el.append(f'  <rect x="{cx + 24:.1f}" y="28" width="22" height="24" rx="2" fill="#2563EB" stroke="#93C5FD" stroke-width="1.2"/>')
        el.append(f'  <circle cx="{cx + 35:.1f}" cy="38" r="4" fill="#FBBF24"/>')
        el.append(f'  <text x="{cx:.1f}" y="80" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9" font-weight="700">{escape(silk_text[:15])}</text>')

    elif style != "dht":
        # Clean generic breakout module
        el.append(f'  <rect x="{cx - 32:.1f}" y="{cy - 22:.1f}" width="64" height="36" rx="4" fill="#0F172A" stroke="{accent}" stroke-width="1.2"/>')
        el.append(f'  <text x="{cx:.1f}" y="{cy - 2:.1f}" text-anchor="middle" fill="#F8FAFC" font-family="Helvetica,Arial,sans-serif" font-size="9.5" font-weight="700">{escape(silk_text[:15])}</text>')
        if visual.get("subtitle"):
            el.append(f'  <text x="{cx:.1f}" y="{cy + 10:.1f}" text-anchor="middle" fill="#94A3B8" font-family="monospace" font-size="7.5">{escape(str(visual["subtitle"])[:16])}</text>')

    return el
