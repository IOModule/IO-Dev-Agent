"""Core data structures, paths, and normalization utilities for IO Dev Agent."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DEV_LIB_DIR = BASE_DIR / "Dev"
PROJECTS_DIR = BASE_DIR / "Projects"
WEB_DIR = BASE_DIR / "web"


def ensure_dirs() -> None:
    DEV_LIB_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)


def slugify(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "unnamed"


def normalize_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.strip().lower())


def auto_wire_color(pin_a: str, pin_b: str, fallback: str = "#2563EB") -> str:
    """Choose sensible electronics wire colors automatically."""
    combined = f"{pin_a} {pin_b}".upper()
    if re.search(r"\b(5V|VBUS|VIN|12V|VCC_5V)\b", combined):
        return "#DC2626"  # Bright Red for 5V / high rail
    if re.search(r"\b(3\.3V|3V3|VCC|VDD|V\+)\b", combined):
        return "#EF4444"  # Red for 3.3V / VCC
    if (
        re.search(r"\b(GND|GROUND|VSS)\b", combined)
        or pin_a.strip() == "-"
        or pin_b.strip() == "-"
    ):
        return "#111827"  # Black for GND
    if re.search(r"\b(SDA)\b", combined):
        return "#2563EB"  # Blue for I2C SDA
    if re.search(r"\b(SCL)\b", combined):
        return "#D97706"  # Amber/Yellow for I2C SCL
    if re.search(r"\b(TX|TXD|MOSI)\b", combined):
        return "#0284C7"  # Sky Blue
    if re.search(r"\b(RX|RXD|MISO)\b", combined):
        return "#16A34A"  # Green
    if re.search(r"\b(SCK|SCLK|CLK)\b", combined):
        return "#9333EA"  # Purple
    if re.search(r"\b(CS|SS|NSS|RST|RESET)\b", combined):
        return "#EA580C"  # Orange
    if re.search(r"\b(DATA|DAT|SIG|OUT|IO|I/O|PWM|DIO0)\b", combined):
        return "#CA8A04"  # Gold/Yellow
    if pin_a.strip().upper() == "R" or pin_b.strip().upper() == "R":
        return "#EF4444"
    if pin_a.strip().upper() == "G" or pin_b.strip().upper() == "G":
        return "#16A34A"
    if pin_a.strip().upper() == "B" or pin_b.strip().upper() == "B":
        return "#2563EB"
    return fallback


DEFAULT_PROJECT_OPTIONS: dict[str, bool] = {
    "enable_erc": True,
    "enable_auto_suggest": True,
    "pdf_include_worksheet": True,
    "pdf_include_code": True,
    "pdf_clean_power_rails": True,
    "show_pin_numbers": True,
    "show_wire_notes": True,
}


def make_empty_project(name: str, author: str = "") -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "project_name": name.strip() or "Untitled Electronics Project",
        "slug": slugify(name or "untitled-project"),
        "author": author,
        "notes": "",
        "options": dict(DEFAULT_PROJECT_OPTIONS),
        "components": [],  # [{label, dev_id, x, y, rotation, width, height}]
        "wires": [],       # [{id, from_c, from_p, to_c, to_p, color, note, elbow_dx, elbow_dy}]
    }
