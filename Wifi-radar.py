import subprocess
import re
import json
import random
import math
import time
from flask import Flask, jsonify, render_template_string
from threading import Thread

app = Flask(__name__)

# ─── WiFi Scanner ────────────────────────────────────────────────────────────

def parse_nmcli(output):
    """Parse nmcli dev wifi output."""
    networks = []
    lines = output.strip().split('\n')
    for line in lines[1:]:  # skip header
        line = line.strip().lstrip('*').strip()
        parts = re.split(r'\s{2,}', line)
        if len(parts) >= 5:
            try:
                ssid    = parts[0].strip() or "<hidden>"
                bssid   = parts[1].strip() if len(parts) > 1 else "??:??:??:??:??:??"
                mode    = parts[2].strip() if len(parts) > 2 else "Infra"
                chan    = parts[3].strip() if len(parts) > 3 else "?"
                rate    = parts[4].strip() if len(parts) > 4 else "?"
                signal  = parts[5].strip() if len(parts) > 5 else "0"
                sec     = parts[7].strip() if len(parts) > 7 else "WPA"
                signal_val = int(signal) if signal.isdigit() else 50
                networks.append({
                    "ssid":    ssid,
                    "bssid":   bssid,
                    "signal":  signal_val,
                    "channel": chan,
                    "security": sec,
                    "rate":    rate,
                })
            except Exception:
                continue
    return networks


def parse_iwlist(output):
    """Parse iwlist scan output."""
    networks = []
    cells = re.split(r'Cell \d+ -', output)
    for cell in cells[1:]:
        try:
            ssid    = re.search(r'ESSID:"(.*?)"', cell)
            bssid   = re.search(r'Address: ([\w:]+)', cell)
            signal  = re.search(r'Signal level=(-?\d+)', cell)
            quality = re.search(r'Quality=(\d+)/(\d+)', cell)
            channel = re.search(r'Channel[=:](\d+)', cell)
            enc     = re.search(r'Encryption key:(on|off)', cell)

            ssid_val = ssid.group(1) if ssid else "<hidden>"
            bssid_val = bssid.group(1) if bssid else "??:??:??:??:??:??"

            if quality:
                sig_pct = int(int(quality.group(1)) / int(quality.group(2)) * 100)
            elif signal:
                dbm = int(signal.group(1))
                sig_pct = max(0, min(100, 2 * (dbm + 100)))
            else:
                sig_pct = 50

            networks.append({
                "ssid":    ssid_val,
                "bssid":   bssid_val,
                "signal":  sig_pct,
                "channel": channel.group(1) if channel else "?",
                "security": "WPA" if (enc and enc.group(1) == "on") else "Open",
                "rate":    "?",
            })
        except Exception:
            continue
    return networks


def scan_wifi():
    """Try real scan, fall back to rich demo data."""
    # Try nmcli
    try:
        r = subprocess.run(
            ['nmcli', '-f', 'SSID,BSSID,MODE,CHAN,RATE,SIGNAL,BARS,SECURITY', 'dev', 'wifi'],
            capture_output=True, text=True, timeout=10
        )
        if r.returncode == 0 and r.stdout.strip():
            nets = parse_nmcli(r.stdout)
            if nets:
                return nets, "nmcli"
    except Exception:
        pass

    # Try iwlist
    try:
        ifaces = subprocess.run(['iwconfig'], capture_output=True, text=True, timeout=5)
        iface = re.search(r'^(\w+)\s+IEEE', ifaces.stdout, re.M)
        if iface:
            r = subprocess.run(
                ['iwlist', iface.group(1), 'scan'],
                capture_output=True, text=True, timeout=10
            )
            if r.returncode == 0 and r.stdout.strip():
                nets = parse_iwlist(r.stdout)
                if nets:
                    return nets, "iwlist"
    except Exception:
        pass

    # Demo mode — realistic mock networks
    return generate_demo_networks(), "demo"


_demo_seed = []
def generate_demo_networks():
    """Generate realistic-looking demo networks that slowly shift."""
    global _demo_seed
    t = time.time()
    random.seed(int(t / 8))  # rotate every 8 seconds

    names = [
        "HomeNetwork_5G", "NETGEAR42", "Linksys_Office",
        "AndroidAP_7E2F", "iPhone_James", "CoffeeShop_Free",
        "ATT-FIBER-8821", "Xfinity-7G2B", "TP-Link_2.4G",
        "Spectrum-9F3A", "DIRECT-Samsung-TV", "MySecureNet",
        "FamilyRouter", "GuestNetwork", "IoT_Devices_Only",
        "ASUS_5GHz_Pro", "ORBI-MAIN", "Mesh_Node_3",
    ]
    macs = [f"{random.randint(0,255):02X}:{random.randint(0,255):02X}:{random.randint(0,255):02X}:{random.randint(0,255):02X}:{random.randint(0,255):02X}:{random.randint(0,255):02X}" for _ in names]
    sec_opts = ["WPA2", "WPA3", "WPA2/WPA3", "Open", "WEP"]
    chans = [1, 2, 3, 4, 5, 6, 11, 36, 40, 44, 48, 100, 149, 153, 157, 161, 165]

    count = random.randint(7, min(len(names), 14))
    chosen = random.sample(list(enumerate(names)), count)

    networks = []
    for i, (idx, name) in enumerate(chosen):
        sig = random.randint(20, 98)
        # jitter signal slightly per-call
        jitter_seed = int(t) ^ (idx * 7919)
        random.seed(jitter_seed)
        sig = min(100, max(5, sig + random.randint(-4, 4)))
        random.seed(int(t / 8))
        networks.append({
            "ssid":    name,
            "bssid":   macs[idx],
            "signal":  sig,
            "channel": str(random.choice(chans)),
            "security": random.choice(sec_opts),
            "rate":    f"{random.choice([54,130,300,433,867,1200])} Mbit/s",
        })

    # sort strongest first
    networks.sort(key=lambda x: x["signal"], reverse=True)
    return networks


# Assign stable polar positions to networks (keyed by BSSID)
_position_cache = {}

def assign_radar_positions(networks):
    """
    Assign each network a (angle_deg, radius_pct) on the radar.
    Stronger signal → smaller radius (closer to center).
    Positions are cached per BSSID for stability.
    """
    result = []
    for net in networks:
        key = net["bssid"]
        if key not in _position_cache:
            angle = random.uniform(0, 360)
            _position_cache[key] = angle
        angle = _position_cache[key]
        # radius: signal 100 → ~5% from center, signal 0 → ~90%
        radius_pct = max(5, min(90, 95 - net["signal"] * 0.85))
        result.append({**net, "angle": angle, "radius_pct": radius_pct})
    return result


# ─── Routes ──────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template_string(HTML_PAGE)


@app.route("/api/scan")
def api_scan():
    nets, source = scan_wifi()
    nets = assign_radar_positions(nets)
    return jsonify({"networks": nets, "source": source, "count": len(nets)})


# ─── HTML / CSS / JS ─────────────────────────────────────────────────────────

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WiFi Radar Scanner</title>
<link href="https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Orbitron:wght@400;700;900&display=swap" rel="stylesheet">
<style>
  :root {
    --green:       #00ff41;
    --green-dim:   #00c832;
    --green-faint: #003a0f;
    --green-glow:  rgba(0,255,65,0.18);
    --bg:          #000d02;
    --panel-bg:    rgba(0,18,5,0.92);
    --text:        #00ff41;
    --text-dim:    #00a028;
    --danger:      #ff4141;
    --warn:        #ffd700;
  }

  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Share Tech Mono', monospace;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    overflow-x: hidden;
    background-image:
      radial-gradient(ellipse 60% 40% at 50% 0%, rgba(0,80,20,0.3) 0%, transparent 70%),
      repeating-linear-gradient(0deg, transparent, transparent 39px, rgba(0,255,65,0.03) 40px),
      repeating-linear-gradient(90deg, transparent, transparent 39px, rgba(0,255,65,0.03) 40px);
  }

  /* ── Header ── */
  header {
    width: 100%;
    padding: 18px 32px 10px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid rgba(0,255,65,0.15);
    background: rgba(0,10,3,0.8);
    backdrop-filter: blur(6px);
  }
  .logo {
    font-family: 'Orbitron', monospace;
    font-size: 1.4rem;
    font-weight: 900;
    letter-spacing: 0.2em;
    text-shadow: 0 0 14px var(--green);
  }
  .logo span { color: var(--text-dim); }
  .status-bar {
    font-size: 0.72rem;
    color: var(--text-dim);
    display: flex; gap: 24px; align-items: center;
  }
  .dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--green);
    box-shadow: 0 0 8px var(--green);
    display: inline-block;
    animation: pulse-dot 1.4s ease-in-out infinite;
  }
  @keyframes pulse-dot {
    0%,100% { opacity:1; transform:scale(1); }
    50% { opacity:0.4; transform:scale(0.7); }
  }

  /* ── Main layout ── */
  main {
    width: 100%;
    max-width: 1280px;
    padding: 28px 24px;
    display: grid;
    grid-template-columns: 1fr 360px;
    gap: 28px;
    flex: 1;
  }

  /* ── Radar canvas container ── */
  .radar-wrap {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
  }
  .radar-container {
    position: relative;
    width: min(560px, 90vw);
    height: min(560px, 90vw);
  }
  canvas#radar {
    width: 100%; height: 100%;
    border-radius: 50%;
    display: block;
    filter: drop-shadow(0 0 28px rgba(0,255,65,0.4));
  }
  .radar-label {
    font-family: 'Orbitron', monospace;
    font-size: 0.65rem;
    color: var(--text-dim);
    letter-spacing: 0.25em;
    text-align: center;
  }

  /* ── Tooltip ── */
  #tooltip {
    position: fixed;
    pointer-events: none;
    background: rgba(0,20,6,0.97);
    border: 1px solid var(--green-dim);
    border-radius: 4px;
    padding: 10px 14px;
    font-size: 0.75rem;
    line-height: 1.7;
    min-width: 200px;
    box-shadow: 0 0 20px rgba(0,255,65,0.25);
    display: none;
    z-index: 100;
  }
  #tooltip .tip-ssid {
    font-family: 'Orbitron', monospace;
    font-size: 0.82rem;
    font-weight: 700;
    color: var(--green);
    margin-bottom: 4px;
  }
  #tooltip .tip-row { color: var(--text-dim); }
  #tooltip .tip-row strong { color: var(--text); }

  /* ── Network list panel ── */
  .panel {
    background: var(--panel-bg);
    border: 1px solid rgba(0,255,65,0.18);
    border-radius: 8px;
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    max-height: 620px;
    overflow: hidden;
  }
  .panel-header {
    font-family: 'Orbitron', monospace;
    font-size: 0.7rem;
    letter-spacing: 0.2em;
    color: var(--text-dim);
    border-bottom: 1px solid rgba(0,255,65,0.12);
    padding-bottom: 8px;
    display: flex; justify-content: space-between;
  }
  .panel-header #net-count { color: var(--green); }
  .net-list {
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding-right: 4px;
  }
  .net-list::-webkit-scrollbar { width: 4px; }
  .net-list::-webkit-scrollbar-track { background: transparent; }
  .net-list::-webkit-scrollbar-thumb { background: var(--green-faint); border-radius: 2px; }

  .net-item {
    background: rgba(0,30,8,0.7);
    border: 1px solid rgba(0,255,65,0.1);
    border-radius: 4px;
    padding: 8px 10px;
    cursor: pointer;
    transition: border-color 0.2s, background 0.2s;
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 2px 8px;
    align-items: center;
  }
  .net-item:hover, .net-item.active {
    border-color: var(--green-dim);
    background: rgba(0,50,15,0.8);
  }
  .net-item .net-ssid {
    font-size: 0.8rem;
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    grid-column: 1;
  }
  .net-item .net-meta {
    font-size: 0.65rem;
    color: var(--text-dim);
    grid-column: 1;
  }
  .net-item .sig-bars {
    grid-column: 2;
    grid-row: 1 / 3;
    display: flex;
    flex-direction: row;
    align-items: flex-end;
    gap: 2px;
    height: 22px;
    align-self: center;
  }
  .sig-bar {
    width: 4px;
    background: var(--green-faint);
    border-radius: 1px;
    transition: background 0.4s;
  }
  .sig-bar.on { background: var(--green); box-shadow: 0 0 4px var(--green); }
  .sig-bar:nth-child(1) { height: 30%; }
  .sig-bar:nth-child(2) { height: 50%; }
  .sig-bar:nth-child(3) { height: 70%; }
  .sig-bar:nth-child(4) { height: 90%; }
  .sig-bar:nth-child(5) { height: 100%; }

  /* ── Scan button ── */
  .scan-btn {
    font-family: 'Orbitron', monospace;
    font-size: 0.72rem;
    letter-spacing: 0.15em;
    background: transparent;
    border: 1px solid var(--green-dim);
    color: var(--green);
    padding: 9px 20px;
    border-radius: 3px;
    cursor: pointer;
    transition: all 0.2s;
    width: 100%;
    text-transform: uppercase;
  }
  .scan-btn:hover { background: rgba(0,255,65,0.1); box-shadow: 0 0 12px rgba(0,255,65,0.3); }
  .scan-btn:disabled { opacity: 0.4; cursor: not-allowed; }

  .source-badge {
    text-align: center;
    font-size: 0.62rem;
    color: var(--text-dim);
    letter-spacing: 0.1em;
  }
  .source-badge.demo { color: var(--warn); }

  /* ── Frequency ring labels ── */
  .freq-labels {
    display: flex; gap: 12px; justify-content: center;
    font-size: 0.62rem; color: var(--text-dim);
    letter-spacing: 0.1em;
  }
  .freq-labels span { display: flex; align-items: center; gap: 5px; }
  .freq-dot { width: 7px; height: 7px; border-radius: 50%; }
  .freq-dot.c2 { background: var(--green); box-shadow: 0 0 6px var(--green); }
  .freq-dot.c5 { background: #00d4ff; box-shadow: 0 0 6px #00d4ff; }
  .freq-dot.c6 { background: #ff8c00; box-shadow: 0 0 6px #ff8c00; }

  @media (max-width: 900px) {
    main { grid-template-columns: 1fr; }
    .panel { max-height: 320px; }
  }
</style>
</head>
<body>

<header>
  <div class="logo">WIFI<span>·</span>RADAR</div>
  <div class="status-bar">
    <span><span class="dot"></span> SCANNING</span>
    <span id="hdr-count">— networks</span>
    <span id="hdr-time">--:--:--</span>
  </div>
</header>

<main>
  <!-- Radar -->
  <div class="radar-wrap">
    <div class="radar-container">
      <canvas id="radar" width="560" height="560"></canvas>
    </div>
    <div class="radar-label">SIGNAL STRENGTH RADAR — STRONGER = CLOSER TO CENTER</div>
    <div class="freq-labels">
      <span><span class="freq-dot c2"></span> 2.4 GHz</span>
      <span><span class="freq-dot c5"></span> 5 GHz</span>
      <span><span class="freq-dot c6"></span> 6 GHz</span>
    </div>
  </div>

  <!-- Panel -->
  <div class="panel">
    <div class="panel-header">
      <span>DETECTED NETWORKS</span>
      <span id="net-count">0</span>
    </div>
    <div class="net-list" id="net-list"></div>
    <div class="source-badge" id="source-badge">SOURCE: —</div>
    <button class="scan-btn" id="scan-btn" onclick="triggerScan()">⟳ RESCAN</button>
  </div>
</main>

<div id="tooltip"></div>

<script>
// ── State ─────────────────────────────────────────────────────────────────
let networks     = [];
let sweepAngle   = 0;
let animFrame;
let hoveredIdx   = -1;
let selectedIdx  = -1;
let scanInterval;

const canvas  = document.getElementById('radar');
const ctx     = canvas.getContext('2d');
const W = canvas.width, H = canvas.height;
const CX = W/2, CY = H/2;
const R  = W/2 - 8;

// ── Color by channel band ─────────────────────────────────────────────────
function bandColor(channel) {
  const ch = parseInt(channel) || 0;
  if (ch >= 1  && ch <= 14)  return { main:'#00ff41', glow:'rgba(0,255,65,',  name:'2.4GHz' };
  if (ch >= 32 && ch <= 177) return { main:'#00d4ff', glow:'rgba(0,212,255,', name:'5GHz'   };
  if (ch >= 1  && ch <= 233 && ch > 177) return { main:'#ff8c00', glow:'rgba(255,140,0,', name:'6GHz' };
  return { main:'#00ff41', glow:'rgba(0,255,65,', name:'2.4GHz' };
}

// ── Signal → bars ─────────────────────────────────────────────────────────
function sigToBars(sig) {
  if (sig >= 80) return 5;
  if (sig >= 60) return 4;
  if (sig >= 40) return 3;
  if (sig >= 20) return 2;
  return 1;
}

// ── Draw radar ────────────────────────────────────────────────────────────
function drawRadar() {
  ctx.clearRect(0, 0, W, H);

  // Background circle
  const bgGrad = ctx.createRadialGradient(CX, CY, 0, CX, CY, R);
  bgGrad.addColorStop(0,   'rgba(0,30,8,0.98)');
  bgGrad.addColorStop(0.6, 'rgba(0,12,3,0.98)');
  bgGrad.addColorStop(1,   'rgba(0,5,1,0.98)');
  ctx.beginPath();
  ctx.arc(CX, CY, R, 0, Math.PI*2);
  ctx.fillStyle = bgGrad;
  ctx.fill();

  // Range rings
  const rings = [0.25, 0.5, 0.75, 1.0];
  rings.forEach((r, i) => {
    ctx.beginPath();
    ctx.arc(CX, CY, R * r, 0, Math.PI*2);
    ctx.strokeStyle = i === 3 ? 'rgba(0,255,65,0.5)' : 'rgba(0,255,65,0.13)';
    ctx.lineWidth = i === 3 ? 1.5 : 1;
    ctx.stroke();
    // Ring label
    if (i < 3) {
      const labels = ['NEAR', 'MED', 'FAR'];
      ctx.fillStyle = 'rgba(0,255,65,0.3)';
      ctx.font = '10px Share Tech Mono';
      ctx.fillText(labels[i], CX + R * r + 4, CY - 3);
    }
  });

  // Cross-hair lines
  ctx.strokeStyle = 'rgba(0,255,65,0.15)';
  ctx.lineWidth = 1;
  for (let a = 0; a < 360; a += 45) {
    const rad = a * Math.PI / 180;
    ctx.beginPath();
    ctx.moveTo(CX, CY);
    ctx.lineTo(CX + Math.cos(rad) * R, CY + Math.sin(rad) * R);
    ctx.stroke();
  }

  // Degree ticks
  for (let a = 0; a < 360; a += 10) {
    const rad = a * Math.PI / 180;
    const inner = a % 30 === 0 ? R - 16 : R - 8;
    ctx.beginPath();
    ctx.moveTo(CX + Math.cos(rad) * inner, CY + Math.sin(rad) * inner);
    ctx.lineTo(CX + Math.cos(rad) * R, CY + Math.sin(rad) * R);
    ctx.strokeStyle = a % 90 === 0 ? 'rgba(0,255,65,0.5)' : 'rgba(0,255,65,0.18)';
    ctx.lineWidth = a % 90 === 0 ? 1.5 : 0.8;
    ctx.stroke();
  }

  // Cardinal labels
  const cardinals = [['N',270],['E',0],['S',90],['W',180]];
  ctx.font = 'bold 11px Share Tech Mono';
  ctx.fillStyle = 'rgba(0,255,65,0.5)';
  cardinals.forEach(([lbl, deg]) => {
    const rad = deg * Math.PI / 180;
    ctx.fillText(lbl, CX + Math.cos(rad) * (R - 22) - 4, CY + Math.sin(rad) * (R - 22) + 4);
  });

  // Sweep gradient (rotating sector)
  const sweepRad = sweepAngle * Math.PI / 180;
  const sweepGrad = ctx.createConicalGradientFallback(sweepAngle);
  ctx.save();
  ctx.beginPath();
  ctx.moveTo(CX, CY);
  ctx.arc(CX, CY, R, sweepRad - Math.PI*0.55, sweepRad, false);
  ctx.closePath();
  const sg = ctx.createConicalGradientFallback(sweepAngle);
  ctx.fillStyle = sg;
  ctx.fill();
  ctx.restore();

  // Sweep line
  ctx.beginPath();
  ctx.moveTo(CX, CY);
  ctx.lineTo(CX + Math.cos(sweepRad) * R, CY + Math.sin(sweepRad) * R);
  ctx.strokeStyle = 'rgba(0,255,65,0.9)';
  ctx.lineWidth = 2;
  ctx.shadowColor = '#00ff41';
  ctx.shadowBlur = 10;
  ctx.stroke();
  ctx.shadowBlur = 0;

  // Network dots
  networks.forEach((net, i) => {
    const angle   = net.angle * Math.PI / 180;
    const radius  = (net.radius_pct / 100) * R;
    const x = CX + Math.cos(angle) * radius;
    const y = CY + Math.sin(angle) * radius;
    const bc = bandColor(net.channel);
    const isHover  = hoveredIdx  === i;
    const isSelect = selectedIdx === i;
    const dotR = isHover || isSelect ? 9 : 6;

    // Pulse ring
    if (isSelect || isHover) {
      ctx.beginPath();
      ctx.arc(x, y, dotR + 7, 0, Math.PI*2);
      ctx.strokeStyle = bc.main;
      ctx.lineWidth = 1;
      ctx.globalAlpha = 0.4;
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    // Glow
    const grd = ctx.createRadialGradient(x, y, 0, x, y, dotR + 12);
    grd.addColorStop(0, bc.glow + '0.45)');
    grd.addColorStop(1, bc.glow + '0)');
    ctx.beginPath();
    ctx.arc(x, y, dotR + 12, 0, Math.PI*2);
    ctx.fillStyle = grd;
    ctx.fill();

    // Dot
    ctx.beginPath();
    ctx.arc(x, y, dotR, 0, Math.PI*2);
    ctx.fillStyle = isHover || isSelect ? bc.main : bc.glow + '0.9)';
    ctx.shadowColor = bc.main;
    ctx.shadowBlur = isHover || isSelect ? 18 : 8;
    ctx.fill();
    ctx.strokeStyle = bc.main;
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.shadowBlur = 0;

    // SSID label
    ctx.font = isHover || isSelect ? 'bold 11px Share Tech Mono' : '10px Share Tech Mono';
    ctx.fillStyle = isHover || isSelect ? bc.main : 'rgba(0,255,65,0.65)';
    const label = net.ssid.length > 14 ? net.ssid.slice(0,13)+'…' : net.ssid;
    const lx = x < CX ? x - ctx.measureText(label).width - 10 : x + 10;
    ctx.fillText(label, lx, y + 4);

    // store hit area
    net._x = x; net._y = y; net._r = dotR + 6;
  });

  // Center dot
  ctx.beginPath();
  ctx.arc(CX, CY, 4, 0, Math.PI*2);
  ctx.fillStyle = '#00ff41';
  ctx.shadowColor = '#00ff41';
  ctx.shadowBlur = 14;
  ctx.fill();
  ctx.shadowBlur = 0;
}

// Fake conical gradient using a conic-like arc fill
CanvasRenderingContext2D.prototype.createConicalGradientFallback = function(angleDeg) {
  const sweepRad = angleDeg * Math.PI / 180;
  const grd = this.createRadialGradient(CX, CY, 0, CX, CY, R);
  grd.addColorStop(0, 'rgba(0,255,65,0.0)');
  grd.addColorStop(1, 'rgba(0,255,65,0.0)');
  // Use a canvas pattern trick: fill a gradient sector
  const offscreen = document.createElement('canvas');
  offscreen.width = W; offscreen.height = H;
  const oc = offscreen.getContext('2d');
  const arc = 0.55 * Math.PI;
  for (let i = 0; i < 80; i++) {
    const frac = i / 79;
    const a = sweepRad - arc * frac;
    oc.beginPath();
    oc.moveTo(CX, CY);
    oc.arc(CX, CY, R, a, a + arc/79);
    oc.closePath();
    oc.fillStyle = `rgba(0,255,65,${0.13 * frac})`;
    oc.fill();
  }
  return this.createPattern(offscreen, 'no-repeat');
};

// ── Animation loop ────────────────────────────────────────────────────────
function animate() {
  sweepAngle = (sweepAngle + 1.2) % 360;
  drawRadar();
  animFrame = requestAnimationFrame(animate);
}

// ── Hit-test ──────────────────────────────────────────────────────────────
canvas.addEventListener('mousemove', e => {
  const rect = canvas.getBoundingClientRect();
  const scaleX = W / rect.width, scaleY = H / rect.height;
  const mx = (e.clientX - rect.left) * scaleX;
  const my = (e.clientY - rect.top) * scaleY;
  const tip = document.getElementById('tooltip');
  hoveredIdx = -1;
  for (let i = 0; i < networks.length; i++) {
    const n = networks[i];
    const dx = mx - n._x, dy = my - n._y;
    if (Math.sqrt(dx*dx+dy*dy) <= n._r) {
      hoveredIdx = i;
      const bc = bandColor(n.channel);
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 16) + 'px';
      tip.style.top  = (e.clientY - 20) + 'px';
      tip.innerHTML = `
        <div class="tip-ssid">${n.ssid}</div>
        <div class="tip-row"><strong>BSSID:</strong> ${n.bssid}</div>
        <div class="tip-row"><strong>Signal:</strong> ${n.signal}%</div>
        <div class="tip-row"><strong>Channel:</strong> ${n.channel} (${bc.name})</div>
        <div class="tip-row"><strong>Security:</strong> ${n.security}</div>
        <div class="tip-row"><strong>Rate:</strong> ${n.rate}</div>
      `;
      break;
    }
  }
  if (hoveredIdx === -1) tip.style.display = 'none';
});

canvas.addEventListener('click', e => {
  if (hoveredIdx !== -1) {
    selectedIdx = hoveredIdx === selectedIdx ? -1 : hoveredIdx;
    highlightListItem(selectedIdx);
  }
});

canvas.addEventListener('mouseleave', () => {
  document.getElementById('tooltip').style.display = 'none';
  hoveredIdx = -1;
});

// ── Network list ──────────────────────────────────────────────────────────
function renderList() {
  const list  = document.getElementById('net-list');
  list.innerHTML = '';
  const sorted = [...networks].sort((a,b) => b.signal - a.signal);
  sorted.forEach((net, i) => {
    const bars = sigToBars(net.signal);
    const barsHTML = Array.from({length:5}, (_,j) =>
      `<div class="sig-bar ${j < bars ? 'on' : ''}"></div>`
    ).join('');
    const div = document.createElement('div');
    div.className = 'net-item';
    div.dataset.bssid = net.bssid;
    div.innerHTML = `
      <div class="net-ssid">${net.ssid}</div>
      <div class="net-meta">${net.bssid} · CH${net.channel} · ${net.security}</div>
      <div class="sig-bars">${barsHTML}</div>
    `;
    div.onclick = () => {
      const idx = networks.findIndex(n => n.bssid === net.bssid);
      selectedIdx = idx === selectedIdx ? -1 : idx;
      highlightListItem(selectedIdx);
    };
    list.appendChild(div);
  });
}

function highlightListItem(idx) {
  document.querySelectorAll('.net-item').forEach(el => el.classList.remove('active'));
  if (idx >= 0) {
    const bssid = networks[idx].bssid;
    const el = document.querySelector(`.net-item[data-bssid="${bssid}"]`);
    if (el) { el.classList.add('active'); el.scrollIntoView({block:'nearest'}); }
  }
}

// ── Scan & update ─────────────────────────────────────────────────────────
async function fetchNetworks() {
  try {
    const res  = await fetch('/api/scan');
    const data = await res.json();
    networks = data.networks;

    document.getElementById('net-count').textContent = data.count;
    document.getElementById('hdr-count').textContent = `${data.count} networks`;
    const badge = document.getElementById('source-badge');
    badge.textContent = `SOURCE: ${data.source.toUpperCase()}`;
    badge.className = 'source-badge' + (data.source === 'demo' ? ' demo' : '');

    renderList();
  } catch(e) {
    console.error('Scan failed', e);
  }
}

function triggerScan() {
  const btn = document.getElementById('scan-btn');
  btn.disabled = true;
  btn.textContent = '⟳ SCANNING…';
  fetchNetworks().finally(() => {
    btn.disabled = false;
    btn.textContent = '⟳ RESCAN';
  });
}

// ── Clock ─────────────────────────────────────────────────────────────────
function updateClock() {
  const now = new Date();
  document.getElementById('hdr-time').textContent =
    now.toTimeString().slice(0,8);
}
setInterval(updateClock, 1000);

// ── Boot ──────────────────────────────────────────────────────────────────
fetchNetworks();
animate();
setInterval(fetchNetworks, 10000);   // auto-refresh every 10s
</script>
</body>
</html>
"""

if __name__ == "__main__":
    print("\n" + "="*52)
    print("  WiFi RADAR SCANNER")
    print("="*52)
    print("  Open your browser at:  http://localhost:5000")
    print("  Press Ctrl+C to stop.")
    print("="*52 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=False)
