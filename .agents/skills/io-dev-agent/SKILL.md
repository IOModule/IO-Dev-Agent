---
name: io-dev-agent
description: Multi-agent electronics Dev library builder, pin-to-pin wiring mapper, electrical safety checker (ERC), starter pin-code generator, and A4 Landscape PDF studio in /Users/nasserhorr/IO-Dev-Agent.
---

# IO Dev Agent — Antigravity Multi-Subagent Workflow

Use this skill whenever the user wants to:
- Research a new MCU, sensor, display, RF/LoRa module, or electronic accessory and permanently save its verified pinout + lightweight custom drawing into `/Users/nasserhorr/IO-Dev-Agent/Dev/`.
- Design a new electronics wiring project for students or personal builds, run Electrical Rules Checks (ERC), generate Arduino/MicroPython pin headers, open the interactive GUI map, or export an A4 Landscape PDF.

## Core Rules
1. **Always start with the Project Name** (ask if the user didn't provide one).
2. **Cache-First `Dev/` Rule**: ALWAYS check `/Users/nasserhorr/IO-Dev-Agent/Dev/` first (`python3 -m io_dev_agent.cli list-dev`). **NEVER** re-search a component that is already verified in `Dev/` unless the user explicitly asks to refresh it.
3. **Variant Disambiguation**: When an MCU/module has multiple physical board layouts (e.g., `ESP32-S3 DevKitC-1` vs `ESP32-S3 SuperMini` vs `XIAO ESP32S3`), confirm which variant is being used before saving or wiring.
4. **Parallel Subagents for Missing Components**:
   For each component NOT yet in `Dev/`, spawn a `research` subagent (`Pinout Scout`) in parallel to:
   - Search trusted electronics sources (`espressif.com`, `docs.arduino.cc`, `raspberrypi.com`, `randomnerdtutorials.com`, `lastminuteengineers.com`, `learn.adafruit.com`, `waveshare.com`, `components101.com`, `pinout.xyz`, official datasheets).
   - Return a complete JSON object matching `io_dev_agent/pinout_scout.py`'s `SCOUT_SYSTEM_PROMPT` schema (exact physical pin numbers, names, aliases, sides, voltages, capabilities, strapping/flash/input-only flags, notes, recommended passives, trusted source URLs, and `visual` styling).
5. **Ingest & Draw via Board Artist**:
   Pipe each verified JSON spec into:
   ```bash
   cd /Users/nasserhorr/IO-Dev-Agent && python3 -m io_dev_agent.cli add-spec <spec.json>
   ```
   This runs **Board Artist** automatically to generate the lightweight custom `drawing.svg`, computes exact normalized pin coordinates `[nx, ny]`, and saves it permanently to `Dev/<id>/`.
6. **Map Wiring & Check Safety (ERC)**:
   Create/update the project with short labels (`C3`, `S3`, `Bzr`, etc.) and wiring instructions (or `--auto-wire`):
   ```bash
   cd /Users/nasserhorr/IO-Dev-Agent && python3 -m io_dev_agent.cli new-project \
     --name "<Project Name>" \
     --components "esp32 c3 as C3, dht22 as TEMP, buzzer as Bzr" \
     --wires "C3 RX to TTL TX; C3 TX to TTL RX" \
     --auto-wire --pdf
   ```
7. **Interactive GUI & Landscape PDF**:
   Launch the local Web GUI so the user can drag boards, rotate, adjust wire routes, toggle ERC/Worksheet/Code options, and export A4 Landscape PDF:
   ```bash
   /Users/nasserhorr/IO-Dev-Agent/run_gui.sh --project <slug>
   ```
