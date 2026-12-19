# Engineer's Field Guide: AI-Rover on LEGO WeDo 2.0

Welcome, engineer! Your AI-Rover can see the world through an onboard smartphone camera, recognize **80 everyday objects** (like a `cat`, `dog`, `sports ball`, `car`, `cup`, or `person`) using the **YOLO11** neural network, read **QR road signs**, and obey programs you build yourself in **TurboWarp (Scratch 3.0)**.

---

## 1. Mounting the Phone on Your Chassis

A typical smartphone weighs 170-220 g, which is heavy for a LEGO WeDo 2.0 drivetrain — good mechanical balance makes a huge difference:

1. **Keep the center of gravity directly over the drive axle (or center of the wheelbase).** If the phone hangs too far forward, the rover will nose-dive when stopping.
2. **Camera tilt:** Mount the phone nearly upright with a slight forward tilt (~5°) so it sees both the floor ahead (balls, pets) and road QR signs.
3. **LEGO Technic cradle:**
   - Build a U-shaped Technic beam frame with side rails so the phone cannot slide sideways during sharp turns.
   - Secure the phone with two rubber bands across the corners — **keep the camera lenses and side volume/power buttons clear**.
4. **Orientation:** Landscape (horizontal) works best. If your build requires portrait or upside-down mounting, just set `rotate: 90`, `180`, or `270` in `config.yaml`.

---

## 2. Setting Up the "Eyes" (IP Webcam on Android)

1. Connect the **phone** and your **Linux PC** to the **same Wi-Fi network**.
2. Open the **IP Webcam** app on the phone.
3. Go to **Video preferences**:
   - **Video resolution:** `640x480` (sweet spot for ultra-low lag and fast AI detection).
   - **Video quality:** `65`–`75`.
   - **Orientation:** `Landscape` (if mounted horizontally).
   - **FPS limit:** `20` or `25` (smooth telemetry while keeping the phone cool).
4. **Important: stop the phone's battery saver from killing the camera stream.**
   - On Huawei phones (EMUI) open **Settings -> Battery -> App launch -> IP Webcam**: turn OFF *Manage automatically* and keep all 3 toggles ON (*Auto-launch*, *Secondary launch*, *Run in background*).
   - On other brands (Xiaomi, Samsung, Oppo and others) find the battery optimisation setting for IP Webcam and turn it off.
   - Inside IP Webcam, enable **Keep screen awake** (or use *Actions -> Dim screen* to save battery while streaming).
5. Scroll to the very bottom of IP Webcam's main screen and tap **Start server**.
6. Look at the bottom of the camera preview — you will see an IP address such as `http://192.168.0.42:8080`.
7. Open `config.yaml` on your PC and set that URL with `/video` at the end:
   ```yaml
   camera:
     source: "http://192.168.0.42:8080/video"
   ```
   *(Tip: if testing over a USB cable with `adb forward tcp:8080 tcp:8080`, set `source: "http://127.0.0.1:8080/video"`.)*

---

## 3. Printable QR Road Signs

The script `tools/generate_qr.py` creates ready-to-print **A4** sheets inside `qr_cards/`:
- `qr_cards/QR_SHEET_A4_MAIN.png` — the 4 core signs: **`FORWARD`**, **`LEFT`**, **`RIGHT`**, **`STOP`**.
- `qr_cards/QR_SHEET_A4_BONUS.png` — bonus signs: **`TURBO`** and **`BASE_A`**.

To regenerate them at any time:
```bash
source .venv/bin/activate
python tools/generate_qr.py
```

**Engineer's tip:** Print the A4 sheet, cut out the 4 signs, glue them onto thin cardboard, and slot them into simple 2-brick LEGO stands to build your own indoor test track!

---

## 4. Opening AI-Rover Studio in 5 Seconds (Zero Setup, 100% Offline)

You do **not** need to install Scratch or TurboWarp — your rover has its own built-in **visual block editor (AI-Rover Studio)** right inside the project!

1. Press the **green button** on your LEGO WeDo 2.0 SmartHub (its LED will blink blue).
2. Run `./start.sh` — your browser automatically opens **AI-Rover Studio** (`http://127.0.0.1:8766/` or `http://127.0.0.1:8786/`).
3. Everything is on **one clean screen**:
   - **Left:** Colorful Scratch-style word blocks (**Events**, **Motors**, **Light**, **AI Vision**, **Control**, **Operators**, **Variables**).
   - **Top bar:** Choose any of the **4 built-in Starter Missions** and click **Load**, save/open your own `.json` programs, and hit the big green **RUN** or red **STOP** button!
   - **Right:** Live **Rover POV Camera** (with YOLO object boxes and QR sign banners), live **AI Sensor Readouts** (`Main Object`, `QR Code`, `Target X`, `Target Size`), and a **Quick Test Drive** pad to test your wheels before coding!

*(Optional: if you prefer TurboWarp Desktop instead, launch `./start.sh --turbowarp` and load `turbowarp/wedo_ai_extension.js` with "Run without sandbox" checked.)*

---

## 5. Three Engineering Missions in AI-Rover Studio

> **Safety rule:** If your rover heads toward a wall or table edge, press **`SPACEBAR`** or click the red **STOP** button — motor power cuts out immediately!
> **Shortcut:** All 3 missions below (plus the PRO version) are already pre-loaded in the **Mission** dropdown at the top of AI-Rover Studio — try building them yourself first, or click **Load** to study how they work!

---

### Mission 1: "The STOP Sign" (3-Minute Warm-Up)

**Goal:** Drive forward with a green hub light. As soon as the camera spots the `STOP` QR code, switch the hub light to red and stop immediately.

Build these blocks:

```scratch
when green flag clicked
set hub LED color [green v]
move [forward v] at speed (50) %
wait until <(QR code text) = [STOP]>
stop motors
set hub LED color [red v]
```

**Bonus experiment:** Add an `if <see object [person v]> then` check so your rover also brakes automatically if a human steps in front of it!

---

### Mission 2: "QR Road-Sign Test Track"

**Goal:** Lay out a mini track in your room using the `FORWARD`, `LEFT`, `RIGHT`, `TURBO`, and `STOP` cards. Make the rover read each sign and navigate the course autonomously.

```scratch
when green flag clicked
forever
  if <(QR code text) = [STOP]> then
    stop motors
    set hub LED color [red v]
  else
    if <(QR code text) = [LEFT]> then
      set hub LED color [yellow v]
      move [left v] at speed (55) %
      wait (0.6) seconds
      move [forward v] at speed (50) %
    else
      if <(QR code text) = [RIGHT]> then
        set hub LED color [yellow v]
        move [right v] at speed (55) %
        wait (0.6) seconds
        move [forward v] at speed (50) %
      else
        if <(QR code text) = [TURBO]> then
          set hub LED color [blue v]
          move [forward v] at speed (80) %
        else
          if <(QR code text) = [FORWARD]> then
            set hub LED color [green v]
            move [forward v] at speed (50) %
          end
        end
      end
    end
  end
end
```

**Engineer's tuning:** The turn time (`wait (0.6) seconds`) depends on your floor surface (hardwood vs. carpet) and wheel diameter. Tune that number (e.g., `0.45` or `0.8`) until your rover nails a crisp 90° turn!

---

### Mission 3: "Smart Autopilot: Chase a Ball or Cat"

**Goal:** Spot a `sports ball` (or `cat`) in the camera feed, steer smoothly toward it using **`target offset X (-100..100)`**, and brake once you get close (**`target size (distance 0..100) > 40`**).

#### Version A — Simple 3-Zone Steering (Left / Center / Right)

```scratch
when green flag clicked
forever
  if <see object [sports ball v]> then
    set hub LED color [green v]
    if <(target size (distance 0..100)) > [40]> then
      // Close enough — brake!
      stop motors
    else
      if <(target offset X (-100..100)) < [-15]> then
        // Target is to the left — steer left (left slower, right faster)
        drive: left motor (25) % right motor (60) %
      else
        if <(target offset X (-100..100)) > [15]> then
          // Target is to the right — steer right
          drive: left motor (60) % right motor (25) %
        else
          // Target is centered — full speed ahead!
          drive: left motor (55) % right motor (55) %
        end
      end
    end
  else
    // Target lost — wait (or spin slowly to search!)
    stop motors
    set hub LED color [blue v]
  end
end
```

#### Version B — PRO Level: Proportional Steering (Like a Real Self-Driving Car!)

Instead of jerky fixed turns, compute each wheel's speed directly from `target offset X`:
- **Left motor:** `(50) + ((target offset X (-100..100)) * (0.4))`
- **Right motor:** `(50) - ((target offset X (-100..100)) * (0.4))`

Drop those two math formulas straight into **`drive: left motor (...)% right motor (...)%`**. The farther off-center the target is, the sharper the rover steers; when the target is centered (`X = 0`), both motors run smoothly at `50%`!

> **Note for 1-motor chassis (`mode: "single_diff"`):** If your chassis uses 1 motor with a mechanical differential/ratchet, replace `drive: left... right...` with `move [forward]` when `X` is between `-20` and `+20`, and `move [left]` (reverse to turn) when the target is off to the side!

---

## 6. Teach Your Own AI (Recognize Your Cat, LEGO Car, or Favorite Toy!)

Want your rover to recognize **your specific cat**, a **custom LEGO truck**, or a **hand-drawn rocket sign**? You can train your own neural network right inside **AI-Rover Studio** in **1–2 seconds** (even without a GPU!):

1. Click the purple **`★ Teach AI`** button in the top toolbar.
2. Type a name for your object (for example, `my_cat` or `red_truck`) and click **`+ Add Object`**.
3. Hold the object inside the green dashed box in front of the rover's camera and click **`Burst x5`** (turn the object slightly as it snaps 5 photos) — OR click **`Upload`** to load photos from your computer!
   - *Pro tip:* Aim for **5–10 photos** per object from slightly different angles. You can also add a `background` class (empty room) to reduce false matches.
4. Click **`Train AI Now`** — in ~1 second your new neural network is trained and saved!
5. Close the window, open **AI Vision** blocks, and pick **`★ my_cat`** right from the `see object [...]` or `confidence of [...] (%)` dropdown!

### Bonus Explorer Tools Inside AI-Rover Studio
- **AI X-Ray Slider (`20%–85%`):** Drag the confidence slider on the right panel to see how neural networks trade off sensitivity vs. accuracy in real time!
- **Sound & Voice Studio (`🎤 Sounds` button + `Sound` blocks):** Choose between **Default**, **Female**, and **Rajesh (Indian accent)** voices (`set voice to [...]`, `say [...] with voice [...]`), trigger built-in effects (**ta-daa!**, **victory fanfare**, **level up**, **police siren**, **red alert**, **danger buzzer**, **horn**, **laser**, **robot chirp**), or **record your own voice / upload MP3 & WAV files** so they appear automatically inside `play sound [...]`!
- **`</> Code` Button:** Click **`</> Code`** in the top bar to see the real JavaScript code generated live from your Scratch blocks!
- **`⚙ Cameras` & Dual-Camera Mode:** Click **`⚙ Cameras`** on the Rover Eyes card to change your phone IP anytime (saved automatically to `config.yaml`) OR connect a **2nd camera** (a second phone or your PC webcam `0`!) for **Dual-Cam** games like **Mission 6: Dual-Cam Relay**!
- **Extra Built-in Lessons:** Try **Mission 4: Guard Rover**, **Mission 5: Friend or Foe**, and **Mission 6: Dual-Cam Relay** (Cam 1 triggers Female + Ta-daa, Cam 2 triggers Rajesh + Police Siren!).

---

## 7. Universal Hardware Support (WeDo, SPIKE, Powered Up, Chinese Kits & Arduino!)

**AI-Rover Studio** works with almost any educational or DIY robot kit — just click the **Hub pill** in the top-right corner of the Studio to switch hardware live without restarting!

| Kit / Robot | Driver ID | Connection | Notes |
|---|---|---|---|
| **Any LEGO / BLE Kit (Auto)** | `auto` | Bluetooth LE | Automatically finds WeDo 2.0, Powered Up / SPIKE BLE, or BLE UART kits |
| **LEGO WeDo 2.0 SmartHub** | `wedo2` | Bluetooth LE | Ports A & B + RGB LED + battery % |
| **LEGO Technic / City / BOOST / SPIKE (BLE)** | `powered_up` | Bluetooth LE | Official LWP3.0 protocol (also works with Pybricks!) |
| **LEGO SPIKE Prime / Essential (USB)** | `spike_usb` | USB Cable | Plug directly into `/dev/ttyACM*` (no flashing needed) |
| **Chinese BLE Kits (Elegoo, Cada, HM-10, JDY-08, ESP32, micro:bit)** | `ble_uart` | Bluetooth LE | Auto-detects HM-10 (`FFE1`) & Nordic NUS (`6E40`); customizable commands in `config.yaml` |
| **Arduino / ESP32 / Pico / Makeblock / HC-05 Kits** | `serial` | USB / BT Serial | Ready-to-flash universal L298N/TB6612 sketch in `firmware/universal_rover_arduino/` |
| **Remote Raspberry Pi / ESP32 Wi-Fi Robots** | `wifi_http` | Wi-Fi HTTP | Includes ready-to-run `firmware/raspberry_pi_rover/pi_rover_server.py` (with auto-stop watchdog!) |
| **Raspberry Pi Local GPIO** | `rpi_gpio` | Local GPIO | Run AI-Rover Studio directly on Raspberry Pi 4/5 wired to L298N / TB6612 (`gpiozero`) |
| **No Hardware Yet** | `sim` | Local | Full Virtual Simulator for coding & testing AI Vision anywhere |

---

## 8. Next Level (Phase 2)

When you are ready to train a full custom **YOLO11** object detector (with bounding boxes on dozens of custom classes), drop your new `my_model.pt` into `models/` and change a single line in `config.yaml`:
```yaml
vision:
  model_path: "models/my_model.pt"
```
The HUD, Bluetooth driver, and AI-Rover Studio will automatically recognize your custom YOLO model!
