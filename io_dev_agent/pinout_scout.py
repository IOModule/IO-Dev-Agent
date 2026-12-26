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

from .board_artist import generate_board_svg
from .library import DevLibrary
from .models import slugify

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
    "style": "esp32_devkit | esp32_mini | arduino_uno | pico | mcu | oled | dht | buzzer | rgb | button | ttl | rf | lora | generic",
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
    ) -> dict[str, Any]:
        """Cache-first lookup: returns existing Dev/ spec, or researches + draws + saves it."""
        if not force_refresh:
            cached = self.library.find(query)
            if cached:
                return {
                    "status": "cached",
                    "source": "Dev library (cached)",
                    "spec": cached,
                    "variants": self.library.find_variants(query),
                }

        # Not in Dev/ yet — search trusted web sources
        search_hits = self.search_trusted_sources(query)
        context_snippets = self._fetch_snippets(search_hits[:3])

        # Try LLM synthesis (Gemini -> OpenAI-compatible -> Local Ollama)
        spec, provider = self._synthesize_with_llm(query, search_hits, context_snippets)

        if spec is None:
            if not allow_draft_fallback:
                return {
                    "status": "needs_research",
                    "source": "no_llm_configured",
                    "query": query,
                    "search_hits": search_hits,
                    "message": (
                        "Component not in Dev/ yet and no standalone LLM (GEMINI_API_KEY, "
                        "OPENAI_API_KEY, or local Ollama model) is active. You can either "
                        "configure an LLM, add it manually in the Dev Library tab, or ask "
                        "Antigravity to research and add it."
                    ),
                }
            spec = self._build_editable_draft(query, search_hits)
            provider = "draft-template"

        saved = self.ingest_spec(spec)
        return {
            "status": "created" if saved.get("verified") else "draft_created",
            "source": provider,
            "spec": saved,
            "search_hits": search_hits,
        }

    def ingest_spec(self, raw_spec: dict[str, Any]) -> dict[str, Any]:
        """Validate a researched spec, run Board Artist to draw SVG + pin coords, and save to Dev/."""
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

        # Run Board Artist subagent to produce lightweight custom SVG + synced pin coordinates
        svg_text, updated_spec = generate_board_svg(spec)
        return self.library.save_component(updated_spec, svg_content=svg_text)

    def search_trusted_sources(self, query: str, max_results: int = 6) -> list[dict[str, str]]:
        """Search DuckDuckGo Lite for pinout/datasheet pages and rank trusted domains first."""
        q = urllib.parse.quote_plus(f"{query} pinout datasheet pins")
        url = f"https://lite.duckduckgo.com/lite/?q={q}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; IODevAgent/1.0; +https://github.com/IOModule)",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
        except Exception:
            return []

        results: list[dict[str, str]] = []
        # Extract result links from DDG Lite HTML
        for match in re.finditer(
            r'<a[^>]+class=["\']result-link["\'][^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            html,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            href = match.group(1).strip()
            title = re.sub(r"<[^>]+>", "", match.group(2)).strip()
            if "uddg=" in href:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                href = parsed.get("uddg", [href])[0]
            if not href.startswith("http"):
                continue
            domain = urllib.parse.urlparse(href).netloc.lower().lstrip("www.")
            trusted = any(domain == td or domain.endswith("." + td) for td in TRUSTED_DOMAINS)
            results.append(
                {
                    "title": title[:120],
                    "url": href,
                    "domain": domain,
                    "trusted": "yes" if trusted else "no",
                }
            )

        # Deduplicate and rank trusted domains first
        seen: set[str] = set()
        unique: list[dict[str, str]] = []
        for r in results:
            if r["url"] not in seen:
                seen.add(r["url"])
                unique.append(r)
        unique.sort(key=lambda r: (0 if r["trusted"] == "yes" else 1))
        return unique[:max_results]

    def _fetch_snippets(self, hits: list[dict[str, str]]) -> str:
        """Fetch lightweight text excerpts from top HTML pages (skipping binary PDFs)."""
        chunks: list[str] = []
        for h in hits:
            url = h["url"]
            if url.lower().endswith(".pdf"):
                chunks.append(f"[PDF Reference] {h['title']} ({url})")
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
                    raw = resp.read(120_000).decode("utf-8", errors="ignore")
                # Strip scripts, styles, and tags
                raw = re.sub(r"<(script|style|nav|footer)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
                text = re.sub(r"<[^>]+>", " ", raw)
                text = re.sub(r"\s+", " ", text).strip()
                chunks.append(f"SOURCE: {h['title']} ({url})\n{text[:2400]}")
            except Exception:
                continue
        return "\n\n---\n\n".join(chunks)

    def _synthesize_with_llm(
        self,
        query: str,
        search_hits: list[dict[str, str]],
        snippets: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """Try Gemini API -> OpenAI-compatible API -> local Ollama."""
        user_prompt = (
            f"Component requested: {query}\n\n"
            f"Trusted search hits:\n{json.dumps(search_hits, indent=2)}\n\n"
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

        # 3. Local Ollama (free, offline-friendly)
        ollama_model = self._detect_ollama_model()
        if ollama_model:
            spec = self._call_ollama(ollama_model, user_prompt)
            if spec:
                return spec, f"ollama:{ollama_model}"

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

    def _detect_ollama_model(self) -> str | None:
        explicit = os.environ.get("IO_DEV_OLLAMA_MODEL")
        if explicit:
            return explicit
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
            return models[0] if models else None
        except Exception:
            return None

    def _call_ollama(self, model: str, user_prompt: str) -> dict[str, Any] | None:
        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": SCOUT_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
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
