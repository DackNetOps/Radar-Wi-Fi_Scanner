# 📡 WiFi Radar Scanner

A Python-powered WiFi network scanner with a live **green radar display** in your browser.

---

## Features

- 🟢 Real-time animated green radar with rotating sweep
- 📶 Networks plotted by signal strength (stronger = closer to center)
- 🎨 Color-coded by band: **green** = 2.4 GHz · **cyan** = 5 GHz · **orange** = 6 GHz
- 🖱️ Hover over dots for detailed info (SSID, BSSID, channel, security, rate)
- 📋 Sortable network list panel with signal bars
- 🔄 Auto-refreshes every 10 seconds; manual Rescan button
- 🖥️ Demo mode with realistic mock networks if no WiFi adapter is available

---

## Requirements

- Python 3.8+
- Flask (`pip install flask`)
- Optional for real scanning:
  - **Linux**: `nmcli` (NetworkManager) or `iwlist`
  - **macOS**: `/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport`
  - **Windows**: `netsh wlan show networks`

---

## Installation & Run

```bash
# 1. Install Flask
pip install flask

# 2. Run the app
python app.py

# 3. Open in browser
#    http://localhost:5000
```

On Linux, for real WiFi scanning you may need to run with sudo:

```bash
sudo python app.py
```

---

## How It Works

| Component | Description |
|-----------|-------------|
| `app.py`  | Flask server + WiFi scanner + radar HTML/JS |
| `/api/scan` | JSON endpoint returning detected networks |
| Canvas radar | Animated sweep, ring indicators, colored dots |
| Demo mode | Activates automatically if no WiFi adapter found |

---

## Radar Legend

| Position | Meaning |
|----------|---------|
| Center   | Strongest signal (nearest) |
| Edge     | Weakest signal (farthest) |
| Rings    | NEAR / MED / FAR zones |

---

## Screenshot

```
╔══════════════════════════════╗
║  ●  WIFI·RADAR   SCANNING   ║
╠══════════════════════════════╣
║       Green rotating radar   ║
║  with glowing network dots   ║
║  colored by frequency band   ║
╚══════════════════════════════╝
```
