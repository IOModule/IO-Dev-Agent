"""Pinout Scout Subagent — Cache-first component researcher.

Workflow:
1. Check Dev/ library first. If present (and force_refresh=False), return cached spec immediately.
2. Otherwise, search trusted electronics documentation sources on the web.
3. Synthesize a verified structured spec.json via configured LLM (Gemini API, OpenAI-compatible,
   or local Ollama) — OR accept an externally researched spec via `ingest_spec()` (used by
   Antigravity subagents!).
4. Pass the spec to Board Artist to generate the lightweight custom SVG drawing & exact pin pads.
5. Save permanently into Dev/<id>/ so future projects reuse it instantaneously.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .board_artist import generate_board_svg, infer_board_style
from .datasheet_kb import lookup_verified_kb
from .library import DevLibrary
from .models import load_local_settings, slugify

TRUSTED_DOMAINS: tuple[str, ...] = (
    "espressif.com",
    "docs.espressif.com",
    "docs.arduino.cc",
    "arduino.cc",
    "raspberrypi.com",
    "datasheets.raspberrypi.com",
    "randomnerdtutorials.com",
    "lastminuteengineers.com",
    "learn.adafruit.com",
    "cdn-shop.adafruit.com",
    "waveshare.com",
    "components101.com",
    "sparkfun.com",
    "mischianti.org",
    "pinout.xyz",
    "st.com",
    "ti.com",
    "microchip.com",
    "semtech.com",
    "docs.ai-thinker.com",
    "seeedstudio.com",
    "wiki.seeedstudio.com",
    "heltec.org",
    "docs.heltec.org",
)

SCOUT_SYSTEM_PROMPT = """You are Pinout Scout, an expert hardware electronics engineer.
Given a component name and reference snippets from trusted datasheets/pinout guides, output ONLY a single valid JSON object (no markdown fences) describing the component with this exact schema:
{
  "id": "lowercase-kebab-slug-with-variant",
  "name": "Full Official Component Name",
  "short_name": "Short label for PCB silkscreen (<=14 chars)",
  "variant": "Specific physical board/package variant (e.g. 30-pin DevKit, 4-pin I2C)",
  "category": "mcu | sensor | display | actuator | rf | interface | power | generic",
  "default_label": "Short 2-6 char project label (e.g. C3, S3, OLED, DHT22, Bzr, LoRa)",
  "aliases": ["common", "search", "aliases"],
  "operating_voltage": "e.g. 3.3V (5V via USB)",
  "logic_level": "3.3V | 5V | 3.3V-5V",
  "max_pin_current_ma": 20,
  "verified": true,
  "visual": {
    "style": "esp32_devkit | esp32_mini | arduino_uno | pico | mcu | oled | lcd | dht | buzzer | rgb | led | button | servo | motor | relay | ultrasonic | pir | ldr | hall | rfid | gps | imu | potentiometer | sensor_gas | temp_probe | power_module | ttl | rf | lora | generic",
    "pcb_color": "#1E293B",
    "subtitle": "Short chip/freq subtitle",
    "has_antenna": false
  },
  "pins": [
    {
      "num": 1,
      "name": "Pin Name (e.g. GPIO4, VCC, GND, SDA)",
      "aliases": ["alternate names like RX, SDA, D4"],
      "side": "left | right | top | bottom",
      "type": "power | gnd | gpio | uart | i2c | spi | adc | pwm | signal | analog | reset",
      "voltage": "3.3V | 5V | 0V | 3.3V-5V",
      "capabilities": ["GPIO", "ADC", "PWM", "I2C_SDA", "I2C_SCL", "SPI_MOSI", "SPI_MISO", "SPI_SCK", "SPI_CS", "UART_TX", "UART_RX", "POWER_3V3", "POWER_5V", "POWER_IN", "GND", "DIGITAL_IN", "DIGITAL_OUT", "PWM_IN", "ONEWIRE_DATA"],
      "strapping": false,
      "input_only": false,
      "flash_pin": false,
      "notes": "Concise practical note for students"
    }
  ],
  "notes": ["Important hardware warnings, boot pins, voltage rules, pull-up notes"],
  "recommended_passives": [
    {"type": "resistor|capacitor|diode|antenna", "value": "e.g. 10kΩ", "qty": 1, "purpose": "Why it is needed"}
  ],
  "trusted_sources": [
    {"name": "Source title", "url": "https://..."}
  ]
}
Rules:
- Be electrically accurate. Never invent pins that do not exist.
- Include power (VCC/3V3/5V) and GND pins explicitly.
- Mark ESP32 strapping/flash/input-only pins accurately.
- Keep pin count practical and complete for the physical board header."""


class PinoutScout:
    """Subagent responsible for checking Dev/, researching new parts, and saving them."""

    def __init__(self, library: DevLibrary | None = None):
        self.library = library or DevLibrary()

    def ensure_component(
        self,
        query: str,
        *,
        force_refresh: bool = False,
        allow_draft_fallback: bool = True,
        save: bool = True,
        use_ollama: bool | None = None,
        ollama_model: str | None = None,
    ) -> dict[str, Any]:
        """Cache-first lookup & online datasheet research.

        When `save=False` (used by the GUI 'Research & Preview' button), returns a full
        unsaved preview `{status, source, spec, svg, search_hits}` so the user can inspect,
        edit pins visually, and choose whether to save to Dev/ or discard!
        """
        if not force_refresh:
            cached = self.library.find(query)
            # Only short-circuit on VERIFIED real parts; if a stale unverified 3-pin Draft
            # exists, re-research fresh so the user gets the full verified datasheet preview!
            is_stale_draft = bool(
                cached and (
                    not cached.get("verified")
                    or str(cached.get("variant", "")).lower().startswith("draft")
                )
            )
            if cached and not is_stale_draft:
                return {
                    "status": "cached",
                    "source": "Dev library (cached)",
                    "spec": cached,
                    "svg": self.library.get_svg(cached["id"]) or "",
                    "variants": self.library.find_variants(query),
                    "search_hits": cached.get("trusted_sources", []),
                }

        # 1. Search live trusted online sources
        search_hits = self.search_trusted_sources(query)

        # 2. Check built-in Verified Datasheet KB first (exact 40-pin RPi, Pico, ESP32, BME280, HC-SR04, etc.)
        spec = lookup_verified_kb(query)
        provider = "verified-datasheet-kb"

        if spec is not None:
            # Enrich with any extra live trusted URLs found
            existing_urls = {s.get("url") for s in spec.get("trusted_sources", [])}
            for h in search_hits[:3]:
                if h.get("trusted") == "yes" and h["url"] not in existing_urls:
                    spec.setdefault("trusted_sources", []).append({"name": h["title"] or h["domain"], "url": h["url"]})
        else:
            # 3. Fetch top trusted HTML pages for LLM synthesis or live HTML pinout table parsing
            html_pages = self._fetch_pages(search_hits[:4])
            context_snippets = self._pages_to_snippets(html_pages)

            # 4. Try LLM synthesis (Gemini -> OpenAI-compatible -> Local Ollama beside Internet)
            spec, provider = self._synthesize_with_llm(
                query,
                search_hits,
                context_snippets,
                use_ollama=use_ollama,
                ollama_model=ollama_model,
            )

            # 5. Live Trusted-Web HTML Pinout Table Extractor (zero-API-key real web parser!)
            if spec is None and html_pages:
                spec = self._extract_pinout_from_html(query, html_pages, search_hits)
                if spec is not None:
                    provider = "live-web-pinout-parser"

            if spec is None:
                if not allow_draft_fallback:
                    return {
                        "status": "needs_research",
                        "source": "no_llm_configured",
                        "query": query,
                        "search_hits": search_hits,
                        "message": "Component not found automatically. Edit pins in the preview modal or ask Antigravity to scout it.",
                    }
                spec = self._build_editable_draft(query, search_hits)
                provider = "editable-draft"

        if not save:
            preview_spec = self._normalize_spec(spec)
            svg_text, updated_spec = generate_board_svg(preview_spec)
            clean_hits = [{k: v for k, v in h.items() if not k.startswith("_")} for h in search_hits]
            return {
                "status": "preview",
                "source": provider,
                "spec": updated_spec,
                "svg": svg_text,
                "search_hits": clean_hits,
            }

        saved = self.ingest_spec(spec)
        clean_hits = [{k: v for k, v in h.items() if not k.startswith("_")} for h in search_hits]
        return {
            "status": "created" if saved.get("verified") else "draft_created",
            "source": provider,
            "spec": saved,
            "svg": self.library.get_svg(saved["id"]) or "",
            "search_hits": clean_hits,
        }

    def _normalize_spec(self, raw_spec: dict[str, Any], *, auto_infer_style: bool = True) -> dict[str, Any]:
        spec = dict(raw_spec)
        spec["id"] = slugify(spec.get("id") or spec.get("name") or "component")
        spec.setdefault("name", spec["id"].replace("-", " ").title())
        spec.setdefault("short_name", spec["name"][:14])
        spec.setdefault("variant", "Standard")
        spec.setdefault("category", "generic")
        spec.setdefault("default_label", re.sub(r"[^A-Za-z0-9]", "", spec["short_name"]).upper()[:6] or "DEV")
        spec.setdefault("operating_voltage", "3.3V-5V")
        spec.setdefault("logic_level", "3.3V")
        spec.setdefault("pins", [])
        spec.setdefault("notes", [])
        spec.setdefault("recommended_passives", [])
        spec.setdefault("trusted_sources", [])
        visual = dict(spec.get("visual") or {})
        if auto_infer_style and (visual.get("style") or "").strip().lower() in ("", "auto", "generic"):
            inferred = infer_board_style(spec)
            visual["style"] = inferred
            if not visual.get("pcb_color") or visual.get("pcb_color") == "#334155":
                visual.pop("pcb_color", None)
        spec["visual"] = visual
        return spec

    def ingest_spec(self, raw_spec: dict[str, Any], *, auto_infer_style: bool = True) -> dict[str, Any]:
        """Validate a researched spec, run Board Artist to draw SVG + pin coords, and save to Dev/."""
        spec = self._normalize_spec(raw_spec, auto_infer_style=auto_infer_style)
        svg_text, updated_spec = generate_board_svg(spec)
        return self.library.save_component(updated_spec, svg_content=svg_text)

    def search_trusted_sources(self, query: str, max_results: int = 6) -> list[dict[str, str]]:
        """Query trusted electronics documentation REST APIs directly (zero CAPTCHA, zero API key):
        LastMinuteEngineers, RandomNerdTutorials, ArduinoModules, and Mischianti.
        Caches rendered article HTML on each hit (`_html`) so pinout extraction needs no extra fetch!
        """
        wp_sources = [
            ("lastminuteengineers.com", "https://lastminuteengineers.com/wp-json/wp/v2/posts"),
            ("randomnerdtutorials.com", "https://randomnerdtutorials.com/wp-json/wp/v2/posts"),
            ("arduinomodules.info", "https://arduinomodules.info/wp-json/wp/v2/posts"),
            ("mischianti.org", "https://mischianti.org/wp-json/wp/v2/posts"),
        ]
        results: list[dict[str, str]] = []
        q_enc = urllib.parse.quote(query.strip())

        q_tokens = [t for t in re.split(r"[^a-z0-9]+", query.lower()) if len(t) >= 2]
        for domain, base_url in wp_sources:
            url = f"{base_url}?search={q_enc}&per_page=3"
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=6) as resp:
                    posts = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if not isinstance(posts, list):
                    continue
                for post in posts:
                    link = post.get("link") or ""
                    title_raw = (post.get("title") or {}).get("rendered") or ""
                    title = re.sub(r"<[^>]+>", "", title_raw).replace("&#038;", "&").replace("&#8211;", "-").replace("&#8217;", "'").strip()
                    content_html = (post.get("content") or {}).get("rendered") or ""
                    if not link:
                        continue
                    # Relevance guard: title or slug must match at least one core query token
                    title_slug = f"{title} {link}".lower()
                    overlap = sum(1 for t in q_tokens if t in title_slug)
                    if q_tokens and overlap == 0:
                        continue
                    results.append(
                        {
                            "title": title[:130],
                            "url": link,
                            "domain": domain,
                            "trusted": "yes",
                            "_score": overlap,
                            "_html": content_html,
                        }
                    )
            except Exception:
                continue

        results.sort(key=lambda r: (r.get("_score", 0), 1 if r["domain"] == "lastminuteengineers.com" else 0), reverse=True)
        return results[:max_results]

    def _fetch_pages(self, hits: list[dict[str, str]]) -> list[tuple[dict[str, str], str]]:
        """Use pre-fetched WP REST HTML if present, otherwise fetch raw HTML from trusted pages."""
        pages: list[tuple[dict[str, str], str]] = []
        for h in hits:
            if h.get("_html"):
                pages.append((h, h["_html"]))
                continue
            url = h["url"]
            if url.lower().endswith(".pdf"):
                continue
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "Mozilla/5.0 (compatible; IODevAgent/1.0)"},
                )
                with urllib.request.urlopen(req, timeout=6) as resp:
                    ctype = resp.headers.get("Content-Type", "")
                    if "text/html" not in ctype and "text/plain" not in ctype:
                        continue
                    raw = resp.read(180_000).decode("utf-8", errors="ignore")
                pages.append((h, raw))
            except Exception:
                continue
        return pages

    def _pages_to_snippets(self, pages: list[tuple[dict[str, str], str]]) -> str:
        chunks: list[str] = []
        for h, raw in pages:
            cleaned = re.sub(r"<(script|style|nav|footer)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
            text = re.sub(r"<[^>]+>", " ", cleaned)
            text = re.sub(r"\s+", " ", text).strip()
            chunks.append(f"SOURCE: {h['title']} ({h['url']})\n{text[:2400]}")
        return "\n\n---\n\n".join(chunks)

    def _extract_pinout_from_html(
        self,
        query: str,
        pages: list[tuple[dict[str, str], str]],
        search_hits: list[dict[str, str]],
    ) -> dict[str, Any] | None:
        """Zero-API-key real HTML pinout extractor for trusted electronics tutorials.
        Supports BOTH HTML pinout tables (<table>) AND pinout bold-list sections
        (<p><strong>PIN</strong> ...</p> / <li><strong>PIN</strong> ...</li>).
        """
        best_pins: list[dict[str, Any]] = []
        best_source: dict[str, str] | None = None
        detected_volt = "3.3V-5V"

        exact_pin_names = {
            "vcc", "vdd", "gnd", "3v3", "3.3v", "5v", "sda", "scl", "tx", "txd", "rx", "rxd",
            "mosi", "miso", "sck", "sclk", "data", "dat", "out", "in", "rst", "reset", "en",
            "vin", "vbus", "clk", "dio", "cs", "ss", "nss", "ce", "irq", "int", "trig", "echo",
            "dt", "step", "dir", "ms1", "ms2", "ms3", "slp", "sleep", "vmot", "a0", "d0", "ant",
            "e+", "e-", "a+", "a-", "b+", "b-", "1a", "1b", "2a", "2b", "ena", "enb", "s", "+", "-",
            "ird", "rd", "sdi", "sdo", "csb", "sw", "key", "bat", "vbat", "sqw", "32k",
        }
        non_pin_words = {
            "note", "warning", "tip", "important", "example", "pin", "pins", "pinout",
            "arduino", "esp32", "module", "sensor", "wiring", "code", "library",
            "transmitter", "receiver", "power", "specifications", "features", "overview",
            "parameter", "description", "function", "signal", "value", "default",
        }

        def is_pin_like_name(pname: str) -> bool:
            pl = pname.lower()
            if pl in non_pin_words:
                return False
            if pl in exact_pin_names:
                return True
            return bool(re.match(r"^(?:gpio|gp|io|dio|in|out|d|a|p|ms|en|cs)\d{1,2}$", pl))

        for hit, html in pages:
            html_low = html.lower()
            if "3.3v" in html_low and "5v" not in html_low:
                detected_volt = "3.3V"
            elif "5v" in html_low and "3.3v" not in html_low:
                detected_volt = "5V"

            # Strategy 0 (Highest Accuracy): Semantic <span class="pinout ...">PIN</span> tags!
            pinout_sec = re.search(r"<h[2-4][^>]*>[^<]*pinout[^<]*</h[2-4]>(.*?)(?:<h2\b|$)", html, flags=re.I | re.S)
            if pinout_sec:
                chunk = pinout_sec.group(1)[:12000]
                seen_names: set[str] = set()
                parsed_span: list[tuple[int, str, str]] = []
                for m in re.finditer(
                    r"<(?:p|li)[^>]*>\s*<span[^>]*class=[\"'][^\"']*pinout[^\"']*[\"'][^>]*>([^<]{1,20})</span>\s*(.*?)</(?:p|li)>",
                    chunk,
                    flags=re.I | re.S,
                ):
                    pname = re.sub(r"\s+", "", m.group(1)).strip().rstrip(":,")
                    pdesc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()[:130]
                    if not pname or pname.upper() in seen_names or len(pname) > 14:
                        continue
                    seen_names.add(pname.upper())
                    parsed_span.append((len(parsed_span) + 1, pname, pdesc))

                if len(parsed_span) >= 2 and len(parsed_span) > len(best_pins):
                    best_pins = _rows_to_pin_dicts(parsed_span, detected_volt)
                    best_source = hit
                    break  # Exact semantic pinout tags found — top quality!

            # Strategy A: Extract from HTML <table> rows (strict exact/boundary pin check)
            for tbl in re.findall(r"<table[^>]*>.*?</table>", html, flags=re.I | re.S):
                rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tbl, flags=re.I | re.S)
                if len(rows) < 2 or len(rows) > 46:
                    continue
                parsed_rows: list[tuple[int, str, str]] = []
                for r_idx, row in enumerate(rows):
                    cells = [
                        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                        for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.I | re.S)
                    ]
                    if len(cells) < 2:
                        continue
                    head_blob = " ".join(cells[:2]).lower()
                    if r_idx == 0 and any(w in head_blob for w in ("pin", "name", "description", "function", "signal", "parameter")):
                        continue
                    c0, c1 = cells[0], cells[1]
                    if c0.isdigit() and len(cells) >= 2 and 1 <= len(c1) <= 16:
                        pnum, pname = int(c0), c1
                        pdesc = cells[2] if len(cells) > 2 else ""
                    elif 1 <= len(c0) <= 16:
                        pnum, pname = len(parsed_rows) + 1, c0
                        pdesc = c1
                    else:
                        continue
                    if not re.match(r"^[A-Za-z0-9_./+\-]{1,14}$", pname) or pname.lower() in non_pin_words:
                        continue
                    parsed_rows.append((pnum, pname, pdesc[:120]))

                pin_like = sum(1 for _, pn, _ in parsed_rows if is_pin_like_name(pn))
                if len(parsed_rows) >= 2 and pin_like >= 2 and (pin_like / len(parsed_rows)) >= 0.45 and len(parsed_rows) > len(best_pins):
                    best_pins = _rows_to_pin_dicts(parsed_rows, detected_volt)
                    best_source = hit

            # Strategy B: Extract from Pinout heading followed by <strong>PIN</strong> paragraphs / list items
            if pinout_sec and not best_pins:
                chunk = pinout_sec.group(1)[:8000]
                seen_names = set()
                parsed_list: list[tuple[int, str, str]] = []
                for m in re.finditer(
                    r"<(?:p|li)[^>]*>\s*(?:<span[^>]*>)?\s*<(?:strong|b)[^>]*>([^<]{1,22})</(?:strong|b)>\s*(?:</span>)?\s*[:\-–—]?\s*(.*?)</(?:p|li)>",
                    chunk,
                    flags=re.I | re.S,
                ):
                    raw_name = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(":,-")
                    pname = raw_name.split()[0] if raw_name else ""
                    pdesc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()[:130]
                    if (
                        not pname
                        or not re.match(r"^[A-Za-z0-9_./+\-]{1,14}$", pname)
                        or pname.lower() in non_pin_words
                        or pname.upper() in seen_names
                    ):
                        continue
                    if is_pin_like_name(pname):
                        seen_names.add(pname.upper())
                        parsed_list.append((len(parsed_list) + 1, pname, pdesc))

                if len(parsed_list) >= 2 and len(parsed_list) > len(best_pins):
                    best_pins = _rows_to_pin_dicts(parsed_list, detected_volt)
                    best_source = hit

        if not best_pins:
            return None

        clean_hits = [{k: v for k, v in h.items() if not k.startswith("_")} for h in search_hits]
        draft = self._build_editable_draft(query, clean_hits)
        draft["variant"] = f"Extracted from {best_source['domain'] if best_source else 'trusted web'} ({len(best_pins)} pins)"
        draft["pins"] = best_pins
        draft["operating_voltage"] = detected_volt
        draft["logic_level"] = detected_volt
        draft["verified"] = False
        draft["visual"]["subtitle"] = f"{len(best_pins)}-Pin"
        draft["notes"] = [
            f"Pinout automatically extracted from trusted guide: {best_source['title']} ({best_source['url']})." if best_source else "Pinout extracted from trusted web guide.",
            "Review pin names, sides, and voltages in the Visual Pin Editor, then click Save to Official Dev/.",
        ]
        return draft

    def _synthesize_with_llm(
        self,
        query: str,
        search_hits: list[dict[str, str]],
        snippets: str,
        *,
        use_ollama: bool | None = None,
        ollama_model: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """Try Gemini API -> OpenAI-compatible API -> local Ollama (when enabled)."""
        has_web = bool(snippets.strip() or search_hits)
        clean_hits = [{k: v for k, v in h.items() if not k.startswith("_")} for h in search_hits[:5]]
        user_prompt = (
            f"Component requested: {query}\n\n"
            f"Trusted search hits:\n{json.dumps(clean_hits, indent=2)}\n\n"
            f"Reference excerpts:\n{snippets or '(No live web snippets fetched; use verified datasheet knowledge.)'}\n\n"
            "Return ONLY the JSON object."
        )

        # 1. Gemini API
        gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if gemini_key:
            model = os.environ.get("IO_DEV_GEMINI_MODEL", "gemini-2.5-flash")
            spec = self._call_gemini(gemini_key, model, user_prompt)
            if spec:
                return spec, f"gemini:{model}"

        # 2. OpenAI-compatible API
        openai_key = os.environ.get("OPENAI_API_KEY")
        if openai_key:
            base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            model = os.environ.get("IO_DEV_OPENAI_MODEL", "gpt-4o-mini")
            spec = self._call_openai_compat(base, openai_key, model, user_prompt)
            if spec:
                return spec, f"openai:{model}"

        # 3. Local Ollama (free, runs beside Internet or offline when toggled ON)
        cfg = load_local_settings()
        allow_ollama = cfg["use_ollama"] if use_ollama is None else bool(use_ollama)
        if allow_ollama:
            base_url = cfg["ollama_url"]
            chosen = self._detect_ollama_model(
                preferred_model=ollama_model if ollama_model is not None else cfg.get("ollama_model", ""),
                ollama_url=base_url,
            )
            if chosen:
                spec = self._call_ollama(chosen, user_prompt, ollama_url=base_url)
                if spec and isinstance(spec.get("pins"), list) and len(spec.get("pins", [])) >= 2:
                    mode_tag = "web+ollama" if has_web else "ollama-local"
                    if clean_hits and not spec.get("trusted_sources"):
                        spec["trusted_sources"] = [
                            {"name": h.get("title") or h.get("domain", ""), "url": h.get("url", "")}
                            for h in clean_hits[:3]
                            if h.get("url")
                        ]
                    return spec, f"{mode_tag}:{chosen}"

        return None, "none"

    def _call_gemini(self, api_key: str, model: str, user_prompt: str) -> dict[str, Any] | None:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
        payload = {
            "system_instruction": {"parts": [{"text": SCOUT_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return _extract_json(text)
        except Exception:
            return None

    def _call_openai_compat(self, base: str, api_key: str, model: str, user_prompt: str) -> dict[str, Any] | None:
        url = f"{base}/chat/completions"
        payload = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": SCOUT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"]
            return _extract_json(text)
        except Exception:
            return None

    def get_ollama_status(self, ollama_url: str | None = None) -> dict[str, Any]:
        """Probe local Ollama daemon and return running status, installed models, and saved settings."""
        cfg = load_local_settings()
        base = (ollama_url or cfg["ollama_url"]).rstrip("/")
        models: list[str] = []
        running = False
        try:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
            running = True
        except Exception:
            running = False

        active_model = self._pick_best_ollama_model(
            models, preferred=os.environ.get("IO_DEV_OLLAMA_MODEL") or cfg.get("ollama_model", "")
        )
        return {
            "use_ollama": bool(cfg["use_ollama"]),
            "ollama_url": base,
            "ollama_model": cfg.get("ollama_model", ""),
            "active_model": active_model or "",
            "running": running,
            "models": models,
        }

    @staticmethod
    def _pick_best_ollama_model(models: list[str], preferred: str = "") -> str | None:
        if not models:
            return None
        if preferred and preferred in models:
            return preferred
        if preferred:
            p_low = preferred.lower()
            for m in models:
                if m.lower().startswith(p_low):
                    return m
        priority = ("llama3.2", "qwen2.5-coder", "qwen2.5", "llama3.1", "llama3", "mistral", "gemma")
        for prefix in priority:
            for m in models:
                if prefix in m.lower():
                    return m
        return models[0]

    def _detect_ollama_model(
        self,
        *,
        preferred_model: str = "",
        ollama_url: str = "http://127.0.0.1:11434",
    ) -> str | None:
        explicit = os.environ.get("IO_DEV_OLLAMA_MODEL") or preferred_model
        base = ollama_url.rstrip("/")
        try:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
            if explicit and models:
                picked = self._pick_best_ollama_model(models, preferred=explicit)
                if picked:
                    return picked
            return self._pick_best_ollama_model(models)
        except Exception:
            return None

    def _call_ollama(
        self,
        model: str,
        user_prompt: str,
        *,
        ollama_url: str = "http://127.0.0.1:11434",
    ) -> dict[str, Any] | None:
        base = ollama_url.rstrip("/")
        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": SCOUT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            req = urllib.request.Request(
                f"{base}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data.get("message", {}).get("content", "")
            return _extract_json(text)
        except Exception:
            return None

    @staticmethod
    def _build_editable_draft(query: str, hits: list[dict[str, str]]) -> dict[str, Any]:
        """Fallback editable draft spec if no LLM provider is configured."""
        q_low = query.lower()
        style = "generic"
        category = "sensor"
        pins = [
            {"num": 1, "name": "VCC", "aliases": ["3V3", "5V"], "side": "bottom", "type": "power", "voltage": "3.3V-5V", "capabilities": ["POWER_IN"], "notes": "Supply voltage — verify datasheet"},
            {"num": 2, "name": "SIG", "aliases": ["OUT", "DATA"], "side": "bottom", "type": "signal", "voltage": "3.3V-5V", "capabilities": ["DIGITAL_OUT"], "notes": "Signal pin — edit in Dev Library if needed"},
            {"num": 3, "name": "GND", "aliases": ["G", "-"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
        ]
        if any(k in q_low for k in ("esp", "stm32", "arduino", "pico", "rp2040", "nano", "mega", "teensy")):
            category = "mcu"
            style = "mcu"
        elif any(k in q_low for k in ("oled", "lcd", "tft", "display", "screen")):
            category = "display"
            style = "oled"
            pins = [
                {"num": 1, "name": "GND", "aliases": [], "side": "top", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
                {"num": 2, "name": "VCC", "aliases": [], "side": "top", "type": "power", "voltage": "3.3V-5V", "capabilities": ["POWER_IN"], "notes": "Power"},
                {"num": 3, "name": "SCL", "aliases": [], "side": "top", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SCL"], "notes": "I2C Clock"},
                {"num": 4, "name": "SDA", "aliases": [], "side": "top", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SDA"], "notes": "I2C Data"},
            ]
        elif any(k in q_low for k in ("lora", "rf", "nrf24", "cc1101", "sx1262", "sx1278")):
            category = "rf"
            style = "lora"
        elif "rgb" in q_low:
            category = "actuator"
            style = "rgb"
            pins = [
                {"num": 1, "name": "R", "aliases": ["RED"], "side": "bottom", "type": "pwm", "voltage": "3.3V-5V", "capabilities": ["PWM_IN"], "notes": "Red channel (220Ω resistor)"},
                {"num": 2, "name": "G", "aliases": ["GREEN"], "side": "bottom", "type": "pwm", "voltage": "3.3V-5V", "capabilities": ["PWM_IN"], "notes": "Green channel (220Ω resistor)"},
                {"num": 3, "name": "B", "aliases": ["BLUE"], "side": "bottom", "type": "pwm", "voltage": "3.3V-5V", "capabilities": ["PWM_IN"], "notes": "Blue channel (220Ω resistor)"},
                {"num": 4, "name": "-", "aliases": ["GND", "CATHODE"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Common cathode (-) to GND"},
            ]
        elif any(k in q_low for k in ("relay", "servo", "motor", "led", "buzzer")):
            category = "actuator"

        return {
            "id": slugify(query),
            "name": query.strip(),
            "short_name": query.strip()[:14],
            "variant": "Draft (Edit pins or run with LLM / Antigravity to verify)",
            "category": category,
            "default_label": re.sub(r"[^A-Za-z0-9]", "", query.upper())[:5] or "DEV",
            "aliases": [query.strip().lower()],
            "operating_voltage": "3.3V–5V (verify)",
            "logic_level": "3.3V",
            "verified": False,
            "visual": {"style": style, "pcb_color": "#334155", "subtitle": "DRAFT"},
            "pins": pins,
            "notes": [
                "Auto-generated draft because no LLM key (GEMINI_API_KEY / OPENAI_API_KEY / Ollama) was configured.",
                "Edit pins directly in the Dev Library tab or ask Antigravity to research & verify this part.",
            ],
            "recommended_passives": [],
            "trusted_sources": [
                {"name": h["title"] or h["domain"], "url": h["url"]} for h in hits[:4]
            ],
        }


def _rows_to_pin_dicts(parsed_rows: list[tuple[int, str, str]], detected_volt: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    total = len(parsed_rows)
    for idx, (pnum, pname, pdesc) in enumerate(parsed_rows):
        side = "bottom" if total <= 6 else ("left" if idx < (total + 1) // 2 else "right")
        ptype, caps, pvolt = _classify_parsed_pin(pname, pdesc, detected_volt)
        out.append(
            {
                "num": pnum,
                "name": pname,
                "aliases": [],
                "side": side,
                "type": ptype,
                "voltage": pvolt,
                "capabilities": caps,
                "notes": pdesc,
            }
        )
    return out


def _classify_parsed_pin(name: str, desc: str, default_volt: str) -> tuple[str, list[str], str]:
    u = name.upper()
    d = desc.upper()
    if u in ("GND", "GROUND", "VSS", "-"):
        return "gnd", ["GND"], "0V"
    if any(k in u for k in ("5V", "VBUS")):
        return "power", ["POWER_5V"], "5V"
    if any(k in u for k in ("3V3", "3.3V")):
        return "power", ["POWER_3V3"], "3.3V"
    if any(k in u for k in ("VCC", "VDD", "VIN")):
        return "power", ["POWER_IN"], default_volt
    if "SDA" in u:
        return "i2c", ["GPIO", "I2C_SDA"], default_volt
    if "SCL" in u:
        return "i2c", ["GPIO", "I2C_SCL"], default_volt
    if "TX" in u:
        return "uart", ["GPIO", "UART_TX"], default_volt
    if "RX" in u:
        return "uart", ["GPIO", "UART_RX"], default_volt
    if "MOSI" in u:
        return "spi", ["GPIO", "SPI_MOSI"], default_volt
    if "MISO" in u:
        return "spi", ["GPIO", "SPI_MISO"], default_volt
    if "SCK" in u or "SCLK" in u:
        return "spi", ["GPIO", "SPI_SCK"], default_volt
    if u in ("CS", "SS", "NSS", "CE0", "CE1"):
        return "spi", ["GPIO", "SPI_CS"], default_volt
    if "RST" in u or "RESET" in u or u == "EN":
        return "reset", ["RESET"], default_volt
    if "PWM" in u or "PWM" in d:
        return "pwm", ["GPIO", "PWM"], default_volt
    if "ADC" in u or re.match(r"^A\d+$", u):
        return "adc", ["GPIO", "ADC"], default_volt
    return "gpio", ["GPIO"], default_volt


def _extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None
