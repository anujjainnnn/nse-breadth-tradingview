"""Interactive NSE Market Breadth Dashboard (All NSE, Total Market, Nifty 500 & Thematic)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_breadth as gb  # noqa: E402

UNIVERSES: dict[str, str] = {
    "Nifty 50": "NIFTY50",
    "Nifty 500": "NIFTY500",
    "Nifty Total Market": "NIFTY_TOTAL_MKT",
    "All NSE Stocks (EQ)": "ALL_NSE",
    "Nifty Midcap 150": "NIFTY_MIDCAP150",
    "Nifty Smallcap 250": "NIFTY_SMALLCAP250",
    "Nifty Bank": "NIFTY_BANK",
    "Nifty PSU Bank": "NIFTY_PSUBANK",
    "Nifty Financial Services": "NIFTY_FIN",
    "Nifty IT": "NIFTY_IT",
    "Nifty Auto": "NIFTY_AUTO",
    "Nifty Pharma": "NIFTY_PHARMA",
    "Nifty Realty": "NIFTY_REALTY",
    "Nifty Metal": "NIFTY_METAL",
    "Nifty India Defence": "NIFTY_DEFENCE",
    "Nifty Energy": "NIFTY_ENERGY",
    "Nifty Infrastructure": "NIFTY_INFRA",
    "Nifty FMCG": "NIFTY_FMCG",
    "Nifty CPSE": "NIFTY_CPSE",
}

SPEC_BY_KEY = {spec.key: spec for spec in gb.INDEX_SPECS}

EMA_CONFIG: tuple[tuple[int, str], ...] = (
    (20, "#2962FF"),
    (50, "#00A854"),
    (100, "#F59E0B"),
    (200, "#E11D48"),
)


@st.cache_data(ttl=300)
def load_universe_breadth_eod(prefix: str) -> dict[int, pd.DataFrame]:
    """Load precomputed EOD EMA breadth CSVs for a given universe prefix."""
    out: dict[int, pd.DataFrame] = {}
    for ema_len, _ in EMA_CONFIG:
        csv_path = DATA_DIR / f"{prefix}_EMA{ema_len}.csv"
        if not csv_path.exists():
            continue
        df = pd.read_csv(
            csv_path,
            header=None,
            names=["date", "open", "high", "low", "close", "total"],
        )
        df["date"] = pd.to_datetime(df["date"].str.rstrip("T"), format="%Y%m%d")
        df["count"] = df["close"].astype(int)
        df["total"] = df["total"].astype(int)
        df["pct"] = (df["count"] / df["total"]) * 100.0
        out[ema_len] = df.set_index("date")
    return out


@st.cache_data(ttl=300, show_spinner=False)
def fetch_live_intraday_breadth(prefix: str, interval: str) -> dict[int, pd.DataFrame]:
    """Fetch near-real-time breadth from Yahoo Finance for the selected universe."""
    spec = SPEC_BY_KEY[prefix]
    universes = gb.load_universe_symbols([spec])
    syms = universes[prefix]
    yf_tickers = [f"{s}.NS" for s in syms]

    period = "2y" if interval == "1d" else ("60d" if interval == "1h" else "30d")
    batch_size = 200
    frames: list[pd.DataFrame] = []

    for idx in range(0, len(yf_tickers), batch_size):
        batch = yf_tickers[idx : idx + batch_size]
        df = yf.download(
            tickers=batch,
            period=period,
            interval=interval,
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
        close.columns = [str(c).removesuffix(".NS") for c in close.columns]
        frames.append(close)

    if not frames:
        return {}

    prices = pd.concat(frames, axis=1)
    prices = prices.loc[:, ~prices.columns.duplicated()].sort_index()
    if getattr(prices.index, "tz", None) is not None:
        prices.index = prices.index.tz_convert("Asia/Kolkata").tz_localize(None)

    min_active = max(1, int(0.05 * prices.shape[1]))
    prices = prices[prices.notna().sum(axis=1) >= min_active].astype(np.float64)

    out: dict[int, pd.DataFrame] = {}
    for ema_len, _ in EMA_CONFIG:
        ema_df = prices.ewm(span=ema_len, adjust=False, min_periods=ema_len).mean()
        eligible = prices.notna() & ema_df.notna()
        above = eligible & (prices > ema_df)
        total = eligible.sum(axis=1).astype(int)
        count = above.sum(axis=1).astype(int)
        res = pd.DataFrame({"count": count, "total": total}, index=prices.index)
        res = res[res["total"] > 0]
        res["pct"] = (res["count"] / res["total"]) * 100.0
        out[ema_len] = res
    return out


def render_kpi_grid(data: dict[int, pd.DataFrame]) -> str:
    """Render a responsive auto-fit grid of white KPI cards."""
    cards: list[str] = []
    for ema_len, color in EMA_CONFIG:
        df = data.get(ema_len)
        if df is None or df.empty:
            continue
        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest
        delta_cnt = int(latest["count"] - prev["count"])
        delta_color = "#16A34A" if delta_cnt >= 0 else "#DC2626"
        delta_bg = "#DCFCE7" if delta_cnt >= 0 else "#FEE2E2"
        arrow = "▲" if delta_cnt >= 0 else "▼"

        cards.append(
            f'<div style="background:#FFFFFF;border:1px solid #E2E8F0;border-top:3px solid {color};'
            'border-radius:10px;padding:12px 14px;box-shadow:0 1px 2px rgba(15,23,42,0.04);">'
            f'<div style="font-size:12px;font-weight:600;color:#64748B;margin-bottom:4px;">Above {ema_len} EMA</div>'
            f'<div style="font-size:22px;font-weight:700;color:#0F172A;line-height:1.2;">{latest["pct"]:.1f}%</div>'
            f'<div style="font-size:13px;font-weight:600;color:#334155;margin-top:3px;">'
            f'{int(latest["count"])} / {int(latest["total"])} stocks</div>'
            f'<div style="display:inline-block;margin-top:6px;padding:2px 8px;border-radius:999px;'
            f'font-size:11px;font-weight:600;background:{delta_bg};color:{delta_color};">'
            f'{arrow} {delta_cnt:+d} vs prev bar</div>'
            "</div>"
        )

    return (
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));'
        'gap:12px;margin:8px 0 14px 0;">' + "".join(cards) + "</div>"
    )


def render_chart_section(
    selected_name: str,
    prefix: str,
    mode: str,
    selected_emas: list[int],
    lookback_bars: int,
    live_mode: bool,
    live_interval: str,
) -> None:
    """Render KPI cards and interactive chart (supports optional live auto-refresh)."""
    if live_mode:
        with st.spinner(f"Fetching live {live_interval} data for {selected_name}..."):
            data = fetch_live_intraday_breadth(prefix, live_interval)
        source_label = f"Live Yahoo Finance ({live_interval})"
    else:
        data = load_universe_breadth_eod(prefix)
        source_label = "Auto-updated EOD/Intraday Snapshot"

    if not data:
        st.warning(f"No data available for {selected_name} on this timeframe yet.")
        return

    latest_ts = max(df.index.max() for df in data.values() if not df.empty)
    ts_fmt = "%d %b %Y %H:%M" if (live_mode and live_interval != "1d") else "%d %b %Y"
    st.caption(f"{selected_name} • {source_label} • Latest bar: {latest_ts.strftime(ts_fmt)}")

    st.markdown(render_kpi_grid(data), unsafe_allow_html=True)

    fig = go.Figure()
    is_pct = mode == "Percentage (%)"
    y_col = "pct" if is_pct else "count"
    hover_dt = "%d %b %Y %H:%M" if (live_mode and live_interval != "1d") else "%d %b %Y"

    for ema_len, color in EMA_CONFIG:
        if ema_len not in selected_emas or ema_len not in data:
            continue
        df = data[ema_len].tail(lookback_bars)
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=df[y_col],
                mode="lines",
                name=f"Above {ema_len} EMA",
                line={"color": color, "width": 2},
                customdata=df[["count", "total", "pct"]],
                hovertemplate=(
                    f"<b>{ema_len} EMA</b><br>"
                    f"Time: %{{x|{hover_dt}}}<br>"
                    "Count: %{customdata[0]} / %{customdata[1]}<br>"
                    "Breadth: %{customdata[2]:.1f}%<extra></extra>"
                ),
            )
        )

    if is_pct:
        for level, dash_col in [
            (80, "rgba(220,38,38,0.45)"),
            (50, "rgba(100,116,139,0.4)"),
            (20, "rgba(22,163,74,0.45)"),
        ]:
            fig.add_hline(y=level, line_dash="dash", line_color=dash_col)

    fig.update_layout(
        template="plotly_white",
        autosize=True,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"color": "#0F172A", "size": 12},
        title={"text": f"{selected_name} — {mode}", "font": {"size": 15, "color": "#0F172A"}},
        yaxis_title="Stocks (%)" if is_pct else "Number of Stocks",
        xaxis={"gridcolor": "#F1F5F9", "showline": True, "linecolor": "#E2E8F0"},
        yaxis={"gridcolor": "#F1F5F9", "showline": True, "linecolor": "#E2E8F0"},
        hovermode="x unified",
        height=460,
        margin={"l": 45, "r": 16, "t": 45, "b": 35},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    st.plotly_chart(fig, use_container_width=True)


def main() -> None:
    st.set_page_config(
        page_title="NSE Market Breadth (EMA)",
        layout="wide",
        initial_sidebar_state="auto",
    )

    st.markdown(
        """
        <style>
        .stApp { background-color: #FFFFFF; color: #0F172A; }
        .block-container {
            padding-top: 1.25rem;
            padding-bottom: 1.25rem;
            padding-left: 1.5rem;
            padding-right: 1.5rem;
            max-width: 100%;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        '<h2 style="margin:0 0 2px 0;color:#0F172A;font-size:22px;">NSE Market Breadth — Stocks Above Major EMAs</h2>',
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.header("Controls")
        selected_name = st.selectbox("Index / Universe", list(UNIVERSES.keys()), index=3)
        mode = st.radio("Display Mode", ["Percentage (%)", "Count (No. of Stocks)"], index=0)
        selected_emas = st.multiselect(
            "Visible EMAs",
            [20, 50, 100, 200],
            default=[20, 50, 100, 200],
        )
        lookback_bars = st.slider("History (Bars)", min_value=60, max_value=550, value=250, step=10)

        st.divider()
        live_mode = st.toggle("Live Intraday Mode (Auto-Refresh)", value=False)
        live_interval = "1d"
        auto_refresh = False
        if live_mode:
            tf_map = {
                "Daily EMAs (Live Today)": "1d",
                "1-Hour Intraday EMAs": "1h",
                "15-Min Intraday EMAs": "15m",
            }
            tf_label = st.selectbox("Intraday Timeframe", list(tf_map.keys()), index=0)
            live_interval = tf_map[tf_label]
            auto_refresh = st.checkbox("Auto-refresh every 5 min", value=True)
            if selected_name in ("All NSE Stocks (EQ)", "Nifty Total Market", "Nifty 500"):
                st.caption("Large universes take ~15–60s to fetch live from Yahoo Finance.")

        with st.expander("Manual Full Rebuild"):
            if st.button("Refresh All Saved CSVs", use_container_width=True):
                with st.spinner("Downloading latest NSE prices & rebuilding CSVs..."):
                    res = subprocess.run(
                        [sys.executable, str(ROOT / "scripts" / "generate_breadth.py")],
                        capture_output=True,
                        text=True,
                    )
                if res.returncode == 0:
                    st.cache_data.clear()
                    st.success("Data refreshed!")
                    st.rerun()
                else:
                    st.error(res.stderr or "Refresh failed.")

    prefix = UNIVERSES[selected_name]

    if live_mode and auto_refresh:
        @st.fragment(run_every=300)
        def _live_fragment() -> None:
            render_chart_section(selected_name, prefix, mode, selected_emas, lookback_bars, True, live_interval)

        _live_fragment()
    else:
        render_chart_section(selected_name, prefix, mode, selected_emas, lookback_bars, live_mode, live_interval)


if __name__ == "__main__":
    main()
