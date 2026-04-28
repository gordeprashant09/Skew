# NSE Options Skew Percentile Live Dashboard

Real-time pipeline that computes **IV skew residuals and percentile ranks** for NIFTY and SENSEX options, stores results in MongoDB, and generates auto-refreshing HTML dashboards every 30 seconds.

---

## Project Files

| File | Role |
|---|---|
| `skew_pct_live_NIFTY.py` | Live skew percentile engine for **NIFTY** — trains regression model, computes residuals, writes to MongoDB every 30s |
| `skew_pct_live_up.py` | Same engine for **SENSEX** |
| `plot_skew_pct_live_NIFTY_up_new.py` | HTML dashboard generator for **NIFTY** — reads MongoDB, writes static chart HTML every 30s |
| `plot_skew_pct_live_up_new.py` | Same dashboard generator for **SENSEX** |

---

## Architecture Overview

```
/mnt/Quant_Research/skews/1_moneyness_new/
   {date}_..._{dte}_...csv  (historical skew CSVs)
              │
              ▼
   skew_pct_live_NIFTY.py / skew_pct_live_up.py
   ┌──────────────────────────────────────────┐
   │  1. Load historical skew CSVs            │
   │  2. Filter to today's DTE                │
   │  3. Train LinearRegression:              │
   │       iv_atm → put_iv_raw_skew           │
   │       iv_atm → call_iv_raw_skew          │
   │  4. Every 30s:                           │
   │     - Fetch latest IV_ATM, SYN_FUT       │
   │       from MongoDB IV_DATA               │
   │     - Compute live skew & residual       │
   │     - Compute percentile rank            │
   │     - Insert into SKEW_DATA MongoDB      │
   └──────────────────────────────────────────┘
              │
              ▼  MongoDB: SKEW_DATA
              │  Skew_Collection_NIFTY / SENSEX
              │
              ▼
   plot_skew_pct_live_NIFTY_up_new.py / plot_skew_pct_live_up_new.py
   ┌──────────────────────────────────────────┐
   │  Every 30s:                              │
   │  - Query today's docs from SKEW_DATA     │
   │  - Serialize to JSON                     │
   │  - Write static HTML with Chart.js       │
   │    → daily alias file                    │
   │    → datewise archive file               │
   └──────────────────────────────────────────┘
              │
              ▼
   /mnt/novel_g/Skew/IV_New/Graph Real/SkewResidual/
   SkewResidual_NIFTY_daily.html
   SkewResidual_NIFTY_2026-04-28.html
   SkewResidual_SENSEX_daily.html
   SkewResidual_SENSEX_2026-04-28.html
```

---

## Pipeline Steps in Detail

### Step 1 — Load Historical Skew CSVs
Reads all CSV files from `skew_path`. Each filename encodes the DTE at position index `[8]` (e.g. `..._5_...csv` → DTE=5). Builds a dict `{filename: (dte, DataFrame)}`.

### Step 2 — DTE Filter
Fetches today's DTE from the live MongoDB collection (`IV_DATA`) using the latest document for the instrument. Filters historical CSVs to only those matching today's DTE, then concatenates the last **50 days** as the training dataset.

### Step 3 — Regression Model Training
Two separate `LinearRegression` models are trained on the historical data:

```
X = iv_atm  →  y = put_iv_raw_skew    (model_puts)
X = iv_atm  →  y = call_iv_raw_skew   (model_calls)
```

Residuals from the training fit are stored for percentile ranking.

### Step 4 — Live Loop (every 30 seconds, until 15:30 / 16:00)
Each iteration:

1. Fetches the latest document from `IV_DATA` (IV_ATM, SYN_FUT, put_skew_iv, call_skew_iv)
2. Computes **normalised live skew**:
   ```
   skew_put_live  = put_skew_iv_live  / iv_atm_live - 1
   skew_call_live = call_skew_iv_live / iv_atm_live - 1
   ```
3. Predicts model skew from current ATM IV:
   ```
   skew_put_hat  = model_puts.predict([[iv_atm_live]])
   skew_call_hat = model_calls.predict([[iv_atm_live]])
   ```
4. Computes **residuals**:
   ```
   resid_put  = skew_put_live  - skew_put_hat
   resid_call = skew_call_live - skew_call_hat
   ```
5. Computes **percentile rank** of each residual against the historical residual distribution (% of historical values ≤ current value)
6. Inserts a document into `SKEW_DATA.Skew_Collection_{instrument}`

### Step 5 — HTML Dashboard Generation
Every 30 seconds the plot scripts query today's documents from `SKEW_DATA` and generate a static HTML page with **3 Chart.js panels**:

| Chart | Series |
|---|---|
| Percentile Residual + SYN_FUT | `pct_res_put` (purple), `pct_res_call` (green), `SYN_FUT` (red, right axis) |
| Residual Curves | `resid_put` (purple), `resid_call` (green) |
| Live IV Curves | `otm_put_iv_live` (purple), `otm_call_iv_live` (green), `atm_iv_live` (red) |

The latest data point is highlighted with an **orange dot** on each series. Two files are written per run — a daily alias (overwritten each time) and a datewise archive.

---

## MongoDB Schema

**Source collection** — `IV_DATA.IV_Collection_{INSTRUMENT}`:

| Field | Description |
|---|---|
| `datetime` | Timestamp string |
| `dte` | Days to expiry |
| `IV_ATM` | ATM implied volatility |
| `SYN_FUT` | Synthetic futures price |
| `put_skew_iv` | OTM put IV |
| `call_skew_iv` | OTM call IV |
| `INSTRUMENT` | `NIFTY` / `SENSEX` |

**Output collection** — `SKEW_DATA.Skew_Collection_{INSTRUMENT}`:

| Field | Description |
|---|---|
| `datetime_latest` | Timestamp of this record |
| `date` | Date string `YYYY-MM-DD` |
| `SYN_FUT` | Synthetic futures price |
| `skew_put_live` | Normalised live put skew |
| `skew_call_live` | Normalised live call skew |
| `resid_put` | Put skew residual vs model |
| `resid_call` | Call skew residual vs model |
| `pct_res_put` | Percentile rank of put residual (0–100) |
| `pct_res_call` | Percentile rank of call residual (0–100) |
| `put_skew_iv_live` | Raw OTM put IV |
| `call_skew_iv_live` | Raw OTM call IV |
| `iv_atm_live` | Live ATM IV |
| `dte_today` | Today's DTE used for model |

---

## Output Files

```
/mnt/novel_g/Skew/IV_New/Graph Real/SkewResidual/
├── SkewResidual_NIFTY_daily.html          ← overwritten every 30s
├── SkewResidual_NIFTY_2026-04-28.html     ← datewise archive
├── SkewResidual_SENSEX_daily.html
└── SkewResidual_SENSEX_2026-04-28.html
```

---

## Usage

Run all four scripts in parallel (separate terminals or as background processes):

```bash
# Compute NIFTY skew percentiles → MongoDB
python skew_pct_live_NIFTY.py

# Compute SENSEX skew percentiles → MongoDB
python skew_pct_live_up.py

# Generate NIFTY HTML dashboard
python plot_skew_pct_live_NIFTY_up_new.py

# Generate SENSEX HTML dashboard
python plot_skew_pct_live_up_new.py
```

All scripts run continuously until **15:30** (compute scripts) / **18:30** (plot scripts) and then exit automatically.

---

## Configuration

| Parameter | Value |
|---|---|
| MongoDB URI | `mongodb://135.0.57.156:27017` |
| Skew CSV path | `/mnt/Quant_Research/skews/1_moneyness_new` |
| Output HTML path | `/mnt/novel_g/Skew/IV_New/Graph Real/SkewResidual` |
| Loop interval | 30 seconds |
| Rolling training window | Last 50 days matching today's DTE |
| Market hours exit | Compute: 15:30 IST / Plot: 18:30 IST |

---

## Prerequisites

```bash
pip install pymongo pandas numpy scikit-learn
```

- Python 3.9+
- MongoDB reachable at `135.0.57.156:27017`
- NAS mounts available: `/mnt/Quant_Research` and `/mnt/novel_g`
- Historical skew CSVs present in `skew_path` with DTE encoded in filename at index position 8
