# IO Dev Agent

Cross-platform electronics **Dev** component library, pin-to-pin wiring mapper, Electrical Rules Checker (ERC), starter pin-code generator, and **A4 Landscape PDF** student lab studio — built by **nelhorr (`IOModule`)**.

---

## Features

- **Mandatory Google Account Sign-In (Internet Required)**: Every Trainer/Colleague and Student signs in with their Google Account on launch and selects their role (`Trainer` or `Student`).
- **Admin Oversight & Official Shared `Dev/` Library**:
  - Only the **Admin** can publish, edit, or approve components in the official shared `Dev/` library.
  - Trainers and Students automatically sync the latest verified `Dev/` components on startup.
  - Anyone can propose new components into the **Pending Approvals** queue for Admin review.
  - Every Trainer/Student launch is logged (Name, Email, Role, OS, Timestamp) to the Admin Oversight dashboard with optional instant `ntfy` push alerts.
- **Clean Student-Friendly Landscape PDFs**:
  - **Page 1**: Project Name banner, crisp `+3.3V` / `+5V` / `GND` symbols (no spaghetti power rails), side-matched obstacle-free colored signal lanes, and numbered wire badges (`#1`, `#2`, …).
  - **Page 2**: Matching `#1`, `#2`, … tick-box **Student Wiring Checklist**, **BOM + Required Passives**, **ERC Safety Warnings**, and **Arduino C++ (`pins.h`) / MicroPython (`pins.py`)** pin definitions.
- **Zero Heavy Dependencies**: Pure Python 3.9+ + standard modern browser (Windows, macOS Intel & Apple Silicon, Linux, Raspberry Pi).

---

## Quick Start for Colleagues (Trainers) & Students

### Prerequisite
- **Python 3.9 or newer** ([python.org/downloads](https://www.python.org/downloads/) — on Windows, tick **"Add Python to PATH"**).
- An **internet connection** and a **Google Account**.

### 1. Download
Click **Code → Download ZIP** on GitHub and unzip it, **or** clone it:
```bash
git clone https://github.com/IOModule/IO-Dev-Agent.git
cd IO-Dev-Agent
```

### 2. Guided Setup (with Optional Local Ollama AI) or Direct Launch

| Platform | Guided Setup (Installs Shortcut + Optional Ollama AI) | Direct Launch Anytime |
|---|---|---|
| **Windows 10 / 11** | Run **`setup_windows.bat`** | Double-click **`start_windows.bat`** |
| **macOS (Intel & Apple Silicon)** | Run **`./setup_mac.sh`** | Double-click **`start_mac.command`** (or `IO Dev Agent.app`) |
| **Linux / Raspberry Pi** | Run **`./setup_linux.sh`** | Run **`./start_linux.sh`** |

> **Local Ollama AI (Optional):** On the main page (**Agent** tab → **Local AI (Ollama + Internet)**), you can toggle Local Ollama ON or OFF and switch installed models (`llama3.2:3b`, `qwen2.5-coder:3b`, `qwen2.5-coder:7b`) anytime without restarting.

### 3. Sign In
1. Your browser opens automatically to `http://localhost:8765/`.
2. Click **Continue with Google Account**.
3. On your first login, confirm your **Full Name** and choose **Trainer / Colleague** or **Student**.
4. The latest verified shared `Dev/` library syncs automatically — enter a **Project Name** and start wiring!

---

## CLI & Antigravity Multi-Subagent Usage (Advanced)

```bash
# List all components cached in Dev/
./io_agent.sh list-dev

# Build a project + auto-wire + export clean A4 Landscape PDF
./io_agent.sh new-project \
  --name "Smart LoRa Weather Node" \
  --components "esp32 s3 as S3, oled as OLED, dht22 as DHT22, lora as LoRa, push button as BTN, buzzer as Bzr" \
  --auto-wire --pdf
```

The repository also includes `.agents/skills/io-dev-agent/SKILL.md` for **Google Antigravity** multi-subagent pinout scouting and schematic generation.
