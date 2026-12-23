**Forza Horizon 5 AI Driving Co-Driver**  
An offline, real-time driving co-driver for **Forza Horizon 5** written in Python. It listens to FH5's 60 Hz UDP "Data Out" telemetry stream (or replays recorded CSV logs), detects driving mistakes in real time, and speaks varied, car-aware coaching callouts without slowing down the game or requiring any cloud APIs.  
- **100% offline & lightweight** — no LLM APIs, no ML models, no GUI. Processes live 60 Hz telemetry in memory (~0.035 ms/frame on a 2023 MacBook Pro) so it runs smoothly on a 2021 Dell Inspiron 15 3511.  
- **Cross-platform** — works on both  **Windows 11** (SAPI via pyttsx3) and  **macOS** (pyttsx3 with automatic fallback to macOS say).  
- **Car-aware** — automatically identifies your car from FH5's car_ordinal using data/cars-with-ids.csv (892 cars), adapts to upgrades and mid-session car switches, and tailors advice to drivetrain (FWD/RWD/AWD), engine placement, weight distribution, and grip.  
- **Dynamic coaching** — builds sentences on the fly from modular observation, context, and advice pieces rather than repeating a fixed list of pre-written lines.  
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANUlEQVR4nO3OQQmAABRAsSfYxKK/kJXEkyE8WcGbCFuCLTOzVXsAAPzFsVZ3dX4cAQDgvesB/vEF9H9odtUAAAAASUVORK5CYII=)  
**Project Structure**  
sn_fh5_copilot/  
 ├── codriver.py            # Main CLI runner (live mode & CSV replay)  
 ├── telemetry.py           # UDP live stream & CSV replay -> TelemetryFrame  
 ├── cars.py                # Car database loader, live upgrade overrides, name search  
 ├── dynamics.py            # 0.5s rolling-window analyzer & 4 mistake detectors  
 ├── instructor.py          # Event prioritization, cooldowns & session stats  
 ├── language.py            # Dynamic, car-aware coaching sentence builder  
 ├── voice.py               # Non-blocking background TTS speaker  
 ├── telemetry_logger.py    # Original 324-byte Dash UDP parser & CSV recorder  
 ├── requirements.txt       # pandas, numpy, pyttsx3  
 ├── RUN_ON_WINDOWS.md      # Quick-start guide for Windows 11  
 └── data/  
     ├── cars-with-ids.csv          # 892 FH5 cars with specs & car_ordinal IDs  
     ├── ordinal_map.json           # User fallback map for unknown/DLC/NaN-ID cars  
     ├── CivicRun1_baseline.csv     # Recorded Civic telemetry for offline testing  
     └── CivicRun1_tuned.csv        # Recorded tuned Civic telemetry for testing  
   
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANUlEQVR4nO3OMQ2AABAAsSNhwgJOUPcjIpnRgQU2QtIq6DIze3UGAMBf3Gu1VcfXEwAAXrseaJEEL8XMiYMAAAAASUVORK5CYII=)  
**Installation & Setup**  
**Dependencies**  
Only three third-party packages are used (plus Python's standard library):  
- pandas — loads data/cars-with-ids.csv and replay CSVs once up front (never inside the 60 Hz loop).  
- numpy — available for rolling math.  
- pyttsx3 — offline text-to-speech (Windows SAPI / macOS).  
**Windows 11 (Direct System Python — No Virtual Environment)**  
If you already have Python 3.10+ installed on Windows:  
cd C:\path\to\sn_fh5_copilot  
 python -m pip install -r requirements.txt  
   
*(If * *py* * is not recognized, use * *python* * instead of * *py* *.)*  
**macOS**  
cd ~/sn_fh5_copilot  
 python3 -m pip install -r requirements.txt  
   
*(Or use a virtual environment with * *.venv/bin/python* *.)*  
**Forza Horizon 5 "Data Out" Setup (Live Mode)**  
In Forza Horizon 5, open **Settings → HUD and Gameplay** and scroll to the bottom:  
| | |  
|-|-|  
| **Setting** | **Value** |   
| **Data Out** | On |   
| **Data Out IP Address** | 127.0.0.1 (if FH5 runs on the same PC) or your PC's IPv4 address (if playing on Xbox / another PC) |   
| **Data Out IP Port** | 20044 |   
   
If Windows Firewall prompts you the first time you run live mode, allow **Private networks**. To add the firewall rule manually in  **Terminal (Admin)**:  
New-NetFirewallRule -DisplayName "FH5 Co-Driver" -Direction Inbound -Protocol UDP -LocalPort 20044 -Action Allow -Profile Private  
   
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANUlEQVR4nO3OMQ2AABAAsSNhQAQ60PcrIhnxgQU2QtIq6DIze3UGAMBf3Gu1VcfXEwAAXrseS14EKxPCORkAAAAASUVORK5CYII=)  
**Usage & CLI Reference**  
Run codriver.py in either --live mode or --replay mode (mutually exclusive, one is required).  
**All Command-Line Flags**  
| | | |  
|-|-|-|  
| **Flag** | **Default** | **Description** |   
| --live | — | Listen for live FH5 UDP packets on --host:--port. |   
| --replay CSV | — | Play back a recorded telemetry CSV file. |   
| --car QUERY | None | Car name search for replay mode (e.g. "Civic", "2016 Civic"). Not needed in live mode. |   
| --speed FLOAT | 1.0 | Replay speed multiplier (1.0 = real time, 2.0 = 2× speed, 0 = instant max speed). |   
| --host IP | 0.0.0.0 | Local IP address to bind in live mode. |   
| --port INT | 20044 | UDP port to listen on in live mode (must match FH5 Data Out port). |   
| --no-voice | False | Print callouts to the console without speaking them. |   
| --debug | False | Print 1-second telemetry snapshots and every newly detected event. |   
   
**Common Commands**  
**1. Live driving on Windows:**  
python codriver.py --live --port 20044  
   
**2. Live driving with debug telemetry:**  
python codriver.py --live --port 20044 --debug  
   
**3. Real-time replay with voice:**  
python codriver.py --replay data\CivicRun1_baseline.csv --car "Civic" --speed 1.0  
   
**4. Instant text-only test with debug output:**  
python codriver.py --replay data\CivicRun1_baseline.csv --car "Civic" --speed 0 --no-voice --debug  
   
**5. Selecting a specific car year in replay mode:**  
   
 --car "Civic" matches multiple Civics and picks the newest production match (2018 Honda Civic Type R). Add a year or model word to narrow it down:  
python codriver.py --replay data\CivicRun1_tuned.csv --car "2016 Civic Type R" --speed 1.0  
   
**6. Recording new telemetry CSVs (unchanged ** **telemetry_logger.py** ** CLI):**  
python telemetry_logger.py --port 20044 --duration 300  
   
*(Note: Do not run * *telemetry_logger.py* * and * *codriver.py --live* * at the same time on the same port.)*  
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANklEQVR4nO3OMQ2AABAAsSNBACP6MMH6NpGACyywEZJWQZeZ2aszAAD+4l6rrTq+ngAA8Nr1AL+6BElk4wV6AAAAAElFTkSuQmCC)  
**Reading the Output**  
**Startup Summary**  
FH5 Co-Driver  
 Car:        2018 Honda Civic Type R  
   Drivetrain: FWD, Front-Engine  
   Class:      A 727  
   Weight:     3,117 lb (62% front)  
   Grip:       G60 0.96 g, G120 1.02 g (stock)  
 Voice:      on  
   
In live mode, the car summary prints automatically as soon as the first driving packet arrives, and prints a Car switch: block whenever you change cars or load a different tune.  
**Coaching Callouts**  
[00:08.1] The nose is pushing wide quite a bit and building. Breathe off the gas so the fronts can steer.  
 [00:16.0] On corner entry, with heavy braking, the wheels are losing bite noticeably. Taper brake pressure into the corner to settle the light rear end.  
 [00:03.6] (!) Back off the gas now.  
   
- [MM:SS.t] is active driving time (pauses and menus are excluded).  
- (!) marks an **urgent** callout (severity >= 0.85), which uses a shorter, punchier tip-only phrasing and can cut the cooldown timer in half.  
**Debug Lines (**--debug **)**  
  00:16.0  70.9mph steer -0.91 thr 0.00 brk 0.47 lat -1.34g slip -0.70 -0.22 -6.15 -0.09 corner_entry  
   00:16.0 >> braking_instability corner_entry severity 0.47 confidence 0.67 steady  
   
- **Stats line (once per second):** driving clock, speed (mph), steering (-1 left to +1 right), throttle (0–1), brake (0–1), lateral acceleration (g), tire slip ratios (FL FR RL RR), and current driving phase.  
- **Event line (** **>>** **):** printed when a condition first crosses the 200 ms persistence threshold, showing condition, phase, severity, confidence, and trend. (Not every >> event is spoken if a cooldown is active.)  
**Session Summary (on exit / **Ctrl + C **)**  
Session: 00:43.0 of driving  
   understeer           happened 3x, called out 1x  
   braking instability  happened 1x, called out 1x  
   
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANklEQVR4nO3OQQmAABRAsScYxpg/h5VMYARvRrCCNxG2BFtmZquOAAD4i3Ot7mr/egIAwGvXA224BcUMk6pDAAAAAElFTkSuQmCC)  
**How Everything Works**  
**Data Pipeline**  
  FH5 UDP (60 Hz)  or  Recorded CSV  
                  │  
                  ▼  
           telemetry.py          Unpacks 324-byte Dash packets or paces CSV rows  
                  │              into a uniform TelemetryFrame  
                  ▼  
              cars.py            Looks up CarProfile by ordinal (live) or name (replay)  
                  │              and overlays live upgrade stats  
                  ▼  
            dynamics.py          Maintains 0.5s rolling window, classifies corner phase,  
                  │              detects 4 mistakes lasting >= 200 ms  
                  ▼  
           instructor.py         Picks highest-priority event, enforces cooldowns,  
                  │              counts session issues  
                  ▼  
            language.py          Builds a fresh 3-part coaching sentence tailored to  
                  │              the car & situation (no canned sentence bank)  
                  ▼  
             voice.py            Speaks on a background thread without blocking  
   
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANElEQVR4nO3OQQmAABRAsad4EEtY9QcxnUms4E2ELcGWmTmrKwAA/uLeqrU6vp4AAPDa/gDzXgM37EF77AAAAABJRU5ErkJggg==)  
**Module-by-Module Breakdown**  
***1. *** *telemetry.py* *** — Unified Data Stream***  
- Defines TelemetryFrame (@dataclass(slots=True) for low memory overhead) containing:  
  - **Always present:**timestamp_ms, speed_mps, yaw_rate, pitch, roll, lat_accel_g, long_accel_g, steer_input, throttle, brake, gear, rpm, tire_slip_ratio (fl, fr, rl, rr), susp_travel_norm (fl, fr, rl, rr).  
  - **Live-only (** **None** ** in CSV replay):**car_ordinal, car_class, car_performance_index, drivetrain_type (0=FWD, 1=RWD, 2=AWD), power, torque, wheel_on_rumble_strip, tire_combined_slip, tire_slip_angle.  
- live_stream(host, port) reuses parse_packet() and to_log_row() from telemetry_logger.py, skips paused/menu packets (is_race_on != 1), never writes CSVs, and yields frames directly in memory.  
- replay_stream(csv_path, speed) loads the CSV once with pandas.read_csv(), converts it to plain dicts, and yields frames paced by timestamp_ms. Gaps longer than 500 ms are treated as pauses and skipped; speed=0 runs at full CPU speed.  
***2. *** *cars.py* *** — Car Database & Live Auto-Detection***  
- Loads data/cars-with-ids.csv once (cached with @lru_cache) and builds an int(ID) -> CarProfile dictionary, safely skipping the 2 rows with NaN IDs (2022 Extreme E Odyssey 21 e-SUV and 2018 Ford Mustang RTR) and filling any missing B100/A100/EV fields with sensible defaults (g60=0.95, g120=g60, b60=130.0, weight_dist_front=0.52).  
- Merges user entries from data/ordinal_map.json for DLC cars or the 2 NaN-ID cars.  
- get_profile(car_ordinal, live_frame, fallback_drivetrain) overlays live UDP fields (drivetrain_type, car_class, car_performance_index, and peak power/torque) so swapped drivetrains and upgrades are respected, and sets is_modified=True when they differ from stock.  
- If an unknown car_ordinal appears during live driving, it never blocks waiting for input() — it uses a safe fallback profile and prints the ordinal so you can add it to data/ordinal_map.json later.  
- search_cars(query) supports multi-word name lookup for replay mode, prioritizing production cars and newer years.  
***3. *** *dynamics.py* *** — Rolling-Window Physics & Mistake Detection***  
- Keeps a collections.deque covering the last **500 ms** (~30 frames at 60 Hz) and a  **150 ms** smoothing window using plain Python math (faster than creating numpy arrays/DataFrames on every packet).  
- **Noise filtering:** ignores frames below 8.0 m/s (~18 mph), resets cleanly on pauses/rewinds/car switches, and in live mode ignores slip spikes while any wheel is on a rumble strip (wheel_on_rumble_strip).  
- **Adaptive grip:** blends G60 and G120 by speed, then adjusts grip_scale upward if the car pulls more lateral g than stock (e.g., upgraded slicks) or slowly downward on loose surfaces.  
- **Driving phase:** classifies each frame as straight, braking_zone, corner_entry, mid_corner, or corner_exit using lateral g, longitudinal g, brake/throttle inputs, and whether cornering load is building or fading.  
- **Four detectors** (each produces a normalized score where >= 1.0 for at least  **200 ms**, allowing < 60 ms flickers, emits an event):  
  1. **understeer** — steering > 0.25 while cornering, not countersteering, yaw rate is at least 15% below expected turn rate, and front tire slip is elevated (adjusted for front weight distribution; uses tire_combined_slip and tire_slip_angle in live mode).  
  2. **rear_traction_loss** — on throttle (> 0.45) while cornering with elevated rear slip. Most sensitive on RWD (0.35), moderate on AWD (0.50), and requires both rear tires slipping on FWD (0.70) so a lifted inside rear wheel doesn't false-trigger.  
  3. **braking_instability** — heavy braking (> 0.5) with deep negative slip (wheel lockup, capped per wheel so one lifted tire doesn't distort the score) or straight-line yaw wobble (> 0.12 rad/s).  
  4. **bottoming_out** — at least 3 frames in the 0.5 s window with any wheel's susp_travel_norm >= 0.97 (capped below urgent severity).  
- Each emitted event is a dictionary with: condition, phase, severity (0–1), trend (increasing/steady/decreasing), throttle, brake, lat_g, speed_mph, drivetrain, confidence (0–1), and timestamp_ms.  
***4. *** *instructor.py* *** — Prioritization & Anti-Spam Cooldowns***  
- Scores candidate events by severity * confidence * priority, where:  
  - braking_instability & rear_traction_loss: 1.5×  
  - understeer: 1.0×  
  - bottoming_out: 0.7×  
- Enforces cooldowns using the **telemetry clock** (so --speed 0 replay behaves identically to live driving):  
  - **5.0 s** minimum between any two callouts.  
  - **10.0 s** minimum before repeating the same condition.  
  - **2.5 s** global cooldown override for urgent events (severity >= 0.85).  
- Tracks episode counts (issue_counts, grouping continuous slides separated by < 1.0 s) and spoken counts (callout_counts).  
***5. *** *language.py* *** — Dynamic Coaching Sentence Builder***  
- Assembles every callout from three modular parts instead of static templates:  
  1. **Observation:** car/tire subject + action + intensity word (from severity) + optional trend (and building, but settling).  
  2. **Context:** corner phase + pedal state (at full throttle, hard on the brakes, trailing the brake, etc.).  
  3. **Tip:** tailored to drivetrain, engine_placement, and weight_dist_front — for example:  
    - *FWD understeer on power:* ease throttle so the front tires can steer.  
    - *Mid/Rear-engine understeer off power:* carry light brake into the turn to load the nose.  
    - *Mid/Rear-engine rear slip:* roll back throttle smoothly without snapping it shut (avoiding lift-off spin).  
    - *RWD rear slip:* squeeze throttle more gradually (or  *"Back off the gas now."* when urgent).  
- Varies sentence order (observation → tip, context → observation → tip, observation + context → tip, or short tip-only when severity >= 0.85) and remembers the last 14 word pieces in a deque so wording doesn't repeat back-to-back.  
***6. *** *voice.py* *** — Non-Blocking Offline Speech***  
- Runs TTS on a background daemon thread reading from a queue.Queue, so Speaker.say(text, urgent=False) returns immediately (~0.06 ms).  
- Drops stale queued messages when a newer one arrives so speech never falls behind the car, while never letting a normal message overwrite an urgent one.  
- Tries Pyttsx3Backend first (initializing COM on the worker thread on Windows and using a fresh engine per utterance to avoid the classic pyttsx3 single-sentence hang), then falls back to MacSayBackend on macOS, and finally to console text only if no TTS driver is available.  
- Detects hung speech engines (STUCK_AFTER_S = 15.0) and automatically fails over to the next backend.  
- Easy to swap in another local TTS engine: pass any class with a speak(text) method to Speaker(backends=[MyEngine]).  
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANklEQVR4nO3OMQ2AABAAsSNBCkJfFSqwwIgHRiywEZJWQZeZ2ao9AAD+4lyruzq+ngAA8Nr1AOH8BeZxN/IIAAAAAElFTkSuQmCC)  
**Customizing & Tuning**  
**Adjusting Sensitivity & Cooldowns**  
All key tuning knobs live at the top of their respective files:  
| | | | |  
|-|-|-|-|  
| **File** | **Constant** | **Default** | **Effect** |   
| dynamics.py | MIN_EVENT_MS | 200 | How long a mistake must last (ms) before triggering. |   
| dynamics.py | UNDERSTEER_DEFICIT | 0.15 | Lower = more sensitive to understeer. |   
| dynamics.py | STEER_OVERASK | 1.25 | Raise for more understeer callouts at full lock. |   
| dynamics.py | REAR_SLIP_LIMIT | RWD 0.35 / AWD 0.50 / FWD 0.70 | Lower = more sensitive to rear wheelspin. |   
| dynamics.py | LOCK_SLIP | 0.8 | Lower = more sensitive to brake lockup. |   
| instructor.py | GLOBAL_COOLDOWN_MS | 5_000 | Minimum ms between any two callouts. |   
| instructor.py | REPEAT_COOLDOWN_MS | 10_000 | Minimum ms before repeating the same condition. |   
| instructor.py | URGENT_COOLDOWN_MS | 2_500 | Cooldown for urgent (severity >= 0.85) events. |   
| voice.py | SPEECH_RATE | 190 | Spoken words per minute. |   
   
**Adding Unknown or DLC Cars**  
When live mode sees a car_ordinal not in data/cars-with-ids.csv, it prints the number. Add it to data/ordinal_map.json:  
{  
   "1234": { "name": "2018 Ford Mustang RTR" },  
   "5678": { "name": "2024 Custom DLC Car", "drivetrain": "RWD", "g60": 1.15, "weight_lbs": 3100 }  
 }  
   
If "name" matches a car in cars-with-ids.csv, its full stock specs are pulled automatically; any extra fields you include override those values.  
![](data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAnEAAAACCAYAAAA3pIp+AAAABmJLR0QA/wD/AP+gvaeTAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAANklEQVR4nO3OYQ1AABSAwc8mi5wvkwZyCKCAACr4Z7a7BLfMzFYdAQDwF+da3dX+9QQAgNeuB6feBdUJcyS2AAAAAElFTkSuQmCC)  
**Troubleshooting**  
- **No module named 'pandas'** — Run py -m pip install -r requirements.txt (Windows) or python3 -m pip install -r requirements.txt (macOS).  
- **...no packets yet** ** in live mode** — Confirm FH5  **Data Out** is On, port is 20044, and you are actively driving (FH5 stops sending packets in menus/pause screens). For the Microsoft Store version of FH5 on Windows, if 127.0.0.1 is blocked by UWP loopback isolation, use your PC's local IPv4 address (from ipconfig) instead.  
- **already using this port** — Close any other telemetry app (including telemetry_logger.py) using UDP port 20044, or pick another port with --port.  
- **No voice output** — Check system volume and make sure --no-voice is not set. If pyttsx3 fails to initialize, the co-driver prints a warning and continues showing text callouts.  
