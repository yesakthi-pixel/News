import streamlit as st
import pandas as pd
import numpy as np
import requests
import yfinance as yf
import feedparser
import re
import time
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

IST = ZoneInfo("Asia/Kolkata")
NSE_HOME = "https://www.nseindia.com"
NSE_MASTER = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_ANNOUNCEMENTS = "https://www.nseindia.com/api/corporate-announcements"

st.set_page_config(page_title="NSE V3.0 News Intelligence", page_icon="📰", layout="wide")
st.title("📰 NSE V3.0 — All Stock News Intelligence")
st.caption("News only | All NSE equity symbols | Tamil + English summaries | Today + previous day")
st.warning(
    "Data note: NSE public endpoints and free news feeds can be delayed, rate-limited, or unavailable. "
    "This app is not an official real-time alert service. Always open the original filing before acting."
)

POSITIVE = [
    "order win", "received order", "new order", "work order", "contract", "purchase order",
    "agreement", "partnership", "approval", "commissioned", "capacity expansion", "expansion",
    "acquisition", "acquires", "profit rises", "profit increased", "revenue rises", "record revenue",
    "dividend", "buyback", "promoter buying", "fund infusion", "investment", "joint venture",
    "production starts", "commercial production", "license", "licence", "award"
]
NEGATIVE = [
    "default", "fraud", " sebi penalty", "penalty", "fine", "notice", "insolvency",
    "bankruptcy", "resignation", "resigns", "loss widens", "profit falls", "revenue falls",
    "decline", "downgrade", "fire", "accident", "shutdown", "suspension", "winding up",
    "investigation", "raid", "litigation", "court rejects", "order cancelled", "cancellation"
]
CATEGORY_RULES = {
    "New Order / Contract": ["order", "contract", "work order", "purchase order", "letter of award"],
    "Customer / Partnership": ["customer", "client", "agreement", "partnership", "mou", "joint venture"],
    "Government / Regulatory": ["government", "ministry", " sebi", "rbi", "regulatory", "approval", "license", "licence"],
    "Expansion / Capex": ["capex", "capital expenditure", "expansion", "capacity", "plant", "commissioned"],
    "Results / Financials": ["results", "revenue", "profit", "loss", "ebitda", "quarter"],
    "Fund Raising": ["fund raise", "fundraising", "preferential", "qip", "rights issue", "debenture", "borrowing"],
    "M&A / Corporate Action": ["merger", "acquisition", "acquires", "buyback", "dividend", "demerger", "split"],
    "Promoter / Insider": ["promoter", "insider", "pledge", "shareholding", "bulk deal", "block deal"],
    "Management": ["resignation", "appointed", "appointment", "managing director", "chief executive", "director"],
    "Legal / Risk": ["court", "litigation", "fraud", "penalty", "notice", "investigation", "default", "insolvency"],
}

def nse_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
        "Referer": NSE_HOME + "/",
        "Accept-Language": "en-US,en;q=0.9"
    })
    s.get(NSE_HOME, timeout=15)
    return s

@st.cache_data(ttl=86400, show_spinner=False)
def load_symbols():
    r = requests.get(NSE_MASTER, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
    r.raise_for_status()
    from io import StringIO
    df = pd.read_csv(StringIO(r.text))
    df.columns = [str(c).strip().upper() for c in df.columns]
    df = df[df["SERIES"].astype(str).str.strip().eq("EQ")]
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip()
    return df[["SYMBOL", "NAME OF COMPANY"]].drop_duplicates("SYMBOL").sort_values("SYMBOL")

def parse_dt(value):
    if value is None or pd.isna(value):
        return pd.NaT
    try:
        dt = pd.to_datetime(value, dayfirst=True, errors="coerce")
        if pd.isna(dt):
            return pd.NaT
        if dt.tzinfo is None:
            return dt.tz_localize(IST)
        return dt.tz_convert(IST)
    except Exception:
        return pd.NaT

def get_nse_announcements(start_date, end_date):
    s = nse_session()
    params = {
        "index": "equities",
        "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    }
    # NSE has changed query parameter conventions before; attempt common public endpoint form.
    response = s.get(NSE_ANNOUNCEMENTS, params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict):
        payload = payload.get("data", payload.get("announcements", []))
    if not isinstance(payload, list):
        raise ValueError("Unexpected NSE announcements response format.")
    rows = []
    for item in payload:
        symbol = str(item.get("symbol") or item.get("Symbol") or "").strip().upper()
        company = item.get("sm_name") or item.get("companyName") or item.get("company") or ""
        desc = item.get("desc") or item.get("subject") or item.get("announcement") or item.get("details") or ""
        raw_dt = item.get("an_dt") or item.get("broadcastDateTime") or item.get("date") or item.get("disseminationDate")
        attachment = item.get("attchmntFile") or item.get("attachment") or item.get("url") or ""
        rows.append({
            "Symbol": symbol, "Company": company, "Announcement": str(desc).strip(),
            "Announcement Date": parse_dt(raw_dt), "Source": "NSE Corporate Announcement",
            "Source URL": attachment if str(attachment).startswith("http") else ""
        })
    return pd.DataFrame(rows)

def google_news_for_symbol(symbol, company, start_date):
    # Per-stock RSS lookup is optional and only used for a selected stock to avoid hammering free endpoints.
    query = quote(f'"{symbol}" "{company}" stock India')
    url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
    feed = feedparser.parse(url)
    rows = []
    for entry in feed.entries:
        dt = parse_dt(entry.get("published"))
        if pd.notna(dt) and dt.date() < start_date:
            continue
        rows.append({
            "Symbol": symbol, "Company": company,
            "Announcement": entry.get("title", ""),
            "Announcement Date": dt, "Source": "Google News RSS",
            "Source URL": entry.get("link", "")
        })
    return rows

def sentiment(text):
    t = str(text).lower()
    p = sum(1 for w in POSITIVE if w in t)
    n = sum(1 for w in NEGATIVE if w in t)
    if p > n: return "Positive", "High" if p >= 2 else "Medium"
    if n > p: return "Negative", "High" if n >= 2 else "Medium"
    return "Neutral", "Low"

def category(text):
    t = str(text).lower()
    for cat, words in CATEGORY_RULES.items():
        if any(w in t for w in words):
            return cat
    return "General Corporate Update"

def tamil_summary(text, sentiment_label, cat):
    # Transparent bilingual template; no external LLM is called in this free build.
    label = {"Positive": "நேர்மறை", "Negative": "எதிர்மறை", "Neutral": "நடுநிலை"}.get(sentiment_label, "நடுநிலை")
    return f"{cat} தொடர்பான அறிவிப்பு. ஆரம்ப keyword அடிப்படையிலான உணர்வு: {label}. முழு விவரத்திற்கும் அசல் அறிவிப்பைப் பார்க்கவும்."

def enrich_news(df, start_date, end_date):
    if df.empty:
        return df
    df = df.copy()
    df["Announcement Date"] = pd.to_datetime(df["Announcement Date"], errors="coerce")
    df = df.dropna(subset=["Announcement"])
    df = df[df["Announcement"].astype(str).str.strip().ne("")]
    df = df.drop_duplicates(subset=["Symbol", "Announcement", "Announcement Date"])
    df = df[df["Announcement Date"].dt.date.between(start_date, end_date)]
    df["Category"] = df["Announcement"].apply(category)
    vals = df["Announcement"].apply(sentiment)
    df["Sentiment"] = vals.apply(lambda x: x[0])
    df["Impact"] = vals.apply(lambda x: x[1])
    df["Tamil AI Summary"] = df.apply(lambda r: tamil_summary(r["Announcement"], r["Sentiment"], r["Category"]), axis=1)
    df["Freshness"] = df["Announcement Date"].dt.date.apply(lambda d: "Today" if d == datetime.now(IST).date() else "Previous day / older")
    return df.sort_values("Announcement Date", ascending=False)

@st.cache_data(ttl=600, show_spinner=False)
def price_reaction(symbol, news_date):
    try:
        ticker = yf.Ticker(symbol + ".NS")
        hist = ticker.history(start=(news_date - timedelta(days=5)).isoformat(),
                              end=(news_date + timedelta(days=5)).isoformat(),
                              interval="1d", auto_adjust=False)
        if hist.empty:
            return None, None
        hist.index = pd.to_datetime(hist.index).date
        dates = sorted(hist.index)
        before = [d for d in dates if d < news_date]
        after = [d for d in dates if d >= news_date]
        if not before or not after:
            return None, None
        p0 = float(hist.loc[before[-1], "Close"])
        p1 = float(hist.loc[after[0], "Close"])
        pct = ((p1 / p0) - 1) * 100 if p0 else None
        vol = hist.loc[after[0], "Volume"]
        prev_vol = hist.loc[before[-1], "Volume"]
        rel = float(vol / prev_vol) if prev_vol and pd.notna(prev_vol) else None
        return round(pct, 2), round(rel, 2) if rel is not None else None
    except Exception:
        return None, None

st.sidebar.header("News Filters")
today = datetime.now(IST).date()
period = st.sidebar.radio("News period", ["Today + Previous Day", "Last 3 Days", "Last 7 Days"], index=0)
days = {"Today + Previous Day": 1, "Last 3 Days": 2, "Last 7 Days": 6}[period]
start_date = today - timedelta(days=days)
sentiment_filter = st.sidebar.multiselect("Sentiment", ["Positive", "Negative", "Neutral"],
                                          default=["Positive", "Negative", "Neutral"])
category_filter = st.sidebar.multiselect("Category", list(CATEGORY_RULES.keys()) + ["General Corporate Update"],
                                          default=list(CATEGORY_RULES.keys()) + ["General Corporate Update"])
st.sidebar.caption("Universe: All NSE EQ stocks. News is sourced from announcements; not every stock will have news every day.")

tab_all, tab_one, tab_info = st.tabs(["📰 All Stock Announcements", "🔍 Single Stock News", "ℹ️ Data & Method"])

with tab_all:
    st.subheader("All NSE Equity Corporate Announcements")
    if st.button("Fetch All NSE News", type="primary"):
        with st.spinner("Connecting to NSE public corporate-announcement feed…"):
            try:
                raw = get_nse_announcements(start_date, today)
                news = enrich_news(raw, start_date, today)
                st.session_state["all_news"] = news
                st.session_state["news_fetch_error"] = None
            except Exception as e:
                st.session_state["news_fetch_error"] = str(e)
    if st.session_state.get("news_fetch_error"):
        st.error("NSE feed fetch failed: " + st.session_state["news_fetch_error"])
        st.info("NSE may block automated requests or change its public endpoint. Open the official announcements page and retry later.")
    if "all_news" in st.session_state:
        news = st.session_state["all_news"]
        if not news.empty:
            view = news[news["Sentiment"].isin(sentiment_filter) & news["Category"].isin(category_filter)]
            a, b, c, d = st.columns(4)
            a.metric("Announcements", len(news))
            b.metric("Positive", int((news["Sentiment"] == "Positive").sum()))
            c.metric("Negative", int((news["Sentiment"] == "Negative").sum()))
            d.metric("Stocks covered", news["Symbol"].nunique())
            st.dataframe(view[["Announcement Date", "Symbol", "Company", "Category", "Sentiment", "Impact",
                               "Freshness", "Announcement", "Tamil AI Summary", "Source", "Source URL"]],
                         use_container_width=True, hide_index=True,
                         column_config={"Source URL": st.column_config.LinkColumn("Original filing / link")})
            st.download_button("Download filtered news CSV", view.to_csv(index=False).encode("utf-8-sig"),
                               "nse_all_stock_news.csv", "text/csv")
        else:
            st.info("No announcements were returned for the selected date range.")
    st.markdown("[Open official NSE corporate announcements](https://www.nseindia.com/companies-listing/corporate-filings-announcements)")

with tab_one:
    st.subheader("Single Stock — Additional News Search")
    try:
        symbols_df = load_symbols()
        options = symbols_df["SYMBOL"].tolist()
        selected = st.selectbox("Select stock", options)
        company = symbols_df.loc[symbols_df["SYMBOL"] == selected, "NAME OF COMPANY"].iloc[0]
        if st.button("Search selected stock news"):
            with st.spinner("Searching free RSS headlines…"):
                records = google_news_for_symbol(selected, company, start_date)
                one = enrich_news(pd.DataFrame(records), start_date, today)
                st.session_state["one_news"] = one
            if one.empty:
                st.info("No matching RSS headlines found.")
        if "one_news" in st.session_state and not st.session_state["one_news"].empty:
            one = st.session_state["one_news"].copy()
            reactions = [price_reaction(selected, d.date()) if pd.notna(d) else (None, None)
                         for d in one["Announcement Date"]]
            one["Price Reaction %"] = [x[0] for x in reactions]
            one["Volume vs Previous Day"] = [x[1] for x in reactions]
            st.dataframe(one, use_container_width=True, hide_index=True,
                         column_config={"Source URL": st.column_config.LinkColumn("News link")})
            st.download_button("Download selected stock news", one.to_csv(index=False).encode("utf-8-sig"),
                               f"{selected}_news.csv", "text/csv")
    except Exception as e:
        st.error(f"Stock list unavailable: {e}")

with tab_info:
    st.subheader("Source and reliability notes")
    st.markdown("""
- **Primary source:** NSE corporate announcements endpoint / official corporate filings page.
- **Supplementary source:** Google News RSS, queried only for a selected stock to reduce rate limiting.
- **All-stock coverage:** All NSE EQ symbols are loaded from NSE's equity master. The announcements feed determines which symbols have news; no news does not mean no company activity.
- **Freshness:** Based on the announcement timestamp supplied by the source. First-seen timestamp and historical deduplication are not yet implemented.
- **Sentiment:** Keyword-based baseline, not a trained AI model. It can misclassify context, negation, or mixed announcements.
- **Price reaction:** Daily close-to-close approximation from Yahoo Finance, not intraday causal attribution. It is shown only in the single-stock tab.
- **Tamil summary:** Template-generated explanation, not an LLM translation of the full filing.
- **Verification:** Always read the original filing and check the exchange timestamp.
    """)
    st.markdown("[NSE corporate filings](https://www.nseindia.com/companies-listing/corporate-filings-announcements)")
    st.markdown("[BSE corporate announcements](https://www.bseindia.com/corporates/ann.html)")
    st.markdown("[Yahoo Finance](https://finance.yahoo.com/)")

st.divider()
st.caption("Research aid only — not investment advice. News sentiment and price reaction are not trade instructions.")
