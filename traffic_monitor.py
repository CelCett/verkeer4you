#!/usr/bin/env python3
"""
Traffic Monitor -- Eindhoven -> Turnhout (A021)
Cloud version for GitHub Actions.
Runs once per invocation; the workflow handles the 10-min schedule.
Reads TOMTOM_API_KEY from environment (GitHub Secret).
"""

import csv
import json
import os
import sys
from datetime import datetime
from urllib.error import URLError
from urllib.request import urlopen

# --- CONFIGURATION ---------------------------------------------------------

TOMTOM_API_KEY  = os.environ.get("TOMTOM_API_KEY", "")
ORIGIN          = "51.326002,5.229518"
DESTINATION     = "51.29767727163615,5.0644942373547845"
ALERT_DELAY_MIN = 10
START_HOUR      = 6
STOP_HOUR       = 21

# --- FILE PATHS ------------------------------------------------------------

_DIR          = os.path.dirname(os.path.abspath(__file__))
LOG_FILE       = os.path.join(_DIR, "traffic_log.csv")
DASHBOARD_FILE = os.path.join(_DIR, "traffic_dashboard.html")

# ---------------------------------------------------------------------------

# Colors for overlay chart — cycles automatically for future days
PALETTE = [
    "#e6194b","#3cb44b","#4363d8","#f58231","#911eb4",
    "#42d4f4","#f032e6","#9A6324","#469990","#800000",
    "#aaffc3","#808000","#ffd8b1","#000075","#a9a9a9",
]


def fetch_route():
    url = (
        "https://api.tomtom.com/routing/1/calculateRoute/"
        f"{ORIGIN}:{DESTINATION}/json"
        f"?travelMode=car&traffic=true&key={TOMTOM_API_KEY}"
    )
    with urlopen(url, timeout=15) as resp:
        summary = json.loads(resp.read())["routes"][0]["summary"]
    travel   = summary["travelTimeInSeconds"] / 60
    delay    = summary.get("trafficDelayInSeconds", 0) / 60
    baseline = summary.get("noTrafficTravelTimeInSeconds",
                           summary["travelTimeInSeconds"]) / 60
    return round(travel, 1), round(delay, 1), round(baseline, 1)


def append_log(travel, delay, baseline):
    now = datetime.now()
    new_file = not os.path.isfile(LOG_FILE)
    with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["timestamp", "date", "weekday", "time",
                        "travel_min", "delay_min", "baseline_min"])
        w.writerow([
            now.isoformat(timespec="seconds"),
            now.strftime("%Y-%m-%d"),
            now.strftime("%A"),
            now.strftime("%H:%M"),
            travel, delay, baseline,
        ])


def build_dashboard(rows):
    chart_rows = rows

    # Main timeline chart data
    data_delays = json.dumps([
        {"x": r["timestamp"], "y": float(r["delay_min"])}
        for r in chart_rows
    ])

    # Overlay chart: group by date, x = minutes since midnight
    days_data = {}
    for r in chart_rows:
        d = r["date"]
        h, m = map(int, r["time"].split(":"))
        days_data.setdefault(d, []).append({"x": h * 60 + m, "y": float(r["delay_min"])})

    overlay_datasets = []
    for i, date in enumerate(sorted(days_data)):
        color = PALETTE[i % len(PALETTE)]
        overlay_datasets.append({
            "label": date,
            "data": sorted(days_data[date], key=lambda p: p["x"]),
            "borderColor": color,
            "backgroundColor": "transparent",
            "fill": False,
            "tension": 0.35,
            "pointRadius": 1,
            "borderWidth": 1.5,
        })
    data_overlay = json.dumps(overlay_datasets)

    # Dynamic x-axis range for overlay chart (rounded to nearest hour)
    all_x = [p["x"] for ds in overlay_datasets for p in ds["data"]]
    x_min = (min(all_x) // 60) * 60 if all_x else 360
    x_max = ((max(all_x) // 60) + 1) * 60 if all_x else 1260

    # Table (last 100 rows, newest first)
    table_rows_html = ""
    for r in reversed(rows[-100:]):
        cls = ' class="alert"' if float(r["delay_min"]) >= ALERT_DELAY_MIN else ""
        table_rows_html += (
            f'<tr><td>{r["date"]}</td><td>{r["weekday"][:3]}</td>'
            f'<td>{r["time"]}</td>'
            f'<td{cls}>{r["delay_min"]}</td>'
            f'<td>{r["travel_min"]}</td>'
            f'<td>{r["baseline_min"]}</td></tr>\n'
        )

    updated    = datetime.now().strftime("%Y-%m-%d %H:%M")
    last_delay  = rows[-1]["delay_min"]  if rows else "--"
    last_travel = rows[-1]["travel_min"] if rows else "--"
    last_time   = rows[-1]["time"]       if rows else "--"
    delay_class = "stat red" if rows and float(rows[-1]["delay_min"]) >= ALERT_DELAY_MIN else "stat"

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="refresh" content="300">
<title>Traffic Monitor -- Eindhoven to Turnhout</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4/dist/chart.umd.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3/dist/chartjs-adapter-date-fns.bundle.min.js"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #f0f2f5;
         color: #1a1a1a; padding: 1.5rem; }}
  h1   {{ font-size: 1.25rem; margin-bottom: .3rem; }}
  .meta {{ color: #666; font-size: .82rem; margin-bottom: 1.5rem; }}
  .stat-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-bottom: 1rem; }}
  .charts-row {{ display: grid; grid-template-columns: 5fr 1fr; gap: 1rem; margin-bottom: 1rem; }}
  @media (max-width: 700px) {{
    .stat-row, .charts-row {{ grid-template-columns: 1fr; }}
  }}
  .card {{ background: #fff; border-radius: 10px; padding: 1.25rem;
           box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .stat {{ font-size: 2rem; font-weight: 700; color: #1565c0; }}
  .stat.red {{ color: #c62828; }}
  .stat-label {{ font-size: .8rem; color: #888; margin-top: .2rem; }}
  canvas {{ max-height: 260px !important; }}
  table {{ width: 100%; border-collapse: collapse; font-size: .82rem; }}
  th    {{ text-align: left; padding: .4rem .6rem; background: #f5f5f5;
           font-weight: 600; border-bottom: 2px solid #ddd; }}
  td    {{ padding: .3rem .6rem; border-bottom: 1px solid #eee; }}
  tr:hover td {{ background: #fafafa; }}
  .alert {{ color: #c62828; font-weight: 700; }}
</style>
</head>
<body>
<h1>Traffic Monitor -- Eindhoven to Turnhout (A021)</h1>
<p class="meta">Updated: {updated} (CET/CEST) &nbsp;|&nbsp; {len(rows)} data points
&nbsp;|&nbsp; <a href="traffic_log.csv">Download CSV</a>
&nbsp;|&nbsp; Auto-refreshes every 5 min</p>

<div class="stat-row">
  <div class="card">
    <div class="{delay_class}">{last_delay} min</div>
    <div class="stat-label">Latest traffic delay (at {last_time})</div>
  </div>
</div>

<div class="charts-row">
  <div class="card"><canvas id="delayChart"></canvas></div>
  <div class="card" style="display:flex;flex-direction:column"><canvas id="overlayChart" style="flex:1;min-height:0"></canvas></div>
</div>

<div class="card">
  <table>
    <thead>
      <tr><th>Date</th><th>Day</th><th>Time</th>
          <th>Delay (min)</th><th>Travel (min)</th><th>Baseline (min)</th></tr>
    </thead>
    <tbody>{table_rows_html}</tbody>
  </table>
</div>

<script>
const dataDelays  = {data_delays};
const dataOverlay = {data_overlay};

const timeScale = {{
  type: 'time',
  time: {{
    tooltipFormat: 'dd MMM HH:mm',
    displayFormats: {{ hour: 'EEE HH:mm', day: 'dd MMM' }}
  }},
  ticks: {{ maxTicksLimit: 10, maxRotation: 40, font: {{ size: 10 }} }}
}};

// Main timeline chart
new Chart(document.getElementById('delayChart'), {{
  type: 'line',
  data: {{ datasets: [{{ label: 'Delay (min)', data: dataDelays,
    borderColor: '#c62828', backgroundColor: 'rgba(198,40,40,.12)',
    fill: true, tension: .35, pointRadius: 2, borderWidth: 1.5 }}] }},
  options: {{
    responsive: true, animation: false,
    plugins: {{
      legend: {{ display: false }},
      title: {{ display: true, text: 'Traffic delay over time (min)', font: {{ size: 13 }} }}
    }},
    scales: {{ x: timeScale, y: {{ beginAtZero: true, ticks: {{ font: {{ size: 10 }} }} }} }}
  }}
}});

// Overlay chart: all days on the same time-of-day axis
new Chart(document.getElementById('overlayChart'), {{
  type: 'line',
  data: {{ datasets: dataOverlay }},
  options: {{
    responsive: true, maintainAspectRatio: false, animation: false,
    plugins: {{
      legend: {{
        display: true, position: 'bottom',
        labels: {{ font: {{ size: 8 }}, boxWidth: 10, padding: 4 }}
      }},
      title: {{ display: true, text: 'By day', font: {{ size: 11 }} }}
    }},
    scales: {{
      x: {{
        type: 'linear',
        min: {x_min}, max: {x_max},
        ticks: {{
          stepSize: 120,
          font: {{ size: 8 }},
          maxRotation: 90,
          callback: function(v) {{
            const h = Math.floor(v / 60);
            const m = String(v % 60).padStart(2, '0');
            return h + ':' + m;
          }}
        }}
      }},
      y: {{ beginAtZero: true, ticks: {{ font: {{ size: 8 }} }} }}
    }}
  }}
}});
</script>
</body>
</html>
"""
    with open(DASHBOARD_FILE, "w", encoding="utf-8") as f:
        f.write(html)


def read_log():
    if not os.path.isfile(LOG_FILE):
        return []
    with open(LOG_FILE, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    now = datetime.now()  # TZ=Europe/Paris set in workflow

    if now.weekday() >= 5 or not (START_HOUR <= now.hour < STOP_HOUR):
        print(f"{now.strftime('%H:%M')} -- outside window, skipping.")
        sys.exit(0)

    travel, delay, baseline = fetch_route()
    append_log(travel, delay, baseline)
    rows = read_log()
    build_dashboard(rows)
    print(f"{now.strftime('%H:%M')} | travel={travel} min | delay={delay} min | baseline={baseline} min")


if __name__ == "__main__":
    now = datetime.now()
    if now.weekday() >= 5 or not (START_HOUR <= now.hour < STOP_HOUR):
        print(f"{now.strftime('%H:%M')} -- outside window, skipping.")
        sys.exit(0)
    travel, delay, baseline = fetch_route()
    append_log(travel, delay, baseline)
    rows = read_log()
    build_dashboard(rows)
    print(f"{now.strftime('%H:%M')} | travel={travel} min | delay={delay} min | baseline={baseline} min")
