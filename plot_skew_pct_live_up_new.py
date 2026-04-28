from pymongo import MongoClient
from datetime import datetime, date
import os
import math
import json
import time
import sys

# ---------------- MongoDB connection setup ----------------
mongo_uri = "mongodb://135.0.57.156:27017"
instrument_name = "SENSEX"

client = MongoClient(mongo_uri)
db_skew = client["SKEW_DATA"]
collection_name_skew = f"Skew_Collection_{instrument_name}"
collection_skew = db_skew[collection_name_skew]

# ---------------- Output path ----------------
SHARED_DRIVE_PATH_SKEW = "/mnt/novel_g/Skew/IV_New/Graph Real/SkewResidual"


def _to_iso_datetime(val):
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, str):
        try:
            return datetime.fromisoformat(val).isoformat()
        except ValueError:
            try:
                return datetime.strptime(val, "%Y-%m-%d %H:%M:%S.%f").isoformat()
            except ValueError:
                try:
                    return datetime.strptime(val, "%Y-%m-%d %H:%M:%S").isoformat()
                except ValueError:
                    return None
    return None


def _num_or_none(v):
    if isinstance(v, (int, float)):
        try:
            if math.isnan(v):
                return None
        except TypeError:
            pass
        return float(v)
    return None


def get_skew_residual_data():
    today_str = date.today().strftime("%Y-%m-%d")
    # today_str = '2026-03-20'
    query = {"date": today_str}

    docs = list(collection_skew.find(
        query,
        {
            "_id": 0,
            "datetime_latest": 1,
            "pct_res_put": 1,
            "pct_res_call": 1,
            "SYN_FUT": 1,
            "resid_put": 1,
            "resid_call": 1,
            "put_skew_iv_live": 1,
            "call_skew_iv_live": 1,
            "iv_atm_live": 1
        }
    ))

    clean = []
    for e in docs:
        dt_iso = _to_iso_datetime(e.get("datetime_latest"))
        if dt_iso is None:
            continue

        pct_res_put = _num_or_none(e.get("pct_res_put"))
        pct_res_call = _num_or_none(e.get("pct_res_call"))
        syn_fut = _num_or_none(e.get("SYN_FUT"))

        if pct_res_put is None or pct_res_call is None or syn_fut is None:
            continue

        clean.append({
            "datetime_latest": dt_iso,
            "pct_res_put": pct_res_put,
            "pct_res_call": pct_res_call,
            "SYN_FUT": syn_fut,

            # Optional fields for added charts
            "resid_put": _num_or_none(e.get("resid_put")),
            "resid_call": _num_or_none(e.get("resid_call")),
            "put_iv_live": _num_or_none(e.get("put_skew_iv_live")),
            "call_iv_live": _num_or_none(e.get("call_skew_iv_live")),
            "atm_iv_live": _num_or_none(e.get("iv_atm_live")),
        })

    clean.sort(key=lambda x: x["datetime_latest"])
    return clean


def generate_static_skew_residual_html():
    today_date = date.today().strftime("%Y-%m-%d")
    # today_date = '2026-03-20'

    # ── Same dual-file pattern as NIFTY ──────────────────────────────────────
    html_file_name  = f"SkewResidual_{instrument_name}_daily.html"         # always-overwritten daily alias
    html_file_path  = os.path.join(SHARED_DRIVE_PATH_SKEW, html_file_name)

    html_file_name2 = f"SkewResidual_{instrument_name}_{today_date}.html"  # datewise file
    html_file_path2 = os.path.join(SHARED_DRIVE_PATH_SKEW, html_file_name2)

    data = get_skew_residual_data()
    json_data = json.dumps(data)

    html_content = f"""
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{instrument_name} Residual / Skew / IV Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns"></script>
  <style>
    html, body {{
      margin: 0;
      padding: 0;
      width: 100%;
      background: #1e1e1e;
      color: #f5f5f5;
      font-family: Arial, sans-serif;
    }}

    .page {{
      width: 100vw;
      padding: 8px 12px 20px 12px;
      box-sizing: border-box;
      background: #1e1e1e;
    }}

    h1 {{
      margin: 6px 0 10px 0;
      font-size: 24px;
      color: #ffffff;
    }}

    .chart-block {{
      width: 100%;
      margin-bottom: 18px;
    }}

    .chart-title {{
      font-size: 16px;
      font-weight: bold;
      margin: 0 0 6px 0;
      color: #ffffff;
    }}

    .canvas-wrap {{
      width: 100%;
      height: 80vh;
      min-height: 700px;
      background: #1e1e1e;
      border: 1px solid #2a2a2a;
      border-radius: 6px;
      padding: 6px;
      box-sizing: border-box;
    }}
    canvas {{
      display: block;
      width: 100% !important;
      height: 100% !important;
      background: #000000;
    }}
  </style>
</head>
<body>
  <div class="page">
    <h1>{instrument_name}: Residual / Skew / IV</h1>

    <div class="chart-block">
      <div class="chart-title">Percentile Residual + SYN_FUT</div>
      <div class="canvas-wrap">
        <canvas id="chartPctRes"></canvas>
      </div>
    </div>

    <div class="chart-block">
      <div class="chart-title">Residual Curves</div>
      <div class="canvas-wrap">
        <canvas id="chartResid"></canvas>
      </div>
    </div>

    <div class="chart-block">
      <div class="chart-title">Live IV Curves</div>
      <div class="canvas-wrap">
        <canvas id="chartIV"></canvas>
      </div>
    </div>
  </div>

  <script>
    const series = {json_data};

    function pointStyle(lastIdx, baseColor) {{
      return {{
        pointRadius: ctx => ctx.dataIndex === lastIdx ? 5 : 1.5,
        pointBackgroundColor: ctx => ctx.dataIndex === lastIdx ? "orange" : baseColor,
        pointHoverRadius: 6
      }};
    }}

    function commonTimeScale() {{
      return {{
        type: "time",
        time: {{
          unit: "minute",
          displayFormats: {{
            minute: "HH:mm"
          }}
        }},
        ticks: {{
          color: "#d0d0d0",
          maxRotation: 0,
          autoSkip: true
        }},
        grid: {{
          color: "#222222"
        }},
        title: {{
          display: true,
          text: "Time",
          color: "#f0f0f0"
        }}
      }};
    }}

    function commonOptions() {{
      return {{
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: {{
          mode: "index",
          intersect: false
        }},
        plugins: {{
          legend: {{
            display: true,
            labels: {{
              color: "#f5f5f5"
            }}
          }},
          tooltip: {{
            titleColor: "#ffffff",
            bodyColor: "#ffffff",
            backgroundColor: "rgba(20,20,20,0.95)",
            borderColor: "#444",
            borderWidth: 1
          }}
        }},
        elements: {{
          line: {{
            tension: 0
          }}
        }}
      }};
    }}

    function createPctResChart(canvasId, data, label) {{
      if (!data || data.length === 0) {{
        console.warn("No data available for " + label);
        return;
      }}

      const ctx = document.getElementById(canvasId).getContext("2d");

      const labels = data.map(item => new Date(item.datetime_latest));
      const putValues = data.map(item => item.pct_res_put);
      const callValues = data.map(item => item.pct_res_call);
      const synFutValues = data.map(item => item.SYN_FUT);
      const lastIdx = data.length - 1;

      new Chart(ctx, {{
        type: "line",
        data: {{
          labels: labels,
          datasets: [
            {{
              label: label + " pct_res_put",
              data: putValues,
              borderColor: "#bb33ff",
              borderWidth: 2,
              fill: false,
              yAxisID: "y",
              spanGaps: false,
              ...pointStyle(lastIdx, "#bb33ff")
            }},
            {{
              label: label + " pct_res_call",
              data: callValues,
              borderColor: "#00ff66",
              borderWidth: 2,
              fill: false,
              yAxisID: "y",
              spanGaps: false,
              ...pointStyle(lastIdx, "#00ff66")
            }},
            {{
              label: label + " SYN_FUT",
              data: synFutValues,
              borderColor: "red",
              borderWidth: 2,
              fill: false,
              yAxisID: "y1",
              spanGaps: false,
              ...pointStyle(lastIdx, "red")
            }}
          ]
        }},
        options: {{
          ...commonOptions(),
          scales: {{
            x: commonTimeScale(),
            y: {{
              type: "linear",
              position: "left",
              ticks: {{
                color: "#d0d0d0"
              }},
              grid: {{
                color: "#222222"
              }},
              title: {{
                display: true,
                text: "Percentile Residual (Put / Call)",
                color: "#f0f0f0"
              }}
            }},
            y1: {{
              type: "linear",
              position: "right",
              ticks: {{
                color: "#d0d0d0"
              }},
              title: {{
                display: true,
                text: "SYN_FUT",
                color: "#f0f0f0"
              }},
              grid: {{
                drawOnChartArea: false,
                color: "#222222"
              }}
            }}
          }}
        }}
      }});
    }}

    function createResidChart(canvasId, data, label) {{
      if (!data || data.length === 0) {{
        console.warn("No residual data available for " + label);
        return;
      }}

      const ctx = document.getElementById(canvasId).getContext("2d");

      const labels = data.map(item => new Date(item.datetime_latest));
      const putValues = data.map(item => item.resid_put);
      const callValues = data.map(item => item.resid_call);
      const lastIdx = data.length - 1;

      new Chart(ctx, {{
        type: "line",
        data: {{
          labels: labels,
          datasets: [
            {{
              label: label + " resid_put",
              data: putValues,
              borderColor: "#bb33ff",
              borderWidth: 2,
              fill: false,
              spanGaps: false,
              ...pointStyle(lastIdx, "#bb33ff")
            }},
            {{
              label: label + " resid_call",
              data: callValues,
              borderColor: "#00ff66",
              borderWidth: 2,
              fill: false,
              spanGaps: false,
              ...pointStyle(lastIdx, "#00ff66")
            }}
          ]
        }},
        options: {{
          ...commonOptions(),
          scales: {{
            x: commonTimeScale(),
            y: {{
              type: "linear",
              position: "left",
              ticks: {{
                color: "#d0d0d0"
              }},
              grid: {{
                color: "#222222"
              }},
              title: {{
                display: true,
                text: "Residual (Put / Call)",
                color: "#f0f0f0"
              }}
            }}
          }}
        }}
      }});
    }}

    function createIVChart(canvasId, data, label) {{
      if (!data || data.length === 0) {{
        console.warn("No IV data available for " + label);
        return;
      }}

      const ctx = document.getElementById(canvasId).getContext("2d");

      const labels = data.map(item => new Date(item.datetime_latest));
      const putIV = data.map(item => item.put_iv_live);
      const callIV = data.map(item => item.call_iv_live);
      const atmIV = data.map(item => item.atm_iv_live);
      const lastIdx = data.length - 1;

      new Chart(ctx, {{
        type: "line",
        data: {{
          labels: labels,
          datasets: [
            {{
              label: label + " otm_put_iv_live",
              data: putIV,
              borderColor: "#bb33ff",
              borderWidth: 2,
              fill: false,
              spanGaps: false,
              ...pointStyle(lastIdx, "#bb33ff")
            }},
            {{
              label: label + " otm_call_iv_live",
              data: callIV,
              borderColor: "#00ff66",
              borderWidth: 2,
              fill: false,
              spanGaps: false,
              ...pointStyle(lastIdx, "#00ff66")
            }},
            {{
              label: label + " atm_iv_live",
              data: atmIV,
              borderColor: "red",
              borderWidth: 2,
              fill: false,
              spanGaps: false,
              ...pointStyle(lastIdx, "red")
            }}
          ]
        }},
        options: {{
          ...commonOptions(),
          scales: {{
            x: commonTimeScale(),
            y: {{
              type: "linear",
              position: "left",
              ticks: {{
                color: "#d0d0d0"
              }},
              grid: {{
                color: "#222222"
              }},
              title: {{
                display: true,
                text: "Live IV",
                color: "#f0f0f0"
              }}
            }}
          }}
        }}
      }});
    }}

    createPctResChart("chartPctRes", series, "{instrument_name}");
    createResidChart("chartResid", series, "{instrument_name}");
    createIVChart("chartIV", series, "{instrument_name}");
  </script>
</body>
</html>
"""

    # ── Write daily alias first (same as NIFTY) ───────────────────────────────
    with open(html_file_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"✅ Generated: {html_file_path}")

    # ── Write datewise file second (same as NIFTY) ────────────────────────────
    with open(html_file_path2, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"✅ Generated: {html_file_path2}")


def run_generator_every_30_seconds():
    while True:
        now = time.localtime()
        if now.tm_hour > 18 or (now.tm_hour == 18 and now.tm_min >= 30):
            print("Good Bye!")
            sys.exit(0)

        generate_static_skew_residual_html()
        time.sleep(30)


if __name__ == "__main__":
    if not os.path.exists(SHARED_DRIVE_PATH_SKEW):
        os.makedirs(SHARED_DRIVE_PATH_SKEW)

    print("Starting skew residual static HTML generator...")
    run_generator_every_30_seconds()
