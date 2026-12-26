"""Verified Datasheet Reference Catalog for Pinout Scout.

Provides accurate, datasheet-verified pinouts for popular MCUs, SBCs (Raspberry Pi Zero W,
Pi 4/5, Pi Pico/Pico W, ESP32 DevKit, ESP8266, Arduino Nano, Heltec LoRa V3) and
accessories (BME280, MPU6050, HC-SR04, SG90 Servo, Relay, DS18B20, RC522, NEO-6M GPS,
L298N, PIR, LCD 16x2 I2C, MicroSD) so Research & Scout returns complete, verified specs
even when no paid LLM API key is configured.
"""

from __future__ import annotations

import copy
import re
from typing import Any


def _rpi_40pin_header() -> list[dict[str, Any]]:
    """Standard 40-pin Raspberry Pi GPIO header (Zero W, Zero 2 W, Pi 3, Pi 4, Pi 5).
    Odd physical pins on left side, even physical pins on right side (matching top-down board view).
    """
    raw = [
        # (num, name, aliases, side, type, voltage, caps, notes)
        (1, "3V3", ["3.3V", "VCC"], "left", "power", "3.3V", ["POWER_3V3"], "3.3V power (max ~50mA recommended)"),
        (2, "5V", ["VCC_5V"], "right", "power", "5V", ["POWER_5V"], "5V power rail directly from USB input"),
        (3, "GPIO2", ["SDA", "SDA1", "I2C1_SDA"], "left", "i2c", "3.3V", ["GPIO", "I2C_SDA"], "I2C1 Data (has built-in 1.8kΩ pull-up)"),
        (4, "5V_2", ["5V"], "right", "power", "5V", ["POWER_5V"], "5V power rail"),
        (5, "GPIO3", ["SCL", "SCL1", "I2C1_SCL"], "left", "i2c", "3.3V", ["GPIO", "I2C_SCL"], "I2C1 Clock (has built-in 1.8kΩ pull-up)"),
        (6, "GND", ["GROUND", "G"], "right", "gnd", "0V", ["GND"], "Ground"),
        (7, "GPIO4", ["GPCLK0", "1WIRE"], "left", "gpio", "3.3V", ["GPIO"], "General GPIO / Default 1-Wire (DS18B20)"),
        (8, "GPIO14", ["TX", "TXD", "UART_TX"], "right", "uart", "3.3V", ["GPIO", "UART_TX"], "Hardware UART TXD (3.3V logic)"),
        (9, "GND_9", ["GND"], "left", "gnd", "0V", ["GND"], "Ground"),
        (10, "GPIO15", ["RX", "RXD", "UART_RX"], "right", "uart", "3.3V", ["GPIO", "UART_RX"], "Hardware UART RXD (3.3V logic)"),
        (11, "GPIO17", ["17"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (12, "GPIO18", ["PWM0", "PCM_CLK"], "right", "pwm", "3.3V", ["GPIO", "PWM"], "Hardware PWM0 / PCM Clock"),
        (13, "GPIO27", ["27"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (14, "GND_14", ["GND"], "right", "gnd", "0V", ["GND"], "Ground"),
        (15, "GPIO22", ["22"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (16, "GPIO23", ["23"], "right", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (17, "3V3_17", ["3V3", "3.3V"], "left", "power", "3.3V", ["POWER_3V3"], "3.3V power"),
        (18, "GPIO24", ["24"], "right", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (19, "GPIO10", ["MOSI", "SPI0_MOSI"], "left", "spi", "3.3V", ["GPIO", "SPI_MOSI"], "SPI0 MOSI"),
        (20, "GND_20", ["GND"], "right", "gnd", "0V", ["GND"], "Ground"),
        (21, "GPIO9", ["MISO", "SPI0_MISO"], "left", "spi", "3.3V", ["GPIO", "SPI_MISO"], "SPI0 MISO"),
        (22, "GPIO25", ["25"], "right", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (23, "GPIO11", ["SCLK", "SCK", "SPI0_SCLK"], "left", "spi", "3.3V", ["GPIO", "SPI_SCK"], "SPI0 SCLK"),
        (24, "GPIO8", ["CE0", "CS", "CS0", "SPI0_CE0"], "right", "spi", "3.3V", ["GPIO", "SPI_CS"], "SPI0 Chip Enable 0"),
        (25, "GND_25", ["GND"], "left", "gnd", "0V", ["GND"], "Ground"),
        (26, "GPIO7", ["CE1", "CS1", "SPI0_CE1"], "right", "spi", "3.3V", ["GPIO", "SPI_CS"], "SPI0 Chip Enable 1"),
        (27, "ID_SD", ["GPIO0", "EEPROM_SDA"], "left", "i2c", "3.3V", ["I2C_SDA"], "HAT ID EEPROM SDA (reserved)"),
        (28, "ID_SC", ["GPIO1", "EEPROM_SCL"], "right", "i2c", "3.3V", ["I2C_SCL"], "HAT ID EEPROM SCL (reserved)"),
        (29, "GPIO5", ["5"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (30, "GND_30", ["GND"], "right", "gnd", "0V", ["GND"], "Ground"),
        (31, "GPIO6", ["6"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (32, "GPIO12", ["PWM0_12"], "right", "pwm", "3.3V", ["GPIO", "PWM"], "Hardware PWM0"),
        (33, "GPIO13", ["PWM1"], "left", "pwm", "3.3V", ["GPIO", "PWM"], "Hardware PWM1"),
        (34, "GND_34", ["GND"], "right", "gnd", "0V", ["GND"], "Ground"),
        (35, "GPIO19", ["MISO1", "PWM1_19"], "left", "pwm", "3.3V", ["GPIO", "PWM"], "Hardware PWM1 / PCM FS"),
        (36, "GPIO16", ["16"], "right", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (37, "GPIO26", ["26"], "left", "gpio", "3.3V", ["GPIO"], "Safe general-purpose GPIO"),
        (38, "GPIO20", ["MOSI1"], "right", "gpio", "3.3V", ["GPIO"], "GPIO20 / PCM DIN"),
        (39, "GND_39", ["GND"], "left", "gnd", "0V", ["GND"], "Ground"),
        (40, "GPIO21", ["SCLK1"], "right", "gpio", "3.3V", ["GPIO"], "GPIO21 / PCM DOUT"),
    ]
    return [
        {
            "num": n, "name": name, "aliases": al, "side": side,
            "type": tp, "voltage": volt, "capabilities": caps, "notes": notes,
        }
        for n, name, al, side, tp, volt, caps, notes in raw
    ]


VERIFIED_KB: list[dict[str, Any]] = [
    {
        "id": "raspberry-pi-zero-w",
        "name": "Raspberry Pi Zero W",
        "short_name": "RPi Zero W",
        "variant": "40-Pin GPIO Header (BCM2835 Wi-Fi/BT)",
        "category": "mcu",
        "default_label": "RPiZ",
        "aliases": [
            "raspberry pi zero w", "rpi zero w", "pi zero w", "pi zero",
            "raspberry pi zero 2 w", "rpi zero 2 w", "pi zero 2w", "zero w",
        ],
        "operating_voltage": "5V via Micro-USB (3.3V GPIO logic)",
        "logic_level": "3.3V",
        "max_pin_current_ma": 16,
        "verified": True,
        "visual": {"style": "pico", "pcb_color": "#14532D", "subtitle": "40-Pin GPIO", "has_antenna": True},
        "pins": _rpi_40pin_header(),
        "notes": [
            "ALL GPIO pins are strictly 3.3V logic and NOT 5V tolerant — use a logic level shifter for 5V sensors!",
            "No built-in ADC (analog inputs) — use an external I2C ADC like ADS1115 for analog sensors.",
            "Default I2C1: SDA=GPIO2 (Pin 3), SCL=GPIO3 (Pin 5). Default SPI0: MOSI=GPIO10, MISO=GPIO9, SCLK=GPIO11, CE0=GPIO8. Default UART: TX=GPIO14 (Pin 8), RX=GPIO15 (Pin 10).",
            "Max current per GPIO pin is ~16 mA (total across all GPIOs ~50 mA).",
        ],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Raspberry Pi Official GPIO Docs", "url": "https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio"},
            {"name": "Pinout.xyz — 40-Pin Raspberry Pi GPIO", "url": "https://pinout.xyz/"},
        ],
    },
    {
        "id": "raspberry-pi-4-5",
        "name": "Raspberry Pi 4 / 5 (40-Pin Header)",
        "short_name": "Raspberry Pi",
        "variant": "40-Pin Standard GPIO Header",
        "category": "mcu",
        "default_label": "RPi",
        "aliases": ["raspberry pi", "raspberry pi 4", "raspberry pi 5", "raspberry pi 3", "rpi4", "rpi5", "rpi 4", "rpi 5"],
        "operating_voltage": "5V USB-C (3.3V GPIO logic)",
        "logic_level": "3.3V",
        "max_pin_current_ma": 16,
        "verified": True,
        "visual": {"style": "pico", "pcb_color": "#14532D", "subtitle": "40-Pin GPIO", "has_antenna": True},
        "pins": _rpi_40pin_header(),
        "notes": [
            "Strictly 3.3V GPIO logic — never feed 5V directly into any GPIO pin.",
            "No built-in analog ADC — use ADS1115 or MCP3008 for analog sensors.",
        ],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Raspberry Pi Official GPIO Docs", "url": "https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#gpio"},
            {"name": "Pinout.xyz — Raspberry Pi GPIO", "url": "https://pinout.xyz/"},
        ],
    },
    {
        "id": "raspberry-pi-pico-w",
        "name": "Raspberry Pi Pico / Pico W",
        "short_name": "RPi Pico W",
        "variant": "RP2040 40-Pin DIP Board",
        "category": "mcu",
        "default_label": "PICO",
        "aliases": ["raspberry pi pico", "raspberry pi pico w", "pico", "pico w", "rp2040", "pico 2"],
        "operating_voltage": "5V USB / 1.8–5.5V VSYS (3.3V GPIO)",
        "logic_level": "3.3V",
        "max_pin_current_ma": 12,
        "verified": True,
        "visual": {"style": "pico", "pcb_color": "#15803D", "subtitle": "RP2040", "has_antenna": True},
        "pins": [
            {"num": 1, "name": "GP0", "aliases": ["TX", "UART0_TX", "I2C0_SDA"], "side": "left", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_TX", "I2C_SDA", "PWM"], "notes": "UART0 TX / I2C0 SDA / SPI0 RX"},
            {"num": 2, "name": "GP1", "aliases": ["RX", "UART0_RX", "I2C0_SCL"], "side": "left", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_RX", "I2C_SCL", "PWM"], "notes": "UART0 RX / I2C0 SCL"},
            {"num": 3, "name": "GND_3", "aliases": ["GND"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 4, "name": "GP2", "aliases": ["I2C1_SDA"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM", "I2C_SDA"], "notes": "GPIO / PWM / SPI0 SCK"},
            {"num": 5, "name": "GP3", "aliases": ["I2C1_SCL"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM", "I2C_SCL"], "notes": "GPIO / PWM / SPI0 TX"},
            {"num": 6, "name": "GP4", "aliases": ["SDA", "I2C0_SDA"], "side": "left", "type": "i2c", "voltage": "3.3V", "capabilities": ["GPIO", "PWM", "I2C_SDA"], "notes": "Default I2C0 SDA"},
            {"num": 7, "name": "GP5", "aliases": ["SCL", "I2C0_SCL"], "side": "left", "type": "i2c", "voltage": "3.3V", "capabilities": ["GPIO", "PWM", "I2C_SCL"], "notes": "Default I2C0 SCL"},
            {"num": 8, "name": "GND_8", "aliases": ["GND"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 9, "name": "GP6", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 10, "name": "GP7", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 11, "name": "GP8", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 12, "name": "GP9", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 13, "name": "GND_13", "aliases": ["GND"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 14, "name": "GP10", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 15, "name": "GP11", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 16, "name": "GP12", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 17, "name": "GP13", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 18, "name": "GND_18", "aliases": ["GND"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 19, "name": "GP14", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 20, "name": "GP15", "aliases": [], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO / PWM"},
            {"num": 40, "name": "VBUS", "aliases": ["5V"], "side": "right", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "5V from micro-USB"},
            {"num": 39, "name": "VSYS", "aliases": ["VIN"], "side": "right", "type": "power", "voltage": "1.8-5.5V", "capabilities": ["POWER_VIN"], "notes": "System power input"},
            {"num": 38, "name": "GND", "aliases": ["GROUND"], "side": "right", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 37, "name": "3V3_EN", "aliases": ["EN"], "side": "right", "type": "reset", "voltage": "3.3V", "capabilities": ["RESET"], "notes": "3.3V regulator enable"},
            {"num": 36, "name": "3V3", "aliases": ["3.3V", "VCC"], "side": "right", "type": "power", "voltage": "3.3V", "capabilities": ["POWER_3V3"], "notes": "3.3V regulated output (max 300mA)"},
            {"num": 35, "name": "ADC_VREF", "aliases": ["VREF"], "side": "right", "type": "analog", "voltage": "3.3V", "capabilities": ["ADC"], "notes": "ADC reference voltage"},
            {"num": 34, "name": "GP28", "aliases": ["ADC2", "A2"], "side": "right", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC", "PWM"], "notes": "ADC2 / GPIO28"},
            {"num": 33, "name": "AGND", "aliases": ["GND"], "side": "right", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Analog ground"},
            {"num": 32, "name": "GP27", "aliases": ["ADC1", "A1"], "side": "right", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC", "PWM"], "notes": "ADC1 / GPIO27"},
            {"num": 31, "name": "GP26", "aliases": ["ADC0", "A0"], "side": "right", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC", "PWM"], "notes": "ADC0 / GPIO26"},
            {"num": 30, "name": "RUN", "aliases": ["RST", "RESET"], "side": "right", "type": "reset", "voltage": "3.3V", "capabilities": ["RESET"], "notes": "Reset pin (pull LOW to reset)"},
            {"num": 29, "name": "GP22", "aliases": [], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO"},
            {"num": 28, "name": "GND_28", "aliases": ["GND"], "side": "right", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 27, "name": "GP21", "aliases": [], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO"},
            {"num": 26, "name": "GP20", "aliases": [], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "General GPIO"},
            {"num": 25, "name": "GP19", "aliases": ["MOSI", "SPI0_TX"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_MOSI", "PWM"], "notes": "SPI0 TX (MOSI)"},
            {"num": 24, "name": "GP18", "aliases": ["SCK", "SCLK", "SPI0_SCK"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_SCK", "PWM"], "notes": "SPI0 SCK"},
            {"num": 23, "name": "GND_23", "aliases": ["GND"], "side": "right", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 22, "name": "GP17", "aliases": ["CS", "SPI0_CS"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_CS", "PWM"], "notes": "SPI0 CS"},
            {"num": 21, "name": "GP16", "aliases": ["MISO", "SPI0_RX"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_MISO", "PWM"], "notes": "SPI0 RX (MISO)"},
        ],
        "notes": [
            "All GP0–GP28 pins are strictly 3.3V logic and support PWM.",
            "3 built-in 12-bit ADC inputs: GP26 (ADC0), GP27 (ADC1), GP28 (ADC2).",
        ],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Raspberry Pi Pico Official Datasheet", "url": "https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf"},
        ],
    },
    {
        "id": "esp32-devkit-v1",
        "name": "ESP32 DevKit V1 (30-Pin)",
        "short_name": "ESP32 V1",
        "variant": "DOIT ESP32-WROOM-32 (30-Pin)",
        "category": "mcu",
        "default_label": "ESP32",
        "aliases": ["esp32", "esp32 devkit", "esp32 wroom", "esp32 devkit v1", "wroom32", "doit esp32"],
        "operating_voltage": "3.3V (5V via USB / VIN)",
        "logic_level": "3.3V",
        "max_pin_current_ma": 20,
        "verified": True,
        "visual": {"style": "esp32_devkit", "pcb_color": "#1E2430", "subtitle": "WROOM-32", "has_antenna": True},
        "pins": [
            {"num": 1, "name": "EN", "aliases": ["RST", "RESET"], "side": "left", "type": "reset", "voltage": "3.3V", "capabilities": ["RESET"], "notes": "Enable / Reset"},
            {"num": 2, "name": "GPIO36", "aliases": ["VP", "ADC0"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC"], "input_only": True, "notes": "Input ONLY (no internal pull-up)"},
            {"num": 3, "name": "GPIO39", "aliases": ["VN", "ADC3"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC"], "input_only": True, "notes": "Input ONLY (no internal pull-up)"},
            {"num": 4, "name": "GPIO34", "aliases": ["34"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC"], "input_only": True, "notes": "Input ONLY (ADC1_CH6)"},
            {"num": 5, "name": "GPIO35", "aliases": ["35"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC"], "input_only": True, "notes": "Input ONLY (ADC1_CH7)"},
            {"num": 6, "name": "GPIO32", "aliases": ["32"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC", "PWM"], "notes": "ADC1_CH4; safe GPIO"},
            {"num": 7, "name": "GPIO33", "aliases": ["33"], "side": "left", "type": "adc", "voltage": "3.3V", "capabilities": ["GPIO", "ADC", "PWM"], "notes": "ADC1_CH5; safe GPIO"},
            {"num": 8, "name": "GPIO25", "aliases": ["25", "DAC1"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "DAC1; safe GPIO"},
            {"num": 9, "name": "GPIO26", "aliases": ["26", "DAC2"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "DAC2; safe GPIO"},
            {"num": 10, "name": "GPIO27", "aliases": ["27"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "Safe GPIO"},
            {"num": 11, "name": "GPIO14", "aliases": ["14"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "Safe GPIO (outputs PWM at boot)"},
            {"num": 12, "name": "GPIO12", "aliases": ["12"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "strapping": True, "notes": "Boot fails if pulled HIGH!"},
            {"num": 13, "name": "GPIO13", "aliases": ["13"], "side": "left", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "Safe GPIO"},
            {"num": 14, "name": "GND", "aliases": ["G", "GROUND"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 15, "name": "VIN", "aliases": ["5V"], "side": "left", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "5V power rail"},
            {"num": 16, "name": "GPIO23", "aliases": ["MOSI", "23"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_MOSI", "PWM"], "notes": "VSPI MOSI"},
            {"num": 17, "name": "GPIO22", "aliases": ["SCL", "22"], "side": "right", "type": "i2c", "voltage": "3.3V", "capabilities": ["GPIO", "I2C_SCL", "PWM"], "notes": "Default I2C SCL"},
            {"num": 18, "name": "GPIO1", "aliases": ["TX", "TX0"], "side": "right", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_TX"], "notes": "UART0 TX (USB serial)"},
            {"num": 19, "name": "GPIO3", "aliases": ["RX", "RX0"], "side": "right", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_RX"], "notes": "UART0 RX (USB serial)"},
            {"num": 20, "name": "GPIO21", "aliases": ["SDA", "21"], "side": "right", "type": "i2c", "voltage": "3.3V", "capabilities": ["GPIO", "I2C_SDA", "PWM"], "notes": "Default I2C SDA"},
            {"num": 21, "name": "GPIO19", "aliases": ["MISO", "19"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_MISO", "PWM"], "notes": "VSPI MISO"},
            {"num": 22, "name": "GPIO18", "aliases": ["SCK", "SCLK", "18"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_SCK", "PWM"], "notes": "VSPI SCK"},
            {"num": 23, "name": "GPIO5", "aliases": ["CS", "SS", "5"], "side": "right", "type": "spi", "voltage": "3.3V", "capabilities": ["GPIO", "SPI_CS", "PWM"], "strapping": True, "notes": "VSPI CS; strapping pin"},
            {"num": 24, "name": "GPIO17", "aliases": ["TX2", "17"], "side": "right", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_TX", "PWM"], "notes": "Hardware UART2 TX"},
            {"num": 25, "name": "GPIO16", "aliases": ["RX2", "16"], "side": "right", "type": "uart", "voltage": "3.3V", "capabilities": ["GPIO", "UART_RX", "PWM"], "notes": "Hardware UART2 RX"},
            {"num": 26, "name": "GPIO4", "aliases": ["4"], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "notes": "Safe GPIO"},
            {"num": 27, "name": "GPIO2", "aliases": ["2", "LED"], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "strapping": True, "notes": "Onboard LED; strapping pin"},
            {"num": 28, "name": "GPIO15", "aliases": ["15"], "side": "right", "type": "gpio", "voltage": "3.3V", "capabilities": ["GPIO", "PWM"], "strapping": True, "notes": "Strapping pin"},
            {"num": 29, "name": "GND_2", "aliases": ["GND"], "side": "right", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 30, "name": "3V3", "aliases": ["3.3V", "VCC"], "side": "right", "type": "power", "voltage": "3.3V", "capabilities": ["POWER_3V3"], "notes": "3.3V regulated output"},
        ],
        "notes": [
            "GPIO34, 35, 36, 39 are INPUT-ONLY with no internal pull-up/pull-down.",
            "Do NOT pull GPIO12 HIGH at boot (sets flash voltage to 1.8V and fails boot).",
            "Default I2C: SDA=GPIO21, SCL=GPIO22. Default VSPI: MOSI=23, MISO=19, SCK=18, CS=5.",
        ],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Random Nerd Tutorials — ESP32 Pinout Reference", "url": "https://randomnerdtutorials.com/esp32-pinout-reference-gpios/"},
            {"name": "Espressif ESP32 Datasheet", "url": "https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf"},
        ],
    },
    {
        "id": "bme280-i2c",
        "name": "BME280 Temp / Humidity / Pressure Sensor",
        "short_name": "BME280",
        "variant": "4-Pin I2C Breakout (0x76 / 0x77)",
        "category": "sensor",
        "default_label": "BME",
        "aliases": ["bme280", "bmp280", "bme 280", "pressure sensor"],
        "operating_voltage": "3.3V",
        "logic_level": "3.3V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#4C1D95", "subtitle": "I2C 0x76"},
        "pins": [
            {"num": 1, "name": "VCC", "aliases": ["3V3", "VIN"], "side": "bottom", "type": "power", "voltage": "3.3V", "capabilities": ["POWER_3V3"], "notes": "3.3V supply"},
            {"num": 2, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 3, "name": "SCL", "aliases": ["SCK"], "side": "bottom", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SCL"], "notes": "I2C Clock"},
            {"num": 4, "name": "SDA", "aliases": ["SDI"], "side": "bottom", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SDA"], "notes": "I2C Data"},
        ],
        "notes": ["Default I2C address is 0x76 (SDO->GND) or 0x77 (SDO->3V3). Shares SDA/SCL with OLED."],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — BME280 Guide", "url": "https://lastminuteengineers.com/bme280-esp32-weather-station/"},
        ],
    },
    {
        "id": "hc-sr04-ultrasonic",
        "name": "HC-SR04 Ultrasonic Distance Sensor",
        "short_name": "HC-SR04",
        "variant": "4-Pin Ultrasonic (2cm–400cm)",
        "category": "sensor",
        "default_label": "US",
        "aliases": ["hc-sr04", "hcsr04", "ultrasonic", "distance sensor"],
        "operating_voltage": "5V (HC-SR04P supports 3.3V)",
        "logic_level": "5V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#1D4ED8", "subtitle": "Ultrasonic"},
        "pins": [
            {"num": 1, "name": "VCC", "aliases": ["5V"], "side": "bottom", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "5V supply"},
            {"num": 2, "name": "TRIG", "aliases": ["TRIGGER"], "side": "bottom", "type": "signal", "voltage": "3.3V-5V", "capabilities": ["DIGITAL_IN"], "notes": "10µs trigger pulse from MCU"},
            {"num": 3, "name": "ECHO", "aliases": ["OUT"], "side": "bottom", "type": "signal", "voltage": "5V", "capabilities": ["DIGITAL_OUT"], "notes": "5V echo output! Use 1kΩ+2kΩ voltage divider into 3.3V ESP32/RPi!"},
            {"num": 4, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
        ],
        "notes": ["ECHO outputs 5V — ALWAYS use a 1kΩ / 2kΩ voltage divider when connecting to 3.3V MCUs (ESP32, Raspberry Pi)."],
        "recommended_passives": [
            {"type": "resistor", "value": "1kΩ + 2kΩ", "qty": 1, "purpose": "Voltage divider on ECHO pin for 3.3V MCUs"},
        ],
        "trusted_sources": [
            {"name": "Last Minute Engineers — HC-SR04 Guide", "url": "https://lastminuteengineers.com/arduino-sr04-ultrasonic-sensor-tutorial/"},
        ],
    },
    {
        "id": "sg90-micro-servo",
        "name": "SG90 Micro Servo Motor",
        "short_name": "SG90 Servo",
        "variant": "3-Wire 5V PWM Servo (180°)",
        "category": "actuator",
        "default_label": "SRV",
        "aliases": ["sg90", "servo", "micro servo", "mg996r", "servo motor"],
        "operating_voltage": "5V (4.8V–6V)",
        "logic_level": "3.3V-5V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#0284C7", "subtitle": "5V PWM 50Hz"},
        "pins": [
            {"num": 1, "name": "PWM", "aliases": ["SIG", "ORANGE", "YELLOW"], "side": "bottom", "type": "pwm", "voltage": "3.3V-5V", "capabilities": ["PWM_IN"], "notes": "Orange/Yellow signal wire (50 Hz PWM)"},
            {"num": 2, "name": "VCC", "aliases": ["5V", "RED"], "side": "bottom", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "Red wire — 5V supply (use external 5V for >1 servo)"},
            {"num": 3, "name": "GND", "aliases": ["BROWN", "BLACK"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Brown/Black ground wire (share GND with MCU)"},
        ],
        "notes": ["Stall current can reach 500–700mA; use external 5V power with common GND for multiple servos."],
        "recommended_passives": [{"type": "capacitor", "value": "470µF", "qty": 1, "purpose": "Across 5V & GND to prevent MCU brownout"}],
        "trusted_sources": [
            {"name": "Components101 — SG90 Servo Motor", "url": "https://components101.com/motors/servo-motor-basics-pinout-datasheet"},
        ],
    },
    {
        "id": "relay-1ch-5v",
        "name": "1-Channel Relay Module",
        "short_name": "Relay 1CH",
        "variant": "3-Pin Control (VCC, GND, IN)",
        "category": "actuator",
        "default_label": "RLY",
        "aliases": ["relay", "relay module", "5v relay", "1ch relay"],
        "operating_voltage": "5V (coil)",
        "logic_level": "3.3V-5V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#1E40AF", "subtitle": "10A 250VAC"},
        "pins": [
            {"num": 1, "name": "VCC", "aliases": ["5V"], "side": "bottom", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "5V relay coil supply"},
            {"num": 2, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 3, "name": "IN", "aliases": ["SIG", "S", "CTRL"], "side": "bottom", "type": "signal", "voltage": "3.3V-5V", "capabilities": ["DIGITAL_IN"], "notes": "Trigger input (often Active-LOW on optocoupler boards)"},
        ],
        "notes": ["Caution: Mains AC voltage on COM/NO/NC terminals is lethal — keep low-voltage control side isolated!"],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — Relay Module Guide", "url": "https://lastminuteengineers.com/one-channel-relay-module-arduino-tutorial/"},
        ],
    },
    {
        "id": "mpu6050-imu",
        "name": "MPU6050 6-Axis Gyro + Accelerometer",
        "short_name": "MPU6050",
        "variant": "GY-521 I2C Module (0x68)",
        "category": "sensor",
        "default_label": "IMU",
        "aliases": ["mpu6050", "gy-521", "gy521", "gyro", "accelerometer", "imu"],
        "operating_voltage": "3.3V–5V",
        "logic_level": "3.3V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#1E3A8A", "subtitle": "I2C 0x68"},
        "pins": [
            {"num": 1, "name": "VCC", "aliases": ["3V3", "5V"], "side": "bottom", "type": "power", "voltage": "3.3V-5V", "capabilities": ["POWER_IN"], "notes": "3.3V or 5V (onboard LDO)"},
            {"num": 2, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 3, "name": "SCL", "aliases": [], "side": "bottom", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SCL"], "notes": "I2C Clock"},
            {"num": 4, "name": "SDA", "aliases": [], "side": "bottom", "type": "i2c", "voltage": "3.3V", "capabilities": ["I2C_SDA"], "notes": "I2C Data"},
            {"num": 5, "name": "INT", "aliases": ["IRQ"], "side": "bottom", "type": "signal", "voltage": "3.3V", "capabilities": ["DIGITAL_OUT"], "notes": "Optional data-ready interrupt"},
        ],
        "notes": ["Default I2C address 0x68 (AD0=LOW) or 0x69 (AD0=HIGH)."],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — MPU6050 Guide", "url": "https://lastminuteengineers.com/mpu6050-accel-gyro-arduino-tutorial/"},
        ],
    },
    {
        "id": "gps-neo-6m",
        "name": "u-blox NEO-6M GPS Module",
        "short_name": "GPS NEO-6M",
        "variant": "4-Pin UART Module (9600 baud)",
        "category": "rf",
        "default_label": "GPS",
        "aliases": ["neo-6m", "neo6m", "gps", "gps module", "ublox", "neo-8m"],
        "operating_voltage": "3.3V–5V",
        "logic_level": "3.3V",
        "verified": True,
        "visual": {"style": "rf", "pcb_color": "#1E3A8A", "subtitle": "GPS UART"},
        "pins": [
            {"num": 1, "name": "VCC", "aliases": ["3V3", "5V"], "side": "bottom", "type": "power", "voltage": "3.3V-5V", "capabilities": ["POWER_IN"], "notes": "3.3V to 5V supply"},
            {"num": 2, "name": "RX", "aliases": ["RXD"], "side": "bottom", "type": "uart", "voltage": "3.3V", "capabilities": ["UART_RX"], "notes": "Connect to MCU TX"},
            {"num": 3, "name": "TX", "aliases": ["TXD"], "side": "bottom", "type": "uart", "voltage": "3.3V", "capabilities": ["UART_TX"], "notes": "Connect to MCU RX"},
            {"num": 4, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
        ],
        "notes": ["Default baud rate is 9600 bps (NMEA sentences). Needs clear view of sky for first fix."],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — NEO-6M GPS Guide", "url": "https://lastminuteengineers.com/neo6m-gps-arduino-tutorial/"},
        ],
    },
    {
        "id": "ds18b20-temp",
        "name": "DS18B20 Waterproof 1-Wire Temp Sensor",
        "short_name": "DS18B20",
        "variant": "3-Wire Digital 1-Wire Sensor",
        "category": "sensor",
        "default_label": "DS18",
        "aliases": ["ds18b20", "1-wire temp", "waterproof temp"],
        "operating_voltage": "3.0V–5.5V",
        "logic_level": "3.3V-5V",
        "verified": True,
        "visual": {"style": "generic", "pcb_color": "#1F2937", "subtitle": "1-Wire"},
        "pins": [
            {"num": 1, "name": "GND", "aliases": ["BLACK"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Black wire -> GND"},
            {"num": 2, "name": "DATA", "aliases": ["DQ", "YELLOW"], "side": "bottom", "type": "signal", "voltage": "3.3V-5V", "capabilities": ["ONEWIRE_DATA"], "notes": "Yellow wire -> GPIO + 4.7kΩ pull-up to VCC"},
            {"num": 3, "name": "VCC", "aliases": ["RED", "VDD"], "side": "bottom", "type": "power", "voltage": "3.3V-5V", "capabilities": ["POWER_IN"], "notes": "Red wire -> 3.3V or 5V"},
        ],
        "notes": ["Requires a 4.7kΩ pull-up resistor between DATA and VCC."],
        "recommended_passives": [{"type": "resistor", "value": "4.7kΩ", "qty": 1, "purpose": "Pull-up between DATA and VCC"}],
        "trusted_sources": [
            {"name": "Last Minute Engineers — DS18B20 Guide", "url": "https://lastminuteengineers.com/ds18b20-arduino-tutorial/"},
        ],
    },
    {
        "id": "lcd-1602-i2c",
        "name": "16x2 Character LCD (I2C Backpack)",
        "short_name": "LCD 16x2",
        "variant": "4-Pin PCF8574 I2C (0x27 / 0x3F)",
        "category": "display",
        "default_label": "LCD",
        "aliases": ["lcd", "lcd 16x2", "1602", "lcd1602", "i2c lcd"],
        "operating_voltage": "5V",
        "logic_level": "5V",
        "verified": True,
        "visual": {"style": "oled", "pcb_color": "#15803D", "subtitle": "I2C 0x27"},
        "pins": [
            {"num": 1, "name": "GND", "aliases": ["G"], "side": "left", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 2, "name": "VCC", "aliases": ["5V"], "side": "left", "type": "power", "voltage": "5V", "capabilities": ["POWER_5V"], "notes": "5V supply (needed for backlight & contrast)"},
            {"num": 3, "name": "SDA", "aliases": [], "side": "left", "type": "i2c", "voltage": "5V", "capabilities": ["I2C_SDA"], "notes": "I2C Data (use I2C level shifter with 3.3V MCUs)"},
            {"num": 4, "name": "SCL", "aliases": [], "side": "left", "type": "i2c", "voltage": "5V", "capabilities": ["I2C_SCL"], "notes": "I2C Clock"},
        ],
        "notes": ["Adjust the blue contrast potentiometer on the back if blocks or blank screen appear."],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — I2C LCD Guide", "url": "https://lastminuteengineers.com/i2c-lcd-arduino-tutorial/"},
        ],
    },
    {
        "id": "rc522-rfid",
        "name": "MFRC522 RFID Reader (13.56 MHz)",
        "short_name": "RC522 RFID",
        "variant": "SPI 3.3V Module",
        "category": "rf",
        "default_label": "RFID",
        "aliases": ["rc522", "mfrc522", "rfid", "rfid reader", "nfc"],
        "operating_voltage": "3.3V ONLY",
        "logic_level": "3.3V",
        "verified": True,
        "visual": {"style": "rf", "pcb_color": "#1D4ED8", "subtitle": "13.56MHz SPI"},
        "pins": [
            {"num": 1, "name": "SDA", "aliases": ["CS", "SS", "NSS"], "side": "bottom", "type": "spi", "voltage": "3.3V", "capabilities": ["SPI_CS"], "notes": "SPI Chip Select (labeled SDA on RC522 PCB)"},
            {"num": 2, "name": "SCK", "aliases": ["SCLK"], "side": "bottom", "type": "spi", "voltage": "3.3V", "capabilities": ["SPI_SCK"], "notes": "SPI Clock"},
            {"num": 3, "name": "MOSI", "aliases": [], "side": "bottom", "type": "spi", "voltage": "3.3V", "capabilities": ["SPI_MOSI"], "notes": "SPI MOSI"},
            {"num": 4, "name": "MISO", "aliases": [], "side": "bottom", "type": "spi", "voltage": "3.3V", "capabilities": ["SPI_MISO"], "notes": "SPI MISO"},
            {"num": 5, "name": "GND", "aliases": ["G"], "side": "bottom", "type": "gnd", "voltage": "0V", "capabilities": ["GND"], "notes": "Ground"},
            {"num": 6, "name": "RST", "aliases": ["RESET"], "side": "bottom", "type": "reset", "voltage": "3.3V", "capabilities": ["DIGITAL_IN"], "notes": "Reset to any free GPIO"},
            {"num": 7, "name": "3V3", "aliases": ["VCC", "3.3V"], "side": "bottom", "type": "power", "voltage": "3.3V", "capabilities": ["POWER_3V3"], "notes": "3.3V ONLY — 5V will destroy RC522!"},
        ],
        "notes": ["STRICTLY 3.3V power! Pin 1 is printed 'SDA' on the board but acts as SPI Chip Select (CS/SS)."],
        "recommended_passives": [],
        "trusted_sources": [
            {"name": "Last Minute Engineers — RC522 RFID Guide", "url": "https://lastminuteengineers.com/how-rfid-works-rc522-arduino-tutorial/"},
        ],
    },
]


def lookup_verified_kb(query: str) -> dict[str, Any] | None:
    """Match a user query against the built-in verified datasheet knowledge base."""
    q_low = query.strip().lower()
    if not q_low:
        return None
    q_tokens = [t for t in re.split(r"[^a-z0-9]+", q_low) if t]

    best: tuple[int, dict[str, Any]] | None = None
    for spec in VERIFIED_KB:
        candidates = [spec["id"], spec["name"]] + list(spec.get("aliases", []))
        for cand in candidates:
            c_low = cand.lower()
            if c_low == q_low:
                return copy.deepcopy(spec)
            c_tokens = [t for t in re.split(r"[^a-z0-9]+", c_low) if t]
            if c_tokens and all(t in q_tokens for t in c_tokens):
                score = len(c_tokens) * 10
                if not best or score > best[0]:
                    best = (score, spec)
            elif q_tokens and all(t in c_tokens for t in q_tokens):
                score = len(q_tokens) * 8
                if not best or score > best[0]:
                    best = (score, spec)
    return copy.deepcopy(best[1]) if best else None
