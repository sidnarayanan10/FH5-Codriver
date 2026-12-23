# Run the co-driver on your Windows 11 Inspiron

## 1. Copy the folder from the MacBook

Copy `sn_fh5_copilot` to a USB stick or cloud drive, then to the Inspiron, for
example to `C:\Users\<you>\Documents\sn_fh5_copilot`.

**Leave out the `.venv` folder.** It only works on the Mac. (Press
`Cmd + Shift + .` in Finder to see hidden folders.)

## 2. Install Python

Install Python 3.10 or newer (64-bit) from <https://www.python.org/downloads/>.
If the installer offers **Add python.exe to PATH**, tick it.

## 3. Install the packages (once, needs internet)

Open the folder in File Explorer, click the address bar, type `powershell` and
press Enter. Then run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

After this, the co-driver works fully offline.

## 4. Test it without the game

```powershell
.\.venv\Scripts\python.exe codriver.py --replay data\CivicRun1_baseline.csv --car "Civic"
```

You should see and hear a few callouts. Add `--no-voice` for text only.

## 5. Allow UDP port 20044 through the firewall

If the game runs on this same PC, you can usually skip this step. If Windows
shows a firewall pop-up for Python, allow **Private networks**.

To add the rule yourself, right-click Start, open **Terminal (Admin)** and run:

```powershell
New-NetFirewallRule -DisplayName "FH5 Co-Driver" -Direction Inbound -Protocol UDP -LocalPort 20044 -Action Allow -Profile Private
```

## 6. Turn on Data Out in Forza Horizon 5

Go to **Settings > HUD and Gameplay** and scroll to the bottom:

| Setting | Value |
| --- | --- |
| Data Out | On |
| Data Out IP Address | `127.0.0.1` (game on this PC) |
| Data Out IP Port | `20044` |

If the game runs on an Xbox or another PC, use the Inspiron's IPv4 address
instead. Run `ipconfig` to find it.

## 7. Drive

```powershell
.\.venv\Scripts\python.exe codriver.py --live --port 20044
```

Start driving. The car is detected automatically. Press `Ctrl + C` to stop.

## If something goes wrong

- **"no packets yet"**: check the Data Out settings, and that you are driving
  rather than in a menu. Add `--debug` to see live numbers.
- **Microsoft Store version gets no packets on `127.0.0.1`**: Windows can block
  Store apps from talking to the same PC. Try the PC's own IPv4 address first.
- **"already using this port"**: close other telemetry programs, including
  `telemetry_logger.py`.
- **No sound**: check the Windows volume. Callouts still appear as text.
- **Unknown car ordinal**: driving continues with safe default specs. Add the
  printed number to `data\ordinal_map.json`, for example:

  ```json
  { "1234": { "name": "2018 Ford Mustang RTR" } }
  ```
