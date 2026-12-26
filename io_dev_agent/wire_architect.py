"""Wire Architect Subagent — Natural-language wire parser, smart Auto-Suggest Wiring
engine, and Electrical Rules Checker (ERC) built specifically for teaching students.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from .library import DevLibrary
from .models import auto_wire_color


def _wire_id() -> str:
    return f"w_{uuid.uuid4().hex[:8]}"


class WireArchitect:
    """Maps pins between project components, suggests safe wiring, and runs ERC."""

    def __init__(self, library: DevLibrary | None = None):
        self.library = library or DevLibrary()

    def _comp_map(self, project: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        """Return `{LABEL: (comp_entry, dev_spec)}` for every component in the project."""
        out: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for comp in project.get("components", []):
            spec = self.library.get(comp["dev_id"])
            if spec:
                out[comp["label"]] = (comp, spec)
        return out

    def parse_wiring_text(
        self,
        project: dict[str, Any],
        text: str,
        default_color: str = "#2563EB",
    ) -> dict[str, Any]:
        """Parse human-friendly lines like:
            C3 RX to TTL TX
            C3 TX -> TTL RX
            C3 GPIO4 to DHT22 DATA [10kΩ pull-up]
            connect C3 3V3 to OLED VCC
        Returns `{"added": [...], "errors": [...]}`.
        """
        cmap = self._comp_map(project)
        label_lookup = {lbl.lower(): lbl for lbl in cmap}
        added: list[dict[str, Any]] = []
        errors: list[str] = []

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            line = re.sub(r"^(?:connect|wire|map)\s+", "", line, flags=re.IGNORECASE)

            note = ""
            m_note = re.search(r"\[(.*?)\]", line)
            if m_note:
                note = m_note.group(1).strip()
                line = (line[:m_note.start()] + " " + line[m_note.end():]).strip()

            parts = re.split(r"\s*(?:<->|->|-->|=>|\bto\b)\s*", line, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) != 2:
                errors.append(f"Could not parse line (use '<Label> <Pin> to <Label> <Pin>'): {raw_line}")
                continue

            left = self._split_label_pin(parts[0], label_lookup)
            right = self._split_label_pin(parts[1], label_lookup)
            if not left:
                errors.append(f"Unknown source device/pin in: {parts[0]!r}")
                continue
            if not right:
                errors.append(f"Unknown destination device/pin in: {parts[1]!r}")
                continue

            fc, fp_raw = left
            tc, tp_raw = right
            _, fspec = cmap[fc]
            _, tspec = cmap[tc]

            fpin = self.library.resolve_pin(fspec, fp_raw)
            tpin = self.library.resolve_pin(tspec, tp_raw)
            if not fpin:
                errors.append(f"Pin '{fp_raw}' not found on {fc} ({fspec['name']})")
                continue
            if not tpin:
                errors.append(f"Pin '{tp_raw}' not found on {tc} ({tspec['name']})")
                continue

            wire = {
                "id": _wire_id(),
                "from_c": fc,
                "from_p": fpin["name"],
                "to_c": tc,
                "to_p": tpin["name"],
                "color": auto_wire_color(fpin["name"], tpin["name"], default_color),
                "note": note,
                "elbow_dx": 0,
                "elbow_dy": 0,
            }
            project.setdefault("wires", []).append(wire)
            added.append(wire)

        return {"added": added, "errors": errors}

    @staticmethod
    def _split_label_pin(chunk: str, label_lookup: dict[str, str]) -> tuple[str, str] | None:
        chunk = chunk.strip()
        # Support either "C3.RX" or "C3 RX"
        if "." in chunk and " " not in chunk:
            a, b = chunk.split(".", 1)
            if a.lower() in label_lookup:
                return label_lookup[a.lower()], b.strip()
        toks = chunk.split(None, 1)
        if len(toks) == 2 and toks[0].lower() in label_lookup:
            return label_lookup[toks[0].lower()], toks[1].strip()
        return None

    def auto_suggest_wiring(self, project: dict[str, Any], replace_existing: bool = False) -> dict[str, Any]:
        """Automatically propose safe, conflict-free wiring between the project's MCU and accessories,
        complete with student-friendly explanations for every pin choice.
        """
        cmap = self._comp_map(project)
        if len(cmap) < 2:
            return {"wires": [], "explanations": ["Add at least an MCU and one accessory to auto-suggest wiring."]}

        # Choose primary MCU (or first component if no MCU category)
        mcus = [(lbl, spec) for lbl, (_, spec) in cmap.items() if spec.get("category") == "mcu"]
        if not mcus:
            return {"wires": [], "explanations": ["No MCU found in project — add an ESP32 / Arduino / Raspberry Pi first."]}

        mcu_label, mcu_spec = mcus[0]
        if replace_existing:
            project["wires"] = []

        used_mcu_signals: set[str] = set()
        for w in project.get("wires", []):
            if w["from_c"] == mcu_label:
                used_mcu_signals.add(w["from_p"])
            if w["to_c"] == mcu_label:
                used_mcu_signals.add(w["to_p"])

        new_wires: list[dict[str, Any]] = []
        explanations: list[str] = []

        def add_wire(fc: str, fp: str, tc: str, tp: str, note: str = "", reason: str = "") -> None:
            # Skip exact duplicate
            for ex in project.get("wires", []) + new_wires:
                if (
                    (ex["from_c"] == fc and ex["from_p"] == fp and ex["to_c"] == tc and ex["to_p"] == tp)
                    or (ex["from_c"] == tc and ex["from_p"] == tp and ex["to_c"] == fc and ex["to_p"] == fp)
                ):
                    return
            w = {
                "id": _wire_id(),
                "from_c": fc,
                "from_p": fp,
                "to_c": tc,
                "to_p": tp,
                "color": auto_wire_color(fp, tp),
                "note": note,
                "elbow_dx": 0,
                "elbow_dy": 0,
            }
            new_wires.append(w)
            if reason:
                explanations.append(f"{fc}.{fp} -> {tc}.{tp}: {reason}")

        def find_mcu_pin(
            cap: str,
            *,
            allow_shared: bool = False,
            prefer_clean: bool = True,
            preferred_side: str | None = None,
        ) -> dict[str, Any] | None:
            candidates = [p for p in mcu_spec.get("pins", []) if cap in p.get("capabilities", [])]
            if not allow_shared:
                candidates = [p for p in candidates if p["name"] not in used_mcu_signals]
            if prefer_clean:
                # Prefer matching side (keeps multi-pin accessories on one clean side of the MCU!),
                # non-flash, non-strapping, non-input-only, and avoid grabbing UART0 TX/RX for generic GPIO
                is_generic_gpio = cap in ("GPIO", "PWM")
                candidates.sort(
                    key=lambda p: (
                        0 if (preferred_side and (p.get("side") or "").lower() == preferred_side) else (1 if preferred_side else 0),
                        1 if p.get("flash_pin") else 0,
                        1 if p.get("strapping") else 0,
                        1 if p.get("input_only") else 0,
                        1 if (is_generic_gpio and (p.get("type") or "").lower() in ("uart", "i2c", "spi")) else 0,
                        p.get("num", 99),
                    )
                )
            return candidates[0] if candidates else None

        def least_used_side(needed: int = 1) -> str:
            """Pick the MCU side with more free clean GPIOs to keep left & right balanced."""
            free = [
                p for p in mcu_spec.get("pins", [])
                if "GPIO" in p.get("capabilities", [])
                and p["name"] not in used_mcu_signals
                and not p.get("flash_pin")
                and not p.get("strapping")
            ]
            left_free = sum(1 for p in free if (p.get("side") or "").lower() == "left")
            right_free = sum(1 for p in free if (p.get("side") or "").lower() == "right")
            if right_free >= needed and right_free >= left_free:
                return "right"
            if left_free >= needed:
                return "left"
            return "right" if right_free >= left_free else "left"

        mcu_3v3 = find_mcu_pin("POWER_3V3", allow_shared=True)
        mcu_5v = find_mcu_pin("POWER_5V", allow_shared=True)
        mcu_gnd = find_mcu_pin("GND", allow_shared=True)

        for acc_label, (_, acc_spec) in cmap.items():
            if acc_label == mcu_label:
                continue

            acc_pins = acc_spec.get("pins", [])
            acc_caps = {c for p in acc_pins for c in p.get("capabilities", [])}

            # 1. Power & GND
            for ap in acc_pins:
                caps = ap.get("capabilities", [])
                if "GND" in caps and mcu_gnd:
                    add_wire(mcu_label, mcu_gnd["name"], acc_label, ap["name"], "", "Shared common ground (mandatory)")
                elif any(c in caps for c in ("POWER_3V3", "POWER_IN")):
                    pvolt = (ap.get("voltage") or "").upper()
                    if "3.3" in pvolt or "3V3" in pvolt or not mcu_5v:
                        if mcu_3v3:
                            add_wire(mcu_label, mcu_3v3["name"], acc_label, ap["name"], "", f"Safe 3.3V power for {acc_spec['short_name']}")
                    elif mcu_5v:
                        add_wire(mcu_label, mcu_5v["name"], acc_label, ap["name"], "", f"5V supply required by {acc_spec['short_name']}")
                elif "POWER_5V" in caps and mcu_5v:
                    add_wire(mcu_label, mcu_5v["name"], acc_label, ap["name"], "", f"5V supply for {acc_spec['short_name']}")

            # 2. I2C bus (shared SDA/SCL)
            if "I2C_SDA" in acc_caps or "I2C_SCL" in acc_caps:
                sda_mcu = find_mcu_pin("I2C_SDA", allow_shared=True, prefer_clean=False)
                scl_mcu = find_mcu_pin("I2C_SCL", allow_shared=True, prefer_clean=False)
                for ap in acc_pins:
                    if "I2C_SDA" in ap.get("capabilities", []) and sda_mcu:
                        add_wire(mcu_label, sda_mcu["name"], acc_label, ap["name"], "I2C SDA", "Hardware I2C data line (shared bus)")
                        used_mcu_signals.add(sda_mcu["name"])
                    elif "I2C_SCL" in ap.get("capabilities", []) and scl_mcu:
                        add_wire(mcu_label, scl_mcu["name"], acc_label, ap["name"], "I2C SCL", "Hardware I2C clock line (shared bus)")
                        used_mcu_signals.add(scl_mcu["name"])

            # 3. SPI bus (shared MOSI/MISO/SCK + unique CS)
            if any(c in acc_caps for c in ("SPI_MOSI", "SPI_MISO", "SPI_SCK")):
                for bus_cap, lbl_note in [("SPI_MOSI", "SPI MOSI"), ("SPI_MISO", "SPI MISO"), ("SPI_SCK", "SPI SCK")]:
                    mp = find_mcu_pin(bus_cap, allow_shared=True, prefer_clean=False)
                    for ap in acc_pins:
                        if bus_cap in ap.get("capabilities", []) and mp:
                            add_wire(mcu_label, mp["name"], acc_label, ap["name"], lbl_note, f"Hardware {lbl_note} bus")
                            used_mcu_signals.add(mp["name"])
                for ap in acc_pins:
                    if "SPI_CS" in ap.get("capabilities", []):
                        mp = find_mcu_pin("SPI_CS") or find_mcu_pin("GPIO")
                        if mp:
                            add_wire(mcu_label, mp["name"], acc_label, ap["name"], "SPI CS", "Dedicated SPI Chip Select pin")
                            used_mcu_signals.add(mp["name"])

            # 4. UART crossover (TX -> RX, RX -> TX)
            if "UART_TX" in acc_caps or "UART_RX" in acc_caps:
                mcu_tx = find_mcu_pin("UART_TX")
                mcu_rx = find_mcu_pin("UART_RX")
                for ap in acc_pins:
                    if "UART_RX" in ap.get("capabilities", []) and mcu_tx:
                        add_wire(mcu_label, mcu_tx["name"], acc_label, ap["name"], "TX->RX", "UART crossover: MCU TX to device RX")
                        used_mcu_signals.add(mcu_tx["name"])
                    elif "UART_TX" in ap.get("capabilities", []) and mcu_rx:
                        add_wire(mcu_label, mcu_rx["name"], acc_label, ap["name"], "RX<-TX", "UART crossover: device TX to MCU RX")
                        used_mcu_signals.add(mcu_rx["name"])

            # 5. Remaining signal pins (PWM, OneWire, Digital I/O, Reset, Interrupt)
            # If this accessory ALREADY has bus pins (SPI/I2C/UART) on one side of the MCU,
            # keep its remaining control pins (RST, DIO0, etc.) on that SAME side so zero wires wrap around!
            rem_pins = [
                ap for ap in acc_pins
                if not any(
                    c in ap.get("capabilities", [])
                    for c in ("GND", "POWER_3V3", "POWER_5V", "POWER_IN", "I2C_SDA", "I2C_SCL", "SPI_MOSI", "SPI_MISO", "SPI_SCK", "SPI_CS", "UART_TX", "UART_RX", "UART_DTR", "UART_CTS", "NC")
                )
            ]
            existing_acc_sides = []
            for exw in project.get("wires", []) + new_wires:
                if exw["from_c"] == mcu_label and exw["to_c"] == acc_label:
                    mp_ex = self.library.resolve_pin(mcu_spec, exw["from_p"])
                elif exw["to_c"] == mcu_label and exw["from_c"] == acc_label:
                    mp_ex = self.library.resolve_pin(mcu_spec, exw["to_p"])
                else:
                    continue
                if mp_ex and (mp_ex.get("type") or "").lower() not in ("power", "gnd"):
                    existing_acc_sides.append((mp_ex.get("side") or "").lower())

            if existing_acc_sides:
                left_c = existing_acc_sides.count("left")
                right_c = existing_acc_sides.count("right")
                pref_side = "left" if left_c >= right_c else "right"
            else:
                pref_side = least_used_side(needed=len(rem_pins)) if rem_pins else None

            for ap in rem_pins:
                caps = ap.get("capabilities", [])
                note = ""
                reason = ""
                if "PWM_IN" in caps:
                    mp = find_mcu_pin("PWM", preferred_side=pref_side) or find_mcu_pin("GPIO", preferred_side=pref_side)
                    if acc_spec["id"] == "rgb-led-smd" or "rgb" in acc_spec["id"] or "led" in acc_spec["id"]:
                        note = "220Ω"
                        reason = f"PWM-capable safe GPIO with 220Ω current-limiting resistor for {ap['name']}"
                    else:
                        note = "PWM"
                        reason = f"PWM-capable safe GPIO for {acc_spec['short_name']} {ap['name']}"
                elif "ONEWIRE_DATA" in caps:
                    mp = find_mcu_pin("GPIO", preferred_side=pref_side)
                    note = "10kΩ pull-up"
                    reason = "Clean non-strapping GPIO for single-wire data (add 4.7k–10kΩ pull-up to VCC)"
                else:
                    mp = find_mcu_pin("GPIO", preferred_side=pref_side)
                    reason = f"Clean general-purpose GPIO for {acc_spec['short_name']} {ap['name']}"

                if mp:
                    add_wire(mcu_label, mp["name"], acc_label, ap["name"], note, reason)
                    used_mcu_signals.add(mp["name"])

        project.setdefault("wires", []).extend(new_wires)
        return {"wires": new_wires, "explanations": explanations}

    def run_erc(self, project: dict[str, Any]) -> dict[str, Any]:
        """Run Electrical Rules Check (ERC) and return structured diagnostics for students."""
        cmap = self._comp_map(project)
        wires = project.get("wires", [])
        issues: list[dict[str, str]] = []

        def add_issue(severity: str, code: str, title: str, detail: str) -> None:
            issues.append({"severity": severity, "code": code, "title": title, "detail": detail})

        # Track pin occupancy and inter-device connectivity
        pin_usage: dict[tuple[str, str], list[dict[str, Any]]] = {}
        device_pairs_signal: set[tuple[str, str]] = set()
        device_pairs_gnd: set[tuple[str, str]] = set()
        gnd_connected_devices: set[str] = set()

        for w in wires:
            fc, fp, tc, tp = w["from_c"], w["from_p"], w["to_c"], w["to_p"]
            if fc not in cmap or tc not in cmap:
                add_issue("error", "MISSING_COMP", f"Broken wire {fc}.{fp} -> {tc}.{tp}", "One of the referenced components is no longer in the project.")
                continue

            _, fspec = cmap[fc]
            _, tspec = cmap[tc]
            fpin = self.library.resolve_pin(fspec, fp)
            tpin = self.library.resolve_pin(tspec, tp)
            if not fpin or not tpin:
                add_issue("error", "MISSING_PIN", f"Unknown pin on {fc}.{fp} -> {tc}.{tp}", "Verify pin names against the Dev library spec.")
                continue

            pin_usage.setdefault((fc, fpin["name"]), []).append(w)
            pin_usage.setdefault((tc, tpin["name"]), []).append(w)

            fcaps = set(fpin.get("capabilities", []))
            tcaps = set(tpin.get("capabilities", []))
            ftype = (fpin.get("type") or "").lower()
            ttype = (tpin.get("type") or "").lower()

            pair = tuple(sorted((fc, tc)))
            if ftype == "gnd" or ttype == "gnd" or "GND" in fcaps or "GND" in tcaps:
                device_pairs_gnd.add(pair)
                gnd_connected_devices.add(fc)
                gnd_connected_devices.add(tc)
            else:
                device_pairs_signal.add(pair)

            # 1. Power-to-GND short circuit check!
            f_is_pwr = ftype == "power" or any(c.startswith("POWER") for c in fcaps)
            t_is_pwr = ttype == "power" or any(c.startswith("POWER") for c in tcaps)
            f_is_gnd = ftype == "gnd" or "GND" in fcaps
            t_is_gnd = ttype == "gnd" or "GND" in tcaps
            if (f_is_pwr and t_is_gnd) or (t_is_pwr and f_is_gnd):
                add_issue(
                    "error",
                    "SHORT_CIRCUIT",
                    f"Short Circuit: {fc}.{fp} <-> {tc}.{tp}",
                    "A power rail is wired directly to GND! Disconnect immediately before powering on.",
                )

            # 2. Voltage mismatch (5V rail/logic into strict 3.3V pin)
            fv = (fpin.get("voltage") or "").upper()
            tv = (tpin.get("voltage") or "").upper()
            f_strict_5v = fv == "5V"
            t_strict_5v = tv == "5V"
            f_strict_3v3 = fv in ("3.3V", "3V3")
            t_strict_3v3 = tv in ("3.3V", "3V3")
            if (f_strict_5v and t_strict_3v3) or (t_strict_5v and f_strict_3v3):
                if f_is_pwr or t_is_pwr:
                    add_issue(
                        "error",
                        "OVER_VOLTAGE_POWER",
                        f"5V Power -> 3.3V Only: {fc}.{fp} -> {tc}.{tp}",
                        "Connecting 5V power directly to a 3.3V-only pin can permanently destroy the chip!",
                    )
                else:
                    add_issue(
                        "warning",
                        "LOGIC_LEVEL_MISMATCH",
                        f"5V <-> 3.3V Logic Mismatch: {fc}.{fp} -> {tc}.{tp}",
                        "Use a bidirectional logic level shifter or 1kΩ/2kΩ voltage divider to protect the 3.3V GPIO.",
                    )

            # 3. UART TX-to-TX or RX-to-RX check
            if ("UART_TX" in fcaps and "UART_TX" in tcaps) or ("UART_RX" in fcaps and "UART_RX" in tcaps):
                add_issue(
                    "error",
                    "UART_NO_CROSSOVER",
                    f"UART Not Crossed Over: {fc}.{fp} -> {tc}.{tp}",
                    "UART must cross over: connect TX to RX, and RX to TX.",
                )

            # 4. Strapping / Flash / Input-only pin warnings
            for lbl, pin_obj in [(fc, fpin), (tc, tpin)]:
                if pin_obj.get("flash_pin"):
                    add_issue(
                        "error",
                        "FLASH_PIN",
                        f"Internal Flash Pin Used: {lbl}.{pin_obj['name']}",
                        "This pin is wired to internal SPI flash memory — using it will crash or prevent booting!",
                    )
                elif pin_obj.get("strapping"):
                    add_issue(
                        "warning",
                        "STRAPPING_PIN",
                        f"Boot Strapping Pin: {lbl}.{pin_obj['name']}",
                        f"{pin_obj.get('notes') or 'Avoid pulling this pin to the wrong logic level during boot/reset.'}",
                    )

            # 5. Missing resistor / pull-up reminders
            note_low = (w.get("note") or "").lower()
            for lbl, spec_obj, pin_obj in [(fc, fspec, fpin), (tc, tspec, tpin)]:
                if ("rgb" in spec_obj["id"] or "led" in spec_obj["id"]) and pin_obj["name"] in ("R", "G", "B", "+"):
                    if not any(tok in note_low for tok in ("220", "330", "470", "ohm", "Ω", "resistor")):
                        add_issue(
                            "tip",
                            "MISSING_LED_RESISTOR",
                            f"Add Resistor on {lbl}.{pin_obj['name']}",
                            "Add a 220Ω–330Ω current-limiting resistor in series with LED pins to protect the LED and MCU.",
                        )
                if "dht22" in spec_obj["id"] and "ONEWIRE_DATA" in pin_obj.get("capabilities", []):
                    if not any(tok in note_low for tok in ("pull", "4.7k", "10k")):
                        add_issue(
                            "tip",
                            "DHT_PULLUP",
                            f"Pull-Up Resistor Reminder ({lbl}.DATA)",
                            "Bare 4-pin DHT22 sensors require a 4.7kΩ–10kΩ pull-up resistor between DATA and VCC.",
                        )

        # 6. Duplicate signal pin conflict check (shared I2C/SPI/Power/GND allowed)
        for (lbl, pname), wlist in pin_usage.items():
            if len(wlist) <= 1:
                continue
            _, spec = cmap[lbl]
            pobj = self.library.resolve_pin(spec, pname)
            if not pobj:
                continue
            caps = set(pobj.get("capabilities", []))
            shared_ok = bool(
                caps & {"GND", "POWER_3V3", "POWER_5V", "POWER_VIN", "POWER_IN", "I2C_SDA", "I2C_SCL", "SPI_MOSI", "SPI_MISO", "SPI_SCK"}
            )
            if not shared_ok:
                add_issue(
                    "error",
                    "PIN_CONFLICT",
                    f"Pin Conflict on {lbl}.{pname} ({len(wlist)} wires)",
                    f"Multiple non-bus wires are connected to {lbl}.{pname}. Assign each device its own dedicated GPIO.",
                )

        # 7. Missing Common GND check
        for a, b in sorted(device_pairs_signal):
            if (a, b) not in device_pairs_gnd and not (a in gnd_connected_devices and b in gnd_connected_devices):
                add_issue(
                    "warning",
                    "MISSING_COMMON_GND",
                    f"Missing Common GND: {a} <-> {b}",
                    f"{a} and {b} exchange signals/power but do not share a GND connection. Always connect GND together!",
                )

        # 8. Component-level safety reminders (e.g. LoRa antenna)
        for lbl, (_, spec) in cmap.items():
            if "lora" in spec["id"]:
                add_issue(
                    "tip",
                    "LORA_ANTENNA",
                    f"Attach Antenna Before Powering {lbl}",
                    "Never transmit with a LoRa module without its 433/915 MHz antenna attached.",
                )

        counts = {
            "errors": sum(1 for i in issues if i["severity"] == "error"),
            "warnings": sum(1 for i in issues if i["severity"] == "warning"),
            "tips": sum(1 for i in issues if i["severity"] == "tip"),
        }
        return {"ok": counts["errors"] == 0, "counts": counts, "issues": issues}
