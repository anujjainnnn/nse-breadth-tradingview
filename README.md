# NSE Market Breadth Indicators for TradingView (Hybrid Setup)

Track the **number (and %) of Indian NSE stocks above 20, 50, 100, and 200 EMAs** across:
- **Nifty 50**, **Nifty 500**, **Nifty Total Market (750+)**, **Midcap 150**, **Smallcap 250**, and **All NSE Stocks (~2,400+)**
- **Major Thematic & Sector Indices**: Bank, PSU Bank, Financial Services, IT, Auto, Pharma, Realty, Metal, India Defence, Energy, Infrastructure, FMCG, and CPSE.

---

## Why Hybrid? (TradingView Platform Rules)
TradingView caps every Pine Script at **40 `request.security()` calls** per indicator and blocks direct external HTTP API calls. This project gives you **both** pieces so you get maximum coverage without workarounds breaking:

1. **Live Intraday (Pure Pine Script — No Setup Needed):**
   - File: `pinescript/NSE_Breadth_Intraday_Thematic.pine`
   - Uses TradingView's live `NSE:` feed on **1m / 5m / 15m / 1H / 4H / 1D**.
   - Covers all **≤ 40 stock indices** (Bank, PSU Bank, Fin Service, IT, Auto, Pharma, Realty, Metal, Defence, Energy, Infra, FMCG, CPSE), **Nifty 50 (Top 40)**, and a **Custom Watchlist**.

2. **Daily EOD for Full Market & 500/750/2400+ Universes (TradingView Pine Seeds):**
   - Files: `scripts/generate_breadth.py` + `.github/workflows/update_breadth.yml` + `pinescript/NSE_Breadth_EOD_All_Indices.pine`
   - Automatically downloads official NSE constituent lists (`niftyindices.com` + `EQUITY_L.csv`), computes exact `20 / 50 / 100 / 200 EMA` counts, and publishes **Pine Seeds** CSVs (`data/*.csv` + `symbol_info/<repo>.json`) so TradingView plots **Nifty 50 (all 50), Nifty 500, Nifty Total Market, All NSE Stocks, and every Thematic index** with a single dropdown.

---

## Quick Start 1: Live Intraday Thematic Indicator (30 Seconds)
1. Open TradingView -> **Pine Editor**.
2. Paste the contents of `pinescript/NSE_Breadth_Intraday_Thematic.pine`.
3. Click **Save** -> **Add to chart**.
4. Open indicator settings to switch between **Nifty Bank, IT, Auto, Pharma, Realty, Metal, Defence, Energy, Infra, PSU Bank, Nifty 50 (Top 40), or Custom Watchlist**, and toggle between **Count** and **Percentage (%)**.

---

## Quick Start 2: Full Market & Nifty 500 / Total Market / All NSE (Daily EOD)

### Step A — Create a Pine Seeds GitHub Repository
1. Create a **public GitHub repository** whose name starts with `seed_` (for example: `seed_nse_breadth`).
2. Push this entire folder (`nse-breadth-tradingview/`) to that repository.
3. Connect the repository to TradingView Pine Seeds (see [TradingView Pine Seeds docs](https://github.com/tradingview-pine-seeds/docs) — your repo requires `symbol_info/<exact_repo_name>.json` and `data/*.csv`, which this project generates automatically).

### Step B — Generate Initial Data & Enable Daily Auto-Updates
- **Run automatically on GitHub:** Go to your repo's **Actions** tab -> **Update NSE Breadth Pine Seeds** -> **Run workflow**.
  - It runs automatically **Mon–Fri at 16:45 IST** (`11:15 UTC`), generating `symbol_info/<your_repo_name>.json` and `data/*.csv` and committing them back to the repo.
- **Or run locally first:**
  ```bash
  pip install -r requirements.txt
  python scripts/generate_breadth.py --repo-name seed_nse_breadth
  ```

### Step C — Add the EOD Pine Script to TradingView
1. Open TradingView -> **Pine Editor** -> paste `pinescript/NSE_Breadth_EOD_All_Indices.pine`.
2. Click **Add to chart** on a **Daily (`1D`)** chart (such as `NSE:NIFTY`).
3. In indicator settings, set **GitHub Pine Seeds Source Name** to your exact GitHub repository name (e.g., `seed_nse_breadth`), then switch between **Nifty 50, Nifty 500, Nifty Total Market, All NSE Stocks, and Thematic Indices**.
