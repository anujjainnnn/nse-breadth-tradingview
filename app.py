"""Interactive local NSE Market Breadth Dashboard (All NSE, Total Market, Nifty 500 & Thematic)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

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

EMA_CONFIG: tuple[tuple[int, str], ...] = (
    (20, "#2962FF"),
    (50, "#00C853"),
    (100, "#FF9800"),
    (200, "#E91E63"),
)


@st.cache_data(ttl=300)
def load_universe_breadth(prefix: str) -> dict[int, pd.DataFrame]:
    """Load all 4 EMA breadth CSVs for a given universe prefix."""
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


def main() -> None:
    st.set_page_config(page_title="NSE Market Breadth (EMA)", layout="wide")
    st.title("NSE Market Breadth — Stocks Above Major EMAs")

    with st.sidebar:
        st.header("Controls")
        selected_name = st.selectbox("Index / Universe", list(UNIVERSES.keys()), index=3)
        mode = st.radio("Display Mode", ["Percentage (%)", "Count (No. of Stocks)"], index=0)
        selected_emas = st.multiselect(
            "Visible EMAs",
            [20, 50, 100, 200],
            default=[20, 50, 100, 200],
        )
        lookback_days = st.slider("History (Trading Days)", min_value=60, max_value=550, value=250, step=10)

        if st.button("Refresh Latest NSE Data", use_container_width=True):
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
    data = load_universe_breadth(prefix)
    if not data:
        st.warning(f"No CSV data found for {selected_name}. Click 'Refresh Latest NSE Data' in the sidebar.")
        return

    # KPI Cards
    cols = st.columns(4)
    for col, (ema_len, _) in zip(cols, EMA_CONFIG):
        df = data.get(ema_len)
        if df is not None and not df.empty:
            latest = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else latest
            delta_cnt = int(latest["count"] - prev["count"])
            col.metric(
                label=f"Above {ema_len} EMA",
                value=f"{int(latest['count'])} / {int(latest['total'])} ({latest['pct']:.1f}%)",
                delta=f"{delta_cnt:+d} vs prev day",
            )

    # Interactive Chart
    fig = go.Figure()
    is_pct = mode == "Percentage (%)"
    y_col = "pct" if is_pct else "count"

    for ema_len, color in EMA_CONFIG:
        if ema_len not in selected_emas or ema_len not in data:
            continue
        df = data[ema_len].tail(lookback_days)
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
                    "Date: %{x|%d %b %Y}<br>"
                    "Count: %{customdata[0]} / %{customdata[1]}<br>"
                    "Breadth: %{customdata[2]:.1f}%<extra></extra>"
                ),
            )
        )

    if is_pct:
        for level, dash_col in [(80, "rgba(255,82,82,0.5)"), (50, "rgba(180,180,180,0.4)"), (20, "rgba(0,200,83,0.5)")]:
            fig.add_hline(y=level, line_dash="dash", line_color=dash_col)

    fig.update_layout(
        template="plotly_dark",
        title=f"{selected_name} — Stocks Above Major EMAs ({mode})",
        yaxis_title="Stocks (%)" if is_pct else "Number of Stocks",
        hovermode="x unified",
        height=560,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    st.plotly_chart(fig, use_container_width=True)


if __name__ == "__main__":
    main()
