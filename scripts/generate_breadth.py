"""Generate TradingView Pine Seeds EOD breadth CSVs for NSE indices & all stocks.

Fetches official NSE index constituents (niftyindices.com) and the full NSE
equity list (EQUITY_L.csv), downloads split-adjusted daily closes via yfinance,
computes the count of eligible stocks above 20/50/100/200 EMAs, and writes
TradingView Pine Seeds-compliant `symbol_info/<repo>.json` and `data/*.csv`.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("nse_breadth")

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SYMBOL_INFO_DIR = ROOT_DIR / "symbol_info"
CACHE_DIR = ROOT_DIR / "cache"
CONSTITUENT_CACHE_DIR = CACHE_DIR / "constituents"
PRICES_CACHE_FILE = CACHE_DIR / "nse_daily_closes.parquet"

EMA_LENGTHS = (20, 50, 100, 200)
DEFAULT_HISTORY_PERIOD = "3y"
MAX_OUTPUT_DAYS = 550  # ~2.2 years of trading days after 200 EMA warmup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

NIFTY_INDICES_BASE = "https://www.niftyindices.com/IndexConstituent/"
NSE_EQUITY_LIST_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"


@dataclass(frozen=True)
class IndexSpec:
    key: str
    description: str
    csv_filename: str | None  # None = All NSE equities


INDEX_SPECS: tuple[IndexSpec, ...] = (
    IndexSpec("NIFTY50", "Nifty 50", "ind_nifty50list.csv"),
    IndexSpec("NIFTY500", "Nifty 500", "ind_nifty500list.csv"),
    IndexSpec("NIFTY_TOTAL_MKT", "Nifty Total Market", "ind_niftytotalmarket_list.csv"),
    IndexSpec("ALL_NSE", "All NSE EQ Stocks", None),
    IndexSpec("NIFTY_MIDCAP150", "Nifty Midcap 150", "ind_niftymidcap150list.csv"),
    IndexSpec("NIFTY_SMALLCAP250", "Nifty Smallcap 250", "ind_niftysmallcap250list.csv"),
    IndexSpec("NIFTY_BANK", "Nifty Bank", "ind_niftybanklist.csv"),
    IndexSpec("NIFTY_PSUBANK", "Nifty PSU Bank", "ind_niftypsubanklist.csv"),
    IndexSpec("NIFTY_FIN", "Nifty Financial Services", "ind_niftyfinancelist.csv"),
    IndexSpec("NIFTY_IT", "Nifty IT", "ind_niftyitlist.csv"),
    IndexSpec("NIFTY_AUTO", "Nifty Auto", "ind_niftyautolist.csv"),
    IndexSpec("NIFTY_PHARMA", "Nifty Pharma", "ind_niftypharmalist.csv"),
    IndexSpec("NIFTY_REALTY", "Nifty Realty", "ind_niftyrealtylist.csv"),
    IndexSpec("NIFTY_METAL", "Nifty Metal", "ind_niftymetallist.csv"),
    IndexSpec("NIFTY_DEFENCE", "Nifty India Defence", "ind_niftyindiadefence_list.csv"),
    IndexSpec("NIFTY_ENERGY", "Nifty Energy", "ind_niftyenergylist.csv"),
    IndexSpec("NIFTY_INFRA", "Nifty Infrastructure", "ind_niftyinfralist.csv"),
    IndexSpec("NIFTY_FMCG", "Nifty FMCG", "ind_niftyfmcglist.csv"),
    IndexSpec("NIFTY_CPSE", "Nifty CPSE", "ind_niftycpselist.csv"),
)


def fetch_csv_with_cache(url: str, cache_path: Path, retries: int = 3) -> pd.DataFrame:
    """Download a CSV with retries and fall back to local cache on failure."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            df.to_csv(cache_path, index=False)
            return df
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            log.warning("Attempt %d failed for %s: %s", attempt, url, exc)
            time.sleep(1.5 * attempt)

    if cache_path.exists():
        log.warning("Using cached constituent file %s after download error", cache_path.name)
        return pd.read_csv(cache_path)
    raise RuntimeError(f"Failed to fetch {url} and no cache exists: {last_err}")


def load_universe_symbols(specs: list[IndexSpec], include_be: bool = False) -> dict[str, list[str]]:
    """Return mapping of index_key -> list of bare NSE ticker symbols."""
    universes: dict[str, list[str]] = {}
    for spec in specs:
        if spec.csv_filename is None:
            df = fetch_csv_with_cache(
                NSE_EQUITY_LIST_URL, CONSTITUENT_CACHE_DIR / "EQUITY_L.csv"
            )
            df.columns = [c.strip() for c in df.columns]
            allowed_series = {"EQ", "BE"} if include_be else {"EQ"}
            if "SERIES" in df.columns:
                df = df[df["SERIES"].astype(str).str.strip().isin(allowed_series)]
            col = "SYMBOL" if "SYMBOL" in df.columns else "Symbol"
        else:
            df = fetch_csv_with_cache(
                NIFTY_INDICES_BASE + spec.csv_filename,
                CONSTITUENT_CACHE_DIR / spec.csv_filename,
            )
            df.columns = [c.strip() for c in df.columns]
            col = "Symbol" if "Symbol" in df.columns else "SYMBOL"

        symbols = sorted(
            {
                s.strip().upper()
                for s in df[col].dropna().astype(str)
                if s.strip() and not s.strip().upper().startswith("DUMMY")
            }
        )
        universes[spec.key] = symbols
        log.info("Loaded %-16s : %d symbols", spec.key, len(symbols))
    return universes


def download_closes_yfinance(
    nse_symbols: list[str],
    period: str = DEFAULT_HISTORY_PERIOD,
    batch_size: int = 200,
) -> pd.DataFrame:
    """Download split-adjusted daily Close prices from Yahoo Finance in batches."""
    yf_tickers = [f"{sym}.NS" for sym in nse_symbols]
    frames: list[pd.DataFrame] = []

    total_batches = (len(yf_tickers) + batch_size - 1) // batch_size
    for idx in range(0, len(yf_tickers), batch_size):
        batch = yf_tickers[idx : idx + batch_size]
        batch_num = idx // batch_size + 1
        log.info("Downloading yfinance batch %d/%d (%d tickers)...", batch_num, total_batches, len(batch))
        df = yf.download(
            tickers=batch,
            period=period,
            interval="1d",
            auto_adjust=False,
            actions=False,
            threads=True,
            progress=False,
        )
        if df.empty:
            continue
        close = df["Close"] if isinstance(df.columns, pd.MultiIndex) else df[["Close"]].rename(
            columns={"Close": batch[0]}
        )
        # Strip ".NS" suffix cleanly
        close.columns = [str(c).removesuffix(".NS") for c in close.columns]
        frames.append(close)
        time.sleep(0.4)

    if not frames:
        raise RuntimeError("No price data returned from yfinance.")

    combined = pd.concat(frames, axis=1)
    combined = combined.loc[:, ~combined.columns.duplicated()]
    combined.index = pd.to_datetime(combined.index).tz_localize(None).normalize()
    combined = combined.sort_index()
    # Drop rows where almost no NSE stock traded (e.g., stray non-NSE holiday artifact)
    min_active = max(1, int(0.05 * combined.shape[1]))
    combined = combined[combined.notna().sum(axis=1) >= min_active]
    return combined


def load_or_update_prices(
    all_symbols: list[str],
    refresh_days: int = 10,
    force_full: bool = False,
) -> pd.DataFrame:
    """Use cached parquet prices when available and refresh recent days incrementally."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if force_full or not PRICES_CACHE_FILE.exists():
        log.info("Fetching full %s history for %d unique NSE symbols...", DEFAULT_HISTORY_PERIOD, len(all_symbols))
        prices = download_closes_yfinance(all_symbols, period=DEFAULT_HISTORY_PERIOD)
        prices.to_parquet(PRICES_CACHE_FILE)
        return prices

    cached = pd.read_parquet(PRICES_CACHE_FILE)
    cached.index = pd.to_datetime(cached.index).tz_localize(None).normalize()
    missing_syms = [s for s in all_symbols if s not in cached.columns]

    # Incremental update for existing symbols (only recent N days)
    recent_period = f"{max(5, refresh_days)}d"
    existing_syms = [s for s in all_symbols if s in cached.columns]
    if existing_syms:
        log.info("Refreshing last %s for %d cached symbols...", recent_period, len(existing_syms))
        recent_df = download_closes_yfinance(existing_syms, period=recent_period)
        cached = recent_df.combine_first(cached)

    if missing_syms:
        log.info("Fetching full history for %d newly added symbols...", len(missing_syms))
        missing_df = download_closes_yfinance(missing_syms, period=DEFAULT_HISTORY_PERIOD)
        cached = pd.concat([cached, missing_df], axis=1)
        cached = cached.loc[:, ~cached.columns.duplicated()]

    cached = cached.sort_index()
    # Keep last ~900 trading days (~3.5y) so cache doesn't grow unbounded
    if len(cached) > 900:
        cached = cached.iloc[-900:]
    cached.to_parquet(PRICES_CACHE_FILE)
    return cached


def compute_breadth_series(
    prices: pd.DataFrame,
    symbols: list[str],
    ema_lengths: tuple[int, ...] = EMA_LENGTHS,
    max_days: int = MAX_OUTPUT_DAYS,
) -> dict[int, pd.DataFrame]:
    """Compute daily count of stocks above each EMA and total eligible stocks."""
    present = [s for s in symbols if s in prices.columns]
    if not present:
        raise ValueError("None of the index symbols have price data.")

    sub = prices[present].astype(np.float64)
    results: dict[int, pd.DataFrame] = {}

    for ema_len in ema_lengths:
        ema_df = sub.ewm(span=ema_len, adjust=False, min_periods=ema_len).mean()
        eligible = sub.notna() & ema_df.notna()
        above = eligible & (sub > ema_df)

        total_count = eligible.sum(axis=1).astype(int)
        above_count = above.sum(axis=1).astype(int)

        out = pd.DataFrame({"above": above_count, "total": total_count}, index=sub.index)
        out = out[out["total"] > 0]
        if max_days and len(out) > max_days:
            out = out.iloc[-max_days:]
        results[ema_len] = out

    return results


def write_pine_seeds_files(
    specs: list[IndexSpec],
    universes: dict[str, list[str]],
    prices: pd.DataFrame,
    repo_name: str,
) -> None:
    """Write `data/*.csv` and `symbol_info/<repo_name>.json` per TradingView Pine Seeds rules."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SYMBOL_INFO_DIR.mkdir(parents=True, exist_ok=True)

    # Clear stale files inside symbol_info so only the active repo json exists
    for old_json in SYMBOL_INFO_DIR.glob("*.json"):
        old_json.unlink()

    symbol_names: list[str] = []
    descriptions: list[str] = []
    pricescales: list[int] = []

    for spec in specs:
        syms = universes.get(spec.key, [])
        if not syms:
            continue
        series_by_ema = compute_breadth_series(prices, syms)
        for ema_len, df in series_by_ema.items():
            tv_symbol = f"{spec.key}_EMA{ema_len}"
            csv_path = DATA_DIR / f"{tv_symbol}.csv"

            # Format: YYYYMMDDT,open,high,low,close,volume (no header, O=H=L=C=count, V=total)
            dates = df.index.strftime("%Y%m%dT")
            counts = df["above"].to_numpy()
            totals = df["total"].to_numpy()
            lines = [
                f"{d},{c},{c},{c},{c},{t}"
                for d, c, t in zip(dates, counts, totals, strict=True)
            ]
            csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

            symbol_names.append(tv_symbol)
            descriptions.append(f"{spec.description} Stocks Above {ema_len} EMA")
            pricescales.append(1)

        latest_ema50 = series_by_ema[50].iloc[-1]
        log.info(
            "Wrote %-16s CSVs | latest EMA50: %d / %d (%.1f%%)",
            spec.key,
            int(latest_ema50["above"]),
            int(latest_ema50["total"]),
            (latest_ema50["above"] / latest_ema50["total"]) * 100.0,
        )

    symbol_info = {
        "symbol": symbol_names,
        "description": descriptions,
        "pricescale": pricescales,
    }
    info_path = SYMBOL_INFO_DIR / f"{repo_name}.json"
    info_path.write_text(json.dumps(symbol_info, indent=2) + "\n", encoding="utf-8")
    log.info("Wrote %s with %d symbols.", info_path, len(symbol_names))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate NSE Market Breadth Pine Seeds data.")
    parser.add_argument(
        "--repo-name",
        default="seed_nse_breadth",
        help="Exact GitHub repository name for symbol_info/<repo_name>.json",
    )
    parser.add_argument(
        "--indices",
        nargs="*",
        default=None,
        help="Optional subset of index keys (e.g., NIFTY50 NIFTY_BANK) for quick testing.",
    )
    parser.add_argument(
        "--include-be",
        action="store_true",
        help="Include BE series stocks in ALL_NSE in addition to EQ series.",
    )
    parser.add_argument(
        "--force-full",
        action="store_true",
        help="Ignore parquet price cache and download full 3y history.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.indices:
        requested = {k.upper() for k in args.indices}
        specs = [s for s in INDEX_SPECS if s.key in requested]
        if not specs:
            raise SystemExit(f"No matching index keys found in {args.indices}")
    else:
        specs = list(INDEX_SPECS)

    universes = load_universe_symbols(specs, include_be=args.include_be)
    all_unique_symbols = sorted({sym for syms in universes.values() for sym in syms})
    log.info("Total unique NSE symbols across selected universes: %d", len(all_unique_symbols))

    prices = load_or_update_prices(all_unique_symbols, force_full=args.force_full)
    write_pine_seeds_files(specs, universes, prices, repo_name=args.repo_name)


if __name__ == "__main__":
    main()
