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

# --- CONFIGURATION ------------------------------------------------------------

TOMTOM_API_KEY  = os.environ.get("TOMTOM_API_KEY", "")
ORIGIN          = "51.326002,5.229518"
DESTINATION     = "51.29767727163615,5.0644942373547845"
ALERT_DELAY_MIN = 20
START_HOUR      = 13
STOP_HOUR       = 20

# --- FILE PATHS ---------------------------------------------------------------

_DIR           = os.path.dirname(os.path.abspath(__file__))
LOG_FILE       = os.path.join(_DIR, "traffic_log.csv")
DASHBOARD_FILE = os.path.join(_DIR, "traffic_dashboard.html")

# ------------------------------------------------------------------------------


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
    chart_rows = rows[-500:]
    baseline = float(rows[0]["baseline_min"]) if rows else 0

    data_delays  = json.dumps([{"x": r["timestamp"], "y": float(r["delay_min"])}  for r in chart_rows])
    data_travels = json.dumps([{"x": r["timestamp"], "y": float(r["travel_min"])} for r in chart_rows])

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
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-bottom: 1rem; }}
  @media (max-width: 700px) {{ .grid {{ grid-template-columns: 1fr; }} }}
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
<div class="grid">
  <div class="card">
    <div class="{delay_class}">{last_delay} min</div>
    <div class="stat-label">Latest traffic delay (at {last_time})</div>
  </div>
  <div class="card">
    <div class="stat">{last_travel} min</div>
    <div class="stat-label">Latest total travel time (baseline approx {baseline:.0f} min)</div>
  </div>
</div>
<div class="grid">
  <div class="card"><canvas id="delayChart"></canvas></div>
  <div class="card"><canvas id="travelChart"></canvas></div>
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
const dataTravels = {data_travels};
const timeScale = {{
  type: 'time',
  time: {{
    tooltipFormat: 'dd MMM HH:mm',
    displayFormats: {{ hour: 'EEE HH:mm', day: 'dd MMM' }}
  }},
  ticks: {{ maxTicksLimit: 10, maxRotation: 40, font: {{ size: 10 }} }}
}};
const sharedOpts = {{
  responsive: true, animation: false,
  plugins: {{ legend: {{ display: false }} }},
  scales: {{ x: timeScale, y: {{ beginAtZero: true, ticks: {{ font: {{ size: 10 }} }} }} }}
}};
new Chart(document.getElementById('delayChart'), {{
  type: 'line',
  data: {{ datasets: [{{ label: 'Delay (min)', data: dataDelays,
    borderColor: '#c62828', backgroundColor: 'rgba(198,40,40,.12)',
    fill: true, tension: .35, pointRadius: 2, borderWidth: 1.5 }}] }},
  options: {{ ...sharedOpts, plugins: {{ ...sharedOpts.plugins,
    title: {{ display: true, text: 'Traffic delay (min)', font: {{ size: 13 }} }} }} }}
}});
new Chart(document.getElementById('travelChart'), {{
  type: 'line',
  data: {{ datasets: [{{ label: 'Travel (min)', data: dataTravels,
    borderColor: '#1565c0', backgroundColor: 'rgba(21,101,192,.12)',
    fill: true, tension: .35, pointRadius: 2, borderWidth: 1.5 }}] }},
  options: {{ ...sharedOpts, plugins: {{ ...sharedOpts.plugins,
    title: {{ display: true, text: 'Total travel time (min)', font: {{ size: 13 }} }} }} }}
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

    # Exit silently outside monitoring window (cron runs slightly wider than needed)
    if now.weekday() >= 5 or not (START_HOUR <= now.hour < STOP_HOUR):
        print(f"{now.strftime('%H:%M')} -- outside window, skipping.")
        sys.exit(0)

    travel, delay, baseline = fetch_route()
    append_log(travel, delay, baseline)
    rows = read_log()
    build_dashboard(rows)
    print(f"{now.strftime('%H:%M')} | travel={travel} min | delay={delay} min | baseline={baseline} min")


if __name__ == "__main__":
    # Cloud mode: run once and exit (GitHub Actions handles the schedule)
    now = datetime.now()
    if now.weekday() >= 5 or not (START_HOUR <= now.hour < STOP_HOUR):
        print(f"{now.strftime('%H:%M')} -- outside window, skipping.")
        sys.exit(0)
    travel, delay, baseline = fetch_route()
    append_log(travel, delay, baseline)
    rows = read_log()
    build_dashboard(rows)
    print(f"{now.strftime('%H:%M')} | travel={travel} min | delay={delay} min | baseline={baseline} min")
