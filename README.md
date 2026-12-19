# AI-Rover Studio

An offline-ready, STEM-friendly AI robotics platform for **Linux**. Turn a smartphone into a Wi-Fi POV camera, run real-time **YOLO11n + QR + Teachable Custom AI** on your PC, and control **LEGO® WeDo 2.0** (genuine or compatible BLE hubs), **LEGO® Powered Up / SPIKE™**, **Arduino / ESP32**, **Raspberry Pi**, or an **Xbox 360 / USB Gamepad** using a visual Scratch-style block editor.

> **Independent Open-Source Project:** AI-Rover Studio is built from scratch as an educational robotics tool. It is **not affiliated with, sponsored by, or endorsed by The LEGO Group**. *LEGO®*, *WeDo®*, *SPIKE™*, and *Powered Up* are trademarks of The LEGO Group.

---

## Key Features

- **100% Offline Visual Block Studio** (`editor/` powered by Apache-2.0 Blockly):
  - Starter & Pro palettes, live generated JavaScript code viewer, 7 guided starter missions (`missions.js`), and TurboWarp extension (`turbowarp/wedo_ai_extension.js`).
  - Parallel event workflows (`when gamepad [...] pressed`, `when camera sees [...]`).
- **3-Layer AI Vision (`src/vision.py`, `src/custom_ai.py`)**:
  - Pretrained **YOLO11n** (80 COCO classes) + **QR Code** reader + **Teach My Rover AI** few-shot MobileNetV3 trainer (~1 second on CPU) to recognize cats, toys, or custom signs.
  - Supports **1 or 2 simultaneous cameras** (IP Webcam MJPEG / USB Webcam) with per-camera rotation, horizontal/vertical flip, detached floating PiP window, fullscreen, and dated evidence snapshots.
- **Universal Multi-Robot Hardware Drivers (`src/drivers/`)**:
  - **Simultaneous Robot 1 + Robot 2 slots** (`tank` or `single_diff` chassis modes, live motor inversion & port swapping).
  - Supports **WeDo 2.0 SmartHub** (including direct ATT/L2CAP `gatttool` transport for compatible BLE clones), **LEGO Powered Up / LWP3.0**, **SPIKE USB**, **generic BLE UART (HM-10 / ESP32 / NUS)**, **USB Serial** (`firmware/universal_rover_arduino`), **Raspberry Pi Wi-Fi / GPIO** (`firmware/raspberry_pi_rover`), and a **Virtual Simulator** (`--no-wedo`).
- **Racing-Game Style Gamepad Controls (`src/gamepad.py`)**:
  - Plug-and-play Xbox 360 / USB / Bluetooth gamepad support (`/dev/input/js*`):
    - **`RT`** = Analog Forward Gas (`22%..100%`)
    - **`LT`** = Analog Reverse / Brake (`-22%..-100%`)
    - **`Left Stick / D-Pad ◀ ▶`** = Smooth differential steering on the move (or spin in place at standstill)
    - **`LB / RB`** = Cruise gear down / up (`25%..100%`)
    - Fully remappable buttons & sound triggers in Studio.
- **Voice, Sound FX & Phone Walkie-Talkie (`editor/phone_speaker.html`)**:
  - Built-in synth effects, custom microphone recordings / MP3 uploads, character TTS voices, and live PC-to-Phone WebSocket speaker relay.

---

## Quick Start (Linux)

### 1. Clone & install dependencies
```bash
git clone https://github.com/Dinoelm/ai-rover-studio.git
cd ai-rover-studio
./install.sh          # Fast lightweight CPU PyTorch (~200 MB, runs YOLO11n at 320px smoothly)
# Optional (NVIDIA GPU acceleration only, ~3.5 GB):
# ./install.sh --cuda
```
`install.sh` is written for Debian-based distributions (`apt`). On other distributions, install the same system packages with your own package manager.

### 2. Run AI-Rover Studio
```bash
./start.sh
```
This launches the Python vision + hardware bridge, WebSocket/HTTP server, and opens **AI-Rover Studio** in your browser.

For simulator-only testing without physical hardware:
```bash
./start.sh --no-wedo --device cpu
```

### 3. Stream Video from Any Phone (Android, iPhone, or USB Webcam)

You can mount **any smartphone** (Android or iPhone) on your rover as a wireless Wi-Fi POV camera, or use a USB/laptop webcam. Click **Cameras** inside AI-Rover Studio (or edit `config.yaml`) and paste the stream source:

- **Android — IP Webcam (Google Play, Recommended) or DroidCam:**
  1. Connect the phone to the same Wi-Fi network as your Linux PC.
  2. Open **IP Webcam** → set video resolution to **640×480** (for lowest latency) → tap **Start server**.
  3. Enter the shown IP & port (e.g. `192.168.1.105:8080` or `http://192.168.1.105:8080/video`) as **Camera 1** in Studio.
- **iPhone / iPad (iOS) — IP Camera Lite or DroidCam (App Store):**
  1. Open the app on your iPhone (same Wi-Fi) and turn on the HTTP/MJPEG stream server.
  2. Copy the MJPEG stream URL shown in the app (e.g. `http://192.168.1.106:8081/video` or `192.168.1.106:8081`) into **Camera 1** or **Camera 2**.
- **USB / Built-in PC Webcam:** enter `0` (or `1` for a second USB camera).
- **Dual-Camera Missions:** connect two phones at the same time (e.g. **Cam 1** mounted on the rover + **Cam 2** watching a finish gate or second room) and rotate/flip either stream in 1 click.

### 4. Run Self-Tests
```bash
./.venv/bin/python -m tools.test_gamepad
```

### 5. Persistent User Data (Safe Updates & Reinstalls)
Your trained **Teach AI** object models, recorded voices/sounds, captured photos, autosaved block projects, and hardware/camera settings are stored outside the repository folder in:
- `~/.local/share/ai-rover-studio/` (`custom_ai/`, `photos/`, `projects/`)
- `~/.config/ai-rover-studio/user_override.yaml`

So even if you delete `~/ai-rover-studio` and re-clone from GitHub (`git clone ...`), all your trained models and settings stay safe!

---

## Project Structure

```text
ai-rover-studio/
├── config.example.yaml      # Default template copied to config.yaml on first run
├── config.yaml              # Local machine camera IPs, hardware & port config (gitignored)
├── install.sh               # Setup script (.venv, bluez, models, PyTorch CPU/CUDA)
├── start.sh                 # One-command launcher
├── requirements.txt         # Python dependencies
├── src/
│   ├── main.py              # Async orchestrator, HTTP/WS API, telemetry loop
│   ├── vision.py            # YOLO11n, QR decoder, color probe
│   ├── custom_ai.py         # MobileNetV3 few-shot custom object trainer
│   ├── gamepad.py           # /dev/input/js* racing-style driving + sysfs battery monitor
│   ├── bridge.py            # Local HTTP + WebSocket bridge
│   └── drivers/             # WeDo 2.0 (Bleak + gatttool), Powered Up, BLE UART, Serial, RPi, Sim
├── editor/                  # Local Blockly Studio UI, monochrome SVG icon sprite, Phone Speaker
├── firmware/                # Arduino & Raspberry Pi companion firmware
├── tools/
│   ├── generate_qr.py       # Printable QR road signs generator
│   └── test_gamepad.py      # Gamepad, motor scaling, and WeDo I/O verification suite
├── turbowarp/               # Offline TurboWarp Scratch 3.0 extension
└── docs/                    # Student build & mission guide (KID_GUIDE.md)
```

---

## License

Released under the [MIT License](LICENSE). See `LICENSE` for third-party open-source attributions (`Blockly` Apache-2.0) and trademark notices.
