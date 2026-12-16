import streamlit as st
import pandas as pd
import numpy as np
import requests
import feedparser
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from io import StringIO
from urllib.parse import quote

IST = ZoneInfo("Asia/Kolkata")
NSE_HOME = "https://www.nseindia.com"
NSE_MASTER = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_API = "https://www.nseindia.com/api"

st.set_page_config(page_title="NSE V3.1 Market News Intelligence", page_icon="📰", layout="wide")
st.title("📰 NSE V3.1 — All Stock Market News Intelligence")
st.caption("NSE Equity | Corporate announcements | Bulk & block deals | Corporate actions | Market-moving news")

st.warning(
    "Coverage note: This tool combines available public exchange feeds and free RSS headlines. "
    "No free source can guarantee that every relevant news item is captured instantly. "
    "A source outage, missing filing, delayed publication, or rate limit can cause gaps. "
    "Always verify important items against the original exchange/company filing."
)

# Broad category dictionary: designed to capture market-sensitive events.
CATEGORY_RULES = {
    "Bulk / Block Deals": ["bulk deal", "block deal", "large deal", "short selling"],
    "Order / Contract Wins": ["bagging", "receiving of orders", "order win", "new order", "work order",
                              "purchase order", "letter of award", "contract", "orders worth"],
    "Customer / MNC / Partnership": ["customer", "client", "mnc", "agreement", "partnership", "mou",
                                    "joint venture", "collaboration", "strategic alliance"],
    "Bonus / Dividend / Split": ["bonus", "dividend", "stock split", "split of shares", "face value",
                                 "sub-division", "sub division"],
    "Buyback / Rights / Fund Raise": ["buyback", "buy-back", "rights issue", "qip", "preferential issue",
                                     "fund raising", "fund raise", "debenture", "warrants"],
    "Promoter / Insider / Stake": ["promoter", "insider", "pledge", "shareholding", "stake sale",
                                  "stake acquisition", "open offer", "takeover"],
    "Results / Financial Performance": ["financial results", "quarterly results", "net profit", "revenue",
                                       "ebitda", "profit after tax", "loss for the period"],
    "Expansion / CAPEX / Production": ["capex", "capital expenditure", "expansion", "capacity",
                                      "commissioned", "commercial production", "new plant", "manufacturing facility"],
    "Merger / Acquisition": ["merger", "amalgamation", "acquisition", "acquires", "demerger"],
    "Credit Rating": ["credit rating", "rating upgrade", "rating downgrade", "outlook revised"],
    "Regulatory / Legal / Tax": ["sebi", "rbi", "income tax", "gst", "show cause", "penalty", "fine",
                                "regulatory", "court", "tribunal", "investigation", "fraud", "default",
                                "insolvency", "nclt", "cbi", "ed raid"],
    "Management / Governance": ["resignation", "appointed", "appointment", "managing director",
                               "chief executive", "auditor", "independent director", "board meeting"],
    "Government / Policy / Trade": ["government", "policy", "budget", "customs duty", "import duty",
                                   "export duty", "tariff", "trade agreement", "p li", "subsidy"],
    "Commodity / Macro / Global": ["crude oil", "brent", "natural gas", "gold price", "silver price",
                                  "us fed", "federal reserve", "dollar", "rupee", "inflation", "interest rate",
                                  "geopolitical", "war", "sanction"],
}
POSITIVE = [
    "order win", "bagging", "received order", "new order", "contract", "agreement", "partnership",
    "approval", "commissioned", "capacity expansion", "expansion", "acquisition", "profit rises",
    "profit increased", "revenue rises", "record revenue", "dividend", "bonus", "buyback",
    "promoter buying", "fund infusion", "investment", "upgrade", "rating upgrade", "debt reduced",
    "production starts", "commercial production", "award", "stake acquired"
]
NEGATIVE = [
    "default", "fraud", "penalty", "fine", "show cause", "insolvency", "bankruptcy", "resignation",
    "loss widens", "profit falls", "revenue falls", "decline", "downgrade", "shutdown", "suspension",
    "investigation", "raid", "litigation", "order cancelled", "cancellation", "pledge invoked",
    "rating downgrade", "debt increased", "plant fire", "accident", "regulatory action"
]
HIGH_IMPACT = [
    "large order", "mega order", "multi year", "multi-year", "100 crore", "500 crore", "1000 crore",
    "bonus", "dividend", "buyback", "merger", "acquisition", "insolvency", "fraud", "default",
    "sebi", "rbi", "government", "court", "credit rating downgrade", "pledge invoked", "block deal"
]
SECTOR_MAP = {
    "Banking / Finance": ["bank", "nbfc", "rbi", "npa", "loan", "insurance", "credit"],
    "IT": ["software", "it services", "technology", "ai", "cloud", "cyber"],
    "Auto": ["automobile", "vehicle", "ev", "electric vehicle", "auto", "tyre"],
    "Energy": ["crude", "oil", "gas", "power", "solar", "wind", "renewable", "coal"],
    "Metals": ["steel", "aluminium", "aluminum", "copper", "iron ore", "metal"],
    "Pharma / Healthcare": ["pharma", "drug", "usfda", "fda", "hospital", "healthcare"],
    "FMCG / Consumer": ["fmcg", "consumer", "retail", "food", "beverage"],
    "Telecom": ["telecom", "5g", "spectrum", "fiber", "fibre"],
    "Infrastructure": ["road", "highway", "railway", "metro", "port", "airport", "construction"],
}

def nse_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
        "Referer": NSE_HOME + "/",
        "Accept-Language": "en-US,en;q=0.9"
    })
    s.get(NSE_HOME, timeout=20)
    return s

@st.cache_data(ttl=86400, show_spinner=False)
def load_symbols():
    r = requests.get(NSE_MASTER, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text))
    df.columns = [str(c).strip().upper() for c in df.columns]
    if "SERIES" in df.columns:
        df = df[df["SERIES"].astype(str).str.strip().eq("EQ")]
    name_col = "NAME OF COMPANY" if "NAME OF COMPANY" in df.columns else None
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
    if name_col:
        return df[["SYMBOL", name_col]].drop_duplicates("SYMBOL").rename(columns={name_col:"Company"})
    return df[["SYMBOL"]].drop_duplicates("SYMBOL")

def parse_dt(value):
    if value is None or pd.isna(value):
        return pd.NaT
    try:
        dt = pd.to_datetime(value, dayfirst=True, errors="coerce")
        if pd.isna(dt): return pd.NaT
        if dt.tzinfo is None: return dt.tz_localize(IST)
        return dt.tz_convert(IST)
    except Exception:
        return pd.NaT

def records_from_payload(payload):
    if isinstance(payload, list): return payload
    if isinstance(payload, dict):
        for key in ("data", "announcements", "records", "result"):
            if isinstance(payload.get(key), list): return payload[key]
    return []

def fetch_nse_json(path, params):
    s = nse_session()
    r = s.get(f"{NSE_API}/{path}", params=params, timeout=35)
    r.raise_for_status()
    return r.json()

def fetch_announcements(start_date, end_date):
    payload = fetch_nse_json("corporate-announcements", {
        "index": "equities",
        "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    })
    rows = []
    for x in records_from_payload(payload):
        symbol = str(x.get("symbol") or x.get("Symbol") or "").strip().upper()
        company = x.get("sm_name") or x.get("companyName") or x.get("company") or ""
        subject = x.get("desc") or x.get("subject") or x.get("announcement") or ""
        summary = x.get("attchmntText") or x.get("details") or x.get("summary") or ""
        raw_dt = x.get("an_dt") or x.get("broadcastDateTime") or x.get("date") or x.get("disseminationDate")
        url = x.get("attchmntFile") or x.get("attachment") or x.get("url") or ""
        rows.append({
            "Date & Time": parse_dt(raw_dt), "Symbol": symbol, "Company": company,
            "News": str(subject).strip(), "Short Description": str(summary).strip(),
            "Source": "NSE Corporate Filing",
            "Source Link": url if str(url).startswith("http") else ""
        })
    return pd.DataFrame(rows)

def fetch_corporate_actions(start_date, end_date):
    payload = fetch_nse_json("corporates-corporateActions", {
        "index": "equities",
        "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    })
    rows = []
    for x in records_from_payload(payload):
        rows.append({
            "Date & Time": parse_dt(x.get("exDate") or x.get("exdate") or x.get("date")),
            "Symbol": str(x.get("symbol") or "").upper(),
            "Company": x.get("companyName") or x.get("company") or "",
            "News": str(x.get("subject") or x.get("purpose") or x.get("series") or "Corporate Action"),
            "Short Description": str(x.get("purpose") or x.get("details") or ""),
            "Source": "NSE Corporate Action",
            "Source Link": ""
        })
    return pd.DataFrame(rows)

def fetch_deals(start_date, end_date, deal_type):
    option = "bulk_deals" if deal_type == "Bulk" else "block_deals"
    params = {
        "optionType": option,
        "from": start_date.strftime("%d-%m-%Y"),
        "to": end_date.strftime("%d-%m-%Y"),
        "csv": "true"
    }
    s = nse_session()
    r = s.get(f"{NSE_API}/historicalOR/bulk-block-short-deals", params=params, timeout=35)
    r.raise_for_status()
    text = r.text.strip()
    try:
        df = pd.read_csv(StringIO(text))
    except Exception:
        df = pd.DataFrame()
    if df.empty: return df
    df.columns = [str(c).strip() for c in df.columns]
    df["Source"] = f"NSE {deal_type} Deal"
    return df

def fetch_market_rss(start_date):
    # Broad market-moving RSS headlines, not a substitute for exchange filings.
    queries = [
        "India stock market RBI policy SEBI government regulation",
        "India stock market trade tariff import export duty",
        "India crude oil rupee inflation interest rate market impact",
        "India sector stocks government order policy news"
    ]
    rows = []
    for q in queries:
        url = f"https://news.google.com/rss/search?q={quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        feed = feedparser.parse(url)
        for entry in feed.entries:
            dt = parse_dt(entry.get("published"))
            if pd.notna(dt) and dt.date() < start_date: continue
            rows.append({
                "Date & Time": dt, "Symbol": "MARKET", "Company": "India / Global Market",
                "News": entry.get("title", ""), "Short Description": entry.get("summary", ""),
                "Source": "Google News RSS", "Source Link": entry.get("link", "")
            })
    return pd.DataFrame(rows)

def classify(text):
    t = str(text).lower()
    cats = [cat for cat, words in CATEGORY_RULES.items() if any(w in t for w in words)]
    return cats[0] if cats else "General Corporate News"

def score_news(text):
    t = str(text).lower()
    p = sum(w in t for w in POSITIVE)
    n = sum(w in t for w in NEGATIVE)
    if p > n: sentiment = "Positive"
    elif n > p: sentiment = "Negative"
    else: sentiment = "Neutral"
    if any(w in t for w in HIGH_IMPACT): impact = "High"
    elif p + n >= 1: impact = "Medium"
    else: impact = "Low"
    return sentiment, impact, p, n

def sector_impact(text):
    t = str(text).lower()
    found = [sector for sector, words in SECTOR_MAP.items() if any(w in t for w in words)]
    return ", ".join(found) if found else "Market / Company specific — verify"

def short_description(news, supplied):
    supplied = re.sub(r"<[^>]+>", " ", str(supplied or ""))
    supplied = re.sub(r"\s+", " ", supplied).strip()
    if supplied and supplied.lower() not in ("nan", "none"):
        return supplied[:300] + ("…" if len(supplied) > 300 else "")
    title = re.sub(r"\s+", " ", str(news)).strip()
    return title[:220] + ("…" if len(title) > 220 else "")

def enrich(df, start_date, end_date):
    if df.empty: return df
    d = df.copy()
    for col in ["Date & Time", "Symbol", "Company", "News", "Short Description", "Source", "Source Link"]:
        if col not in d.columns: d[col] = ""
    d["Date & Time"] = pd.to_datetime(d["Date & Time"], errors="coerce", utc=True).dt.tz_convert(IST)
    d["News"] = d["News"].fillna("").astype(str).str.strip()
    d = d[d["News"].ne("")]
    d = d.drop_duplicates(subset=["Symbol", "News", "Date & Time"])
    d = d[d["Date & Time"].dt.date.between(start_date, end_date)]
    d["Category"] = d["News"].apply(classify)
    scored = d["News"].apply(score_news)
    d["Sentiment"] = scored.apply(lambda x: x[0])
    d["Impact"] = scored.apply(lambda x: x[1])
    d["AI Priority"] = scored.apply(lambda x: (3 if x[1] == "High" else 2 if x[1] == "Medium" else 1) + (1 if x[0] != "Neutral" else 0))
    d["Short Description"] = d.apply(lambda r: short_description(r["News"], r["Short Description"]), axis=1)
    d["Potential Sector Impact"] = d["News"].apply(sector_impact)
    d["Tamil Summary"] = d.apply(
        lambda r: f"{r['Category']} தொடர்பான செய்தி. தாக்கம்: {r['Impact']}. உணர்வு: "
                  f"{'நேர்மறை' if r['Sentiment']=='Positive' else 'எதிர்மறை' if r['Sentiment']=='Negative' else 'நடுநிலை'}. "
                  f"அசல் அறிவிப்பை சரிபார்க்கவும்.", axis=1)
    return d.sort_values(["AI Priority", "Date & Time"], ascending=[False, False])

st.sidebar.header("News Controls")
today = datetime.now(IST).date()
period = st.sidebar.selectbox("News lookback", ["Today", "Last 2 days", "Last 3 days", "Last 7 days"], index=1)
days = {"Today": 0, "Last 2 days": 1, "Last 3 days": 2, "Last 7 days": 6}[period]
start_date = today - timedelta(days=days)
end_date = today
include_market = st.sidebar.checkbox("Include market-wide macro news", value=True)
include_actions = st.sidebar.checkbox("Include bonus / dividend / split / corporate actions", value=True)
include_deals = st.sidebar.checkbox("Include bulk & block deals", value=True)
sentiment_filter = st.sidebar.multiselect("Sentiment filter", ["Positive", "Negative", "Neutral"],
                                          default=["Positive", "Negative", "Neutral"])

tabs = st.tabs(["⭐ Top Positive", "🔻 Top Negative", "📰 All News", "💰 Deals", "🎁 Corporate Actions", "ℹ️ Coverage"])

if "news_data" not in st.session_state:
    st.session_state["news_data"] = pd.DataFrame()

with tabs[0]:
    st.subheader("Top Positive Market News")
    st.caption("High-impact positive stories are ranked first. Keyword-based preliminary classification.")
    if st.button("🔄 Fetch All News", type="primary", key="fetch_positive"):
        parts, errors = [], []
        with st.spinner("Fetching NSE corporate filings and selected public sources…"):
            try: parts.append(fetch_announcements(start_date, end_date))
            except Exception as e: errors.append(f"NSE announcements: {e}")
            if include_actions:
                try: parts.append(fetch_corporate_actions(start_date, end_date))
                except Exception as e: errors.append(f"NSE corporate actions: {e}")
            if include_market:
                try: parts.append(fetch_market_rss(start_date))
                except Exception as e: errors.append(f"Market RSS: {e}")
            merged = pd.concat([x for x in parts if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in parts) else pd.DataFrame()
            if include_deals:
                for kind in ["Bulk", "Block"]:
                    try:
                        deals = fetch_deals(start_date, end_date, kind)
                        if not deals.empty:
                            # Normalize deal records to the common news view, retain raw deal table separately.
                            deal_news = pd.DataFrame({
                                "Date & Time": deals.iloc[:, 0] if len(deals.columns) else "",
                                "Symbol": deals.get("Symbol", deals.get("symbol", "")),
                                "Company": deals.get("Company", ""),
                                "News": deals.astype(str).agg(" | ".join, axis=1),
                                "Short Description": deals.astype(str).agg(" | ".join, axis=1),
                                "Source": f"NSE {kind} Deal", "Source Link": ""
                            })
                            parts.append(deal_news)
                            st.session_state[f"{kind.lower()}_deals"] = deals
                    except Exception as e: errors.append(f"NSE {kind} deals: {e}")
                merged = pd.concat([x for x in parts if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in parts) else pd.DataFrame()
            st.session_state["news_data"] = enrich(merged, start_date, end_date)
            st.session_state["fetch_errors"] = errors
    data = st.session_state["news_data"]
    if st.session_state.get("fetch_errors"):
        for err in st.session_state["fetch_errors"]: st.warning(err)
    if not data.empty:
        pos = data[(data["Sentiment"] == "Positive") & (data["Sentiment"].isin(sentiment_filter))]
        st.dataframe(pos[["Date & Time","Symbol","Company","Category","Impact","Short Description","Tamil Summary","Source","Source Link"]],
                     use_container_width=True, hide_index=True,
                     column_config={"Source Link": st.column_config.LinkColumn("Original source")})
    else:
        st.info("Fetch All News அழுத்தி தரவைப் பெறுங்கள்.")

with tabs[1]:
    st.subheader("Top Negative / Risk News")
    data = st.session_state["news_data"]
    if not data.empty:
        neg = data[(data["Sentiment"] == "Negative") & (data["Sentiment"].isin(sentiment_filter))]
        st.dataframe(neg[["Date & Time","Symbol","Company","Category","Impact","Short Description","Tamil Summary","Source","Source Link"]],
                     use_container_width=True, hide_index=True,
                     column_config={"Source Link": st.column_config.LinkColumn("Original source")})
    else: st.info("முதலில் Top Positive tab-ல் Fetch All News அழுத்துங்கள்.")

with tabs[2]:
    st.subheader("All Captured News")
    data = st.session_state["news_data"]
    if not data.empty:
        f1, f2 = st.columns(2)
        categories = sorted(data["Category"].dropna().unique().tolist())
        chosen_cats = f1.multiselect("Categories", categories, default=categories)
        chosen_sent = f2.multiselect("Sentiment", ["Positive","Negative","Neutral"], default=["Positive","Negative","Neutral"])
        view = data[data["Category"].isin(chosen_cats) & data["Sentiment"].isin(chosen_sent)]
        st.dataframe(view[["Date & Time","Symbol","Company","Category","Sentiment","Impact","Short Description",
                           "Potential Sector Impact","Tamil Summary","Source","Source Link"]],
                     use_container_width=True, hide_index=True,
                     column_config={"Source Link": st.column_config.LinkColumn("Original source")})
        st.download_button("Download all news CSV", view.to_csv(index=False).encode("utf-8-sig"),
                           "nse_v31_all_news.csv", "text/csv")
    else: st.info("No fetched news available yet.")

with tabs[3]:
    st.subheader("Bulk & Block Deals")
    for kind in ["bulk", "block"]:
        deal_df = st.session_state.get(f"{kind}_deals", pd.DataFrame())
        st.markdown(f"**{kind.title()} Deals**")
        if isinstance(deal_df, pd.DataFrame) and not deal_df.empty:
            st.dataframe(deal_df, use_container_width=True, hide_index=True)
        else:
            st.caption("No data fetched yet / source unavailable.")

with tabs[4]:
    st.subheader("Bonus, Dividend, Split, Rights & Buyback")
    data = st.session_state["news_data"]
    if not data.empty:
        ca = data[data["Category"].isin(["Bonus / Dividend / Split","Buyback / Rights / Fund Raise"])]
        st.dataframe(ca[["Date & Time","Symbol","Company","Category","Short Description","Sentiment","Impact","Source Link"]],
                     use_container_width=True, hide_index=True,
                     column_config={"Source Link": st.column_config.LinkColumn("Original source")})
    else: st.info("Corporate action data will appear after fetching news.")

with tabs[5]:
    st.subheader("Coverage, priorities & limitations")
    st.markdown("""
**Included source families**
- NSE equity corporate announcements: primary exchange disclosures for listed companies.
- NSE corporate actions: bonus, dividend, split, rights and buyback-related records where published.
- NSE bulk / block deal reports: disclosed client-side deal information.
- Google News RSS: supplementary market-wide macro / policy headlines.

**AI priority design**
- High: potentially material orders, corporate actions, major transactions, regulatory/legal risks and high-value events.
- Medium: business updates, results, expansion, management and other relevant company disclosures.
- Low: general or less clearly market-moving items.

**Important**
- Positive/negative sentiment is keyword-based triage, not a guaranteed understanding of the full filing.
- A bonus or dividend announcement is not automatically bullish; record date, ratio, payout, valuation and price adjustment matter.
- Bulk/block deal does not automatically mean a bullish institutional position; client identity and buy/sell side must be interpreted.
- “Potential sector impact” is a keyword hint, not proof of impact.
- Free public endpoints can change, delay, block automated access or omit sources. No system can promise zero missed news.
- Verify every important item using the original NSE/BSE/company filing. This build does not yet ingest every BSE filing, every company website, paid newswire, or all global feeds.
    """)
    st.markdown("[NSE Corporate Filings](https://www.nseindia.com/companies-listing/corporate-filings-announcements)")
    st.markdown("[NSE Bulk / Block Deal reports](https://www.nseindia.com/market-data/bulk-deals)")
    st.markdown("[BSE Corporate Announcements](https://www.bseindia.com/corporates/ann.html)")

st.divider()
st.caption("News research tool only. Verify original disclosures; sentiment is not a trade signal.")
