"""Cache-first persistent Dev component library manager.

Rule: Once a component (MCU, sensor, display, RF/LoRa module, actuator, etc.) is saved
in Dev/<id>/spec.json + drawing.svg, we load it directly from Dev/ without re-searching.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any

from .models import DEV_LIB_DIR, ensure_dirs, normalize_token, slugify

INDEX_FILE = DEV_LIB_DIR / "index.json"


class DevLibrary:
    """Manages the accumulating persistent component library under Dev/."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else DEV_LIB_DIR
        self.index_path = self.root / "index.json"
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.index_path.exists():
            self.rebuild_index()

    def list_components(self, category: str | None = None) -> list[dict[str, Any]]:
        """Return lightweight summary entries for all components in Dev/."""
        idx = self._load_index()
        items = list(idx.get("components", {}).values())
        if category and category.lower() != "all":
            cat = category.lower()
            items = [i for i in items if i.get("category", "").lower() == cat]
        items.sort(key=lambda x: (x.get("category", "zzz"), x.get("name", "").lower()))
        return items

    def get(self, dev_id: str) -> dict[str, Any] | None:
        """Load full spec.json for a component by exact dev_id."""
        spec_path = self.root / dev_id / "spec.json"
        if not spec_path.exists():
            return None
        with open(spec_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def get_svg(self, dev_id: str) -> str | None:
        """Load the custom SVG drawing for a component."""
        svg_path = self.root / dev_id / "drawing.svg"
        if not svg_path.exists():
            return None
        return svg_path.read_text(encoding="utf-8")

    def find(self, query: str) -> dict[str, Any] | None:
        """Cache-first lookup by exact id, name, alias, or strong fuzzy match.

        Returns full spec dict if found in Dev/, or None if this part needs researching.
        """
        if not query or not query.strip():
            return None
        q_raw = query.strip()
        q_slug = slugify(q_raw)
        q_norm = normalize_token(q_raw)

        # 1. Direct directory hit
        direct = self.get(q_slug)
        if direct:
            return direct

        idx = self._load_index()
        comps = idx.get("components", {})

        # 2. Exact alias / name normalized match
        for cid, meta in comps.items():
            candidates = [cid, meta.get("name", ""), meta.get("default_label", "")]
            candidates.extend(meta.get("aliases", []))
            for cand in candidates:
                if cand and normalize_token(cand) == q_norm:
                    return self.get(cid)

        # 2b. Verified alias contained inside a longer descriptive prompt
        # e.g. "RGB SMD 4 pins common -" -> matches alias "rgb smd" on rgb-led-smd!
        # e.g. "DHT22 temp humidity module" -> matches alias "dht22" on dht22!
        filler = {
            "module", "board", "sensor", "pin", "pins", "inch", "common",
            "cathode", "anode", "negative", "positive", "with", "for", "the", "a", "an",
            "led", "temp", "humidity", "display", "screen", "switch",
        }
        q_raw_tokens = re_split_tokens(q_raw)
        q_core_tokens = [t for t in q_raw_tokens if t not in filler] or q_raw_tokens

        alias_hits: list[tuple[int, int, str]] = []
        for cid, meta in comps.items():
            is_verified = 1 if meta.get("verified") else 0
            for al in [meta.get("name", ""), cid] + list(meta.get("aliases", [])):
                al_tokens = re_split_tokens(al)
                if not al_tokens:
                    continue
                # Avoid tiny 1-2 char aliases matching accidentally inside unrelated phrases
                if len(al_tokens) == 1 and len(al_tokens[0]) <= 2:
                    continue
                if all(t in q_raw_tokens for t in al_tokens):
                    alias_hits.append((is_verified, len(al_tokens), cid))

        if alias_hits:
            alias_hits.sort(key=lambda x: (x[0], x[1]), reverse=True)
            return self.get(alias_hits[0][2])

        # 3. Core token-subset match (ignoring descriptive filler words)
        if not q_core_tokens:
            return None

        scored: list[tuple[int, float, str]] = []
        for cid, meta in comps.items():
            haystack_parts = [cid, meta.get("name", ""), meta.get("variant", "")]
            haystack_parts.extend(meta.get("aliases", []))
            haystack_tokens = set()
            for part in haystack_parts:
                haystack_tokens.update(re_split_tokens(part))
            haystack_norm = normalize_token(" ".join(haystack_parts))

            matched = sum(
                1 for t in q_core_tokens if t in haystack_tokens or t in haystack_norm
            )
            if matched == len(q_core_tokens):
                score = matched / max(1, len(haystack_tokens)) + (
                    0.5 if q_norm in haystack_norm else 0.0
                )
                scored.append((1 if meta.get("verified") else 0, score, cid))

        if scored:
            scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
            return self.get(scored[0][2])

        return None

    def find_variants(self, query: str) -> list[dict[str, Any]]:
        """Return all matching variants in Dev/ for disambiguation (e.g., ESP32-S3 boards)."""
        q_tokens = [t for t in re_split_tokens(query) if t]
        if not q_tokens:
            return []
        idx = self._load_index()
        matches: list[dict[str, Any]] = []
        for cid, meta in idx.get("components", {}).items():
            haystack = " ".join(
                [cid, meta.get("name", ""), meta.get("variant", "")]
                + meta.get("aliases", [])
            ).lower()
            if all(t in haystack for t in q_tokens):
                matches.append(meta)
        return matches

    def search(self, query: str) -> list[dict[str, Any]]:
        """Search Dev/ catalog for UI search bar."""
        all_items = self.list_components()
        if not query or not query.strip():
            return all_items
        q = query.strip().lower()
        q_tokens = re_split_tokens(q)
        out = []
        for item in all_items:
            blob = " ".join(
                [
                    item.get("id", ""),
                    item.get("name", ""),
                    item.get("category", ""),
                    item.get("variant", ""),
                    item.get("default_label", ""),
                    " ".join(item.get("aliases", [])),
                ]
            ).lower()
            if q in blob or all(t in blob for t in q_tokens):
                out.append(item)
        return out

    def save_component(
        self, spec: dict[str, Any], svg_content: str | None = None
    ) -> dict[str, Any]:
        """Persist a component spec + optional SVG drawing into Dev/<id>/ and update index."""
        ensure_dirs()
        dev_id = slugify(spec.get("id") or spec.get("name") or "component")
        spec = dict(spec)
        spec["id"] = dev_id
        now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
        spec.setdefault("created_at", now)
        spec["updated_at"] = now
        spec.setdefault("drawing_file", "drawing.svg")
        spec.setdefault("aliases", [])
        spec.setdefault("notes", [])
        spec.setdefault("recommended_passives", [])
        spec.setdefault("trusted_sources", [])
        spec.setdefault("pins", [])

        comp_dir = self.root / dev_id
        comp_dir.mkdir(parents=True, exist_ok=True)

        if svg_content is not None:
            (comp_dir / "drawing.svg").write_text(svg_content, encoding="utf-8")

        spec_path = comp_dir / "spec.json"
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f, indent=2, ensure_ascii=False)

        self._update_index_entry(spec)
        return spec

    def delete_component(self, dev_id: str) -> bool:
        """Delete a component from Dev/."""
        comp_dir = self.root / dev_id
        if not comp_dir.exists():
            return False
        for child in comp_dir.iterdir():
            if child.is_file():
                child.unlink()
        comp_dir.rmdir()
        self.rebuild_index()
        return True

    def resolve_pin(self, spec: dict[str, Any], pin_query: str) -> dict[str, Any] | None:
        """Resolve a pin name, alias, or physical pin number on a component spec.

        Examples:
          - 'RX' -> GPIO20 (aliases: ['RX', 'U0RXD']) on ESP32-C3
          - 'GPIO4' or '4' or 'D4' -> GPIO4
          - '3V3' or '3.3V' -> 3V3
        """
        if not pin_query:
            return None
        raw = pin_query.strip()
        q_upper = raw.upper()
        q_norm = normalize_token(raw)
        pins = spec.get("pins", [])

        # 1. Exact name match
        for p in pins:
            if p.get("name", "").upper() == q_upper:
                return p

        # 2. Exact alias match
        for p in pins:
            for al in p.get("aliases", []):
                if al.upper() == q_upper:
                    return p

        # 3. Normalized name/alias match (e.g. 3.3V vs 3V3)
        # Note: Do NOT map single-letter 'G' to GND here because RGB LEDs use 'G' for Green!
        vol_aliases = {
            "33v": {"3v3", "33v", "vcc33", "3v"},
            "3v3": {"3v3", "33v", "vcc33", "3v"},
            "gnd": {"gnd", "ground", "vss"},
            "vcc": {"vcc", "vdd", "vin", "v"},
        }
        equiv = vol_aliases.get(q_norm, {q_norm})
        for p in pins:
            pn = normalize_token(p.get("name", ""))
            if pn in equiv:
                return p
            for al in p.get("aliases", []):
                if normalize_token(al) in equiv:
                    return p

        # 4. Physical pin number match (e.g., "#12" or "pin12")
        num_str = raw.lstrip("#").lower().replace("pin", "").strip()
        if num_str.isdigit():
            target_num = int(num_str)
            for p in pins:
                if p.get("num") == target_num:
                    return p

        return None

    def rebuild_index(self) -> dict[str, Any]:
        """Scan all Dev/*/spec.json folders and write Dev/index.json."""
        entries: dict[str, Any] = {}
        if self.root.exists():
            for child in sorted(self.root.iterdir()):
                if child.is_dir():
                    sp = child / "spec.json"
                    if sp.exists():
                        try:
                            spec = json.loads(sp.read_text(encoding="utf-8"))
                            entries[spec["id"]] = self._summary_of(spec)
                        except Exception:
                            continue
        data = {
            "updated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "count": len(entries),
            "components": entries,
        }
        self.index_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data

    def _update_index_entry(self, spec: dict[str, Any]) -> None:
        idx = self._load_index()
        idx.setdefault("components", {})[spec["id"]] = self._summary_of(spec)
        idx["count"] = len(idx["components"])
        idx["updated_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
        self.index_path.write_text(json.dumps(idx, indent=2, ensure_ascii=False), encoding="utf-8")

    def _load_index(self) -> dict[str, Any]:
        if not self.index_path.exists():
            return self.rebuild_index()
        try:
            return json.loads(self.index_path.read_text(encoding="utf-8"))
        except Exception:
            return self.rebuild_index()

    @staticmethod
    def _summary_of(spec: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": spec["id"],
            "name": spec.get("name", spec["id"]),
            "variant": spec.get("variant", ""),
            "category": spec.get("category", "generic"),
            "default_label": spec.get("default_label", spec["id"].upper()[:6]),
            "aliases": spec.get("aliases", []),
            "operating_voltage": spec.get("operating_voltage", ""),
            "logic_level": spec.get("logic_level", ""),
            "pin_count": len(spec.get("pins", [])),
            "verified": bool(spec.get("verified", False)),
            "updated_at": spec.get("updated_at", ""),
        }


def re_split_tokens(text: str) -> list[str]:
    import re
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]
