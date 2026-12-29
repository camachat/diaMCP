from typing import Annotated, Literal

import yfinance as yf
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from tools.base import WEB, tool

SUMMARY_FIELDS = [
    ("longName", "Name"),
    ("quoteType", "Type"),
    ("exchange", "Exchange"),
    ("currency", "Currency"),
    ("regularMarketPrice", "Price"),
    ("regularMarketChangePercent", "Change %"),
    ("regularMarketPreviousClose", "Previous close"),
    ("regularMarketDayLow", "Day low"),
    ("regularMarketDayHigh", "Day high"),
    ("regularMarketVolume", "Volume"),
    ("fiftyTwoWeekLow", "52w low"),
    ("fiftyTwoWeekHigh", "52w high"),
    ("marketCap", "Market cap"),
    ("trailingPE", "Trailing P/E"),
    ("forwardPE", "Forward P/E"),
    ("dividendYield", "Dividend yield %"),
    ("sector", "Sector"),
    ("industry", "Industry"),
]


def _format(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return f"{value:,.2f}" if isinstance(value, float) else f"{value:,}"


@tool(
    name="stock_quote",
    description="Get a stock, ETF, index, crypto or currency quote with recent price history from Yahoo Finance.",
    annotations=WEB,
)
def stock_quote(
    symbol: Annotated[str, Field(description="Ticker symbol (e.g., AAPL, SPY, ^GSPC, BTC-USD, EURUSD=X)")],
    period: Annotated[
        Literal["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"],
        Field(description="History period"),
    ] = "5d",
    interval: Annotated[
        Literal["1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo"],
        Field(description="History bar interval (intraday intervals only for short periods)"),
    ] = "1d",
) -> str:
    symbol = symbol.strip().upper()
    ticker = yf.Ticker(symbol)
    try:
        info = ticker.info
        history = ticker.history(period=period, interval=interval).dropna(subset=["Close"])
    except Exception as e:
        raise ToolError(f"Yahoo Finance request for {symbol} failed: {e}") from e

    if history.empty and info.get("regularMarketPrice") is None:
        raise ToolError(f"No data found for symbol '{symbol}'")

    lines = [f"# {symbol}", ""]
    for key, label in SUMMARY_FIELDS:
        value = info.get(key)
        if value is not None:
            lines.append(f"- **{label}:** {_format(value)}")

    if not history.empty:
        lines += ["", f"## History ({period}, {interval})", "", "| Date | Open | High | Low | Close | Volume |", "|---|---|---|---|---|---|"]
        for ts, row in history.iterrows():
            lines.append(
                f"| {ts.isoformat()} | {row['Open']:,.2f} | {row['High']:,.2f} | {row['Low']:,.2f} | {row['Close']:,.2f} | {int(row['Volume']):,} |"
            )
    return "\n".join(lines)
