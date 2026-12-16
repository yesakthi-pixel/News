
import streamlit as st
import pandas as pd
import numpy as np
import requests
import feedparser
import re
import sqlite3
import hashlib
import time
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo
from io import StringIO
from urllib.parse import quote

try:
    import yfinance as yf
except Exception:
    yf = None

try:
    from streamlit_autorefresh import st_autorefresh
    AUTO_REFRESH_AVAILABLE = True
except Exception:
    AUTO_REFRESH_AVAILABLE = False

IST = ZoneInfo("Asia/Kolkata")
DB_PATH = "nse_news_history.db"
NSE_HOME = "https://www.nseindia.com"
NSE_MASTER = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_API = "https://www.nseindia.com/api"

st.set_page_config(page_title="NSE V3.4 Smart News Intelligence", page_icon="📰", layout="wide")
st.title("📰 NSE V3.4 — Smart News Intelligence")
st.caption("All NSE EQ | Smart news scoring | Order value extraction | Fresh/old detection | Deals & corporate actions")

st.warning(
    "Free-data coverage cannot guarantee that every news item is captured or delivered instantly. "
    "NSE/public feeds may be delayed, blocked, incomplete, or change format. Verify every material item "
    "against the original exchange/company filing. This app is a research aid, not a trading signal."
)

CATEGORY_RULES = {
    "Bulk / Block Deals": ["bulk deal", "block deal", "large deal", "short selling"],
    "Order / Contract Wins": ["bagging", "receiving of orders", "order win", "new order", "work order",
        "purchase order", "letter of award", "contract", "orders worth", "order book"],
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
        "regulatory", "court", "tribunal", "investigation", "fraud", "default", "insolvency", "nclt", "cbi", "ed raid"],
    "Management / Governance": ["resignation", "appointed", "appointment", "managing director",
        "chief executive", "auditor", "independent director", "board meeting"],
    "Government / Policy / Trade": ["government", "policy", "budget", "customs duty", "import duty",
        "export duty", "tariff", "trade agreement", "subsidy"],
    "Commodity / Macro / Global": ["crude oil", "brent", "natural gas", "gold price", "silver price",
        "us fed", "federal reserve", "dollar", "rupee", "inflation", "interest rate", "geopolitical", "sanction"],
}
POSITIVE = ["order win", "bagging", "received order", "new order", "contract", "agreement", "partnership",
    "approval", "commissioned", "capacity expansion", "expansion", "acquisition", "profit rises",
    "profit increased", "revenue rises", "record revenue", "dividend", "bonus", "buyback",
    "promoter buying", "fund infusion", "investment", "upgrade", "rating upgrade", "debt reduced",
    "production starts", "commercial production", "award", "stake acquired"]
NEGATIVE = ["default", "fraud", "penalty", "fine", "show cause", "insolvency", "bankruptcy", "resignation",
    "loss widens", "profit falls", "revenue falls", "decline", "downgrade", "shutdown", "suspension",
    "investigation", "raid", "litigation", "order cancelled", "cancellation", "pledge invoked",
    "rating downgrade", "debt increased", "plant fire", "accident", "regulatory action"]
HIGH_TERMS = ["large order", "mega order", "multi year", "multi-year", "100 crore", "500 crore",
    "1000 crore", "bonus", "dividend", "buyback", "merger", "acquisition", "insolvency", "fraud",
    "default", "sebi", "rbi", "government", "court", "credit rating downgrade", "pledge invoked", "block deal"]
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

def db_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    with db_conn() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS news_history (
            news_id TEXT PRIMARY KEY, published_at TEXT, first_seen TEXT, symbol TEXT,
            company TEXT, headline TEXT, description TEXT, category TEXT, sentiment TEXT,
            impact TEXT, priority TEXT, source TEXT, source_url TEXT, sector_impact TEXT,
            order_value TEXT, impact_score INTEGER, freshness TEXT
        )""")
        # Safe migration for databases created by V3.3
        existing = {row[1] for row in con.execute("PRAGMA table_info(news_history)").fetchall()}
        for col, typ in [("order_value", "TEXT"), ("impact_score", "INTEGER"), ("freshness", "TEXT")]:
            if col not in existing:
                con.execute(f"ALTER TABLE news_history ADD COLUMN {col} {typ}")
        con.execute("CREATE INDEX IF NOT EXISTS idx_news_published ON news_history(published_at)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_news_symbol ON news_history(symbol)")

def nse_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "application/json,text/plain,*/*", "Referer": NSE_HOME + "/",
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
    df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
    name_col = "NAME OF COMPANY" if "NAME OF COMPANY" in df.columns else None
    if name_col:
        return df[["SYMBOL", name_col]].drop_duplicates("SYMBOL").rename(columns={name_col: "Company"})
    return df[["SYMBOL"]].drop_duplicates("SYMBOL")

def parse_dt(value):
    """Parse exchange timestamps: naive timestamps are assumed to be IST; aware timestamps are converted to IST."""
    if value is None or pd.isna(value):
        return pd.NaT
    try:
        dt = pd.to_datetime(value, dayfirst=True, errors="coerce")
        if pd.isna(dt):
            return pd.NaT
        ts = pd.Timestamp(dt)
        if ts.tzinfo is None:
            return ts.tz_localize(IST)
        return ts.tz_convert(IST)
    except Exception:
        return pd.NaT

def normalize_ist_series(series):
    parsed = []
    for value in series:
        parsed.append(parse_dt(value))
    return pd.Series(parsed, index=series.index, dtype=f"datetime64[ns, {IST}]")

def fetch_json(path, params):
    s = nse_session()
    r = s.get(f"{NSE_API}/{path}", params=params, timeout=35)
    r.raise_for_status()
    return r.json()

def list_payload(payload):
    if isinstance(payload, list): return payload
    if isinstance(payload, dict):
        for k in ("data", "announcements", "records", "result"):
            if isinstance(payload.get(k), list): return payload[k]
    return []

def fetch_announcements(start_date, end_date):
    payload = fetch_json("corporate-announcements", {
        "index": "equities", "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    })
    rows = []
    for x in list_payload(payload):
        rows.append({
            "Date & Time": parse_dt(x.get("an_dt") or x.get("broadcastDateTime") or x.get("date") or x.get("disseminationDate")),
            "Symbol": str(x.get("symbol") or x.get("Symbol") or "").strip().upper(),
            "Company": x.get("sm_name") or x.get("companyName") or x.get("company") or "",
            "News": str(x.get("desc") or x.get("subject") or x.get("announcement") or "").strip(),
            "Short Description": str(x.get("attchmntText") or x.get("details") or x.get("summary") or "").strip(),
            "Source": "NSE Corporate Filing",
            "Source Link": x.get("attchmntFile") or x.get("attachment") or x.get("url") or ""
        })
    return pd.DataFrame(rows)

def fetch_corporate_actions(start_date, end_date):
    payload = fetch_json("corporates-corporateActions", {
        "index": "equities", "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    })
    rows = []
    for x in list_payload(payload):
        rows.append({
            "Date & Time": parse_dt(x.get("exDate") or x.get("exdate") or x.get("date")),
            "Symbol": str(x.get("symbol") or "").upper(),
            "Company": x.get("companyName") or x.get("company") or "",
            "News": str(x.get("subject") or x.get("purpose") or "Corporate Action"),
            "Short Description": str(x.get("purpose") or x.get("details") or ""),
            "Source": "NSE Corporate Action", "Source Link": ""
        })
    return pd.DataFrame(rows)

def fetch_deals(start_date, end_date, kind):
    params = {"optionType": "bulk_deals" if kind == "Bulk" else "block_deals",
              "from": start_date.strftime("%d-%m-%Y"), "to": end_date.strftime("%d-%m-%Y"), "csv": "true"}
    s = nse_session()
    r = s.get(f"{NSE_API}/historicalOR/bulk-block-short-deals", params=params, timeout=35)
    r.raise_for_status()
    try: return pd.read_csv(StringIO(r.text))
    except Exception: return pd.DataFrame()

def fetch_market_rss(start_date):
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
        for e in feed.entries:
            dt = parse_dt(e.get("published"))
            if pd.notna(dt) and dt.date() < start_date: continue
            rows.append({"Date & Time": dt, "Symbol": "MARKET", "Company": "India / Global Market",
                         "News": e.get("title", ""), "Short Description": e.get("summary", ""),
                         "Source": "Google News RSS", "Source Link": e.get("link", "")})
    return pd.DataFrame(rows)

def classify(text):
    t = str(text).lower()
    for cat, words in CATEGORY_RULES.items():
        if any(w in t for w in words): return cat
    return "General Corporate News"

def sentiment_impact(text):
    t = str(text).lower()
    p = sum(w in t for w in POSITIVE)
    n = sum(w in t for w in NEGATIVE)
    sent = "Positive" if p > n else "Negative" if n > p else "Neutral"
    impact = "High" if any(w in t for w in HIGH_TERMS) else "Medium" if p+n else "Low"
    return sent, impact

ORDER_VALUE_PATTERNS = [
    re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?|lakh|million|mn|billions?|bn)\b", re.I),
    re.compile(r"\b([\d,]+(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?|million|mn|billions?|bn)\b", re.I),
]

def extract_order_value(text):
    """Return an approximate INR crore value when an explicit amount is stated."""
    value = str(text or "")
    for pattern in ORDER_VALUE_PATTERNS:
        match = pattern.search(value)
        if not match:
            continue
        try:
            amount = float(match.group(1).replace(",", ""))
            unit = match.group(2).lower()
            if unit.startswith(("lakh", "lac")):
                crore = amount / 100
            elif unit in ("million", "mn"):
                crore = amount / 10
            elif unit in ("billion", "bn"):
                crore = amount * 100
            else:
                crore = amount
            return round(crore, 2)
        except (TypeError, ValueError):
            continue
    return None

def freshness_label(published_at, now=None):
    now = now or datetime.now(IST)
    if pd.isna(published_at):
        return "Unknown timestamp"
    try:
        ts = pd.Timestamp(published_at)
        if ts.tzinfo is None:
            ts = ts.tz_localize(IST)
        else:
            ts = ts.tz_convert(IST)
        age_hours = (pd.Timestamp(now) - ts).total_seconds() / 3600
        if age_hours < -1/6:
            return "Future timestamp"
        if age_hours <= 6:
            return "Fresh (<6h)"
        if age_hours <= 24:
            return "Recent (6–24h)"
        return "Old (>24h)"
    except Exception:
        return "Unknown timestamp"

def impact_score(row):
    """Transparent rule-based materiality score; not an AI prediction or price forecast."""
    category = str(row.get("Category", ""))
    text = f"{row.get('News', '')} {row.get('Short Description', '')}".lower()
    base = {
        "Order / Contract Wins": 28,
        "Bulk / Block Deals": 30,
        "Regulatory / Legal / Tax": 32,
        "Bonus / Dividend / Split": 22,
        "Buyback / Rights / Fund Raise": 25,
        "Results / Financial Performance": 25,
        "Merger / Acquisition": 28,
        "Credit Rating": 26,
        "Promoter / Insider / Stake": 24,
        "Expansion / CAPEX / Production": 22,
        "Customer / MNC / Partnership": 20,
        "Government / Policy / Trade": 20,
        "Commodity / Macro / Global": 18,
        "Management / Governance": 18,
    }.get(category, 10)
    score = base
    score += 18 if str(row.get("Source", "")).startswith("NSE") else 0
    score += 12 if any(term in text for term in HIGH_TERMS) else 0
    score += 12 if extract_order_value(text) is not None else 0
    score += 8 if any(term in text for term in ["multi-year", "multi year", "record", "largest", "first time"]) else 0
    score += 5 if str(row.get("Sentiment", "")) != "Neutral" else 0
    return max(0, min(100, int(score)))

def materiality_label(score):
    if score >= 75:
        return "Critical"
    if score >= 55:
        return "High"
    if score >= 30:
        return "Medium"
    return "Low"

def enrich(df):
    if df.empty:
        return pd.DataFrame()
    d = df.copy()
    for c in ["Date & Time","Symbol","Company","News","Short Description","Source","Source Link"]:
        if c not in d:
            d[c] = ""
    d["Date & Time"] = normalize_ist_series(d["Date & Time"])
    d["News"] = d["News"].fillna("").astype(str).str.strip()
    d["Symbol"] = d["Symbol"].fillna("").astype(str).str.strip().str.upper()
    d = d[d["News"].ne("")]
    now = datetime.now(IST)
    # Keep future-dated records visible for audit, but flag them and exclude them from positive/negative rankings.
    d["Timestamp Check"] = d["Date & Time"].apply(
        lambda x: "Future timestamp – verify source" if pd.notna(x) and x > now + timedelta(minutes=10)
        else "OK" if pd.notna(x) else "Missing timestamp"
    )
    d["First Seen (IST)"] = now
    d["Category"] = d["News"].apply(classify)
    pairs = d["News"].apply(sentiment_impact)
    d["Sentiment"] = pairs.apply(lambda x: x[0])
    d["Impact"] = pairs.apply(lambda x: x[1])
    d["Priority"] = d.apply(lambda r: "P1" if r["Impact"] == "High" else "P2" if r["Impact"] == "Medium" else "P3", axis=1)
    d["Short Description"] = d.apply(
        lambda r: re.sub(r"\s+", " ", str(r["Short Description"] or r["News"]))[:280], axis=1)
    d["Potential Sector Impact"] = d["News"].apply(
        lambda t: ", ".join([s for s, ws in SECTOR_MAP.items() if any(w in str(t).lower() for w in ws)]) or "Company-specific / verify")
    d["Source Link"] = d["Source Link"].fillna("").astype(str)
    d["Order Value (₹ Cr)"] = d.apply(
        lambda r: extract_order_value(f"{r['News']} {r['Short Description']}"), axis=1)
    d["Freshness"] = d["Date & Time"].apply(freshness_label)
    d["Impact Score"] = d.apply(impact_score, axis=1)
    d["Materiality"] = d["Impact Score"].apply(materiality_label)
    d["Tamil Summary"] = d.apply(
        lambda r: (
            f"{r['Category']} செய்தி. "
            f"{'நேர்மறை' if r['Sentiment']=='Positive' else 'எதிர்மறை' if r['Sentiment']=='Negative' else 'நடுநிலை'} "
            f"சாய்வு; முக்கியத்துவ மதிப்பெண் {r.get('Impact Score', 0)}/100 ({r.get('Materiality', 'Low')}). "
            + (f"குறிப்பிடப்பட்ட மதிப்பு சுமார் ₹{r.get('Order Value (₹ Cr)')} கோடி. " if pd.notna(r.get('Order Value (₹ Cr)')) else "")
            + f"செய்தி நிலை: {r.get('Freshness', 'Unknown')}. "
            "இது keyword அடிப்படையிலான ஆரம்ப வகைப்படுத்தல் மட்டுமே; அசல் NSE/BSE அறிவிப்பைச் சரிபார்க்கவும்."
        ), axis=1)
    d["News ID"] = d.apply(lambda r: hashlib.sha256(
        "|".join([str(r["Symbol"]), str(r["Date & Time"]), str(r["News"]), str(r["Source"])]).encode("utf-8")
    ).hexdigest(), axis=1)
    # Prevent a duplicated headline from being shown twice in the same refresh.
    d = d.drop_duplicates(subset=["News ID"])
    return d.sort_values(["Priority", "Date & Time"], ascending=[True, False])

def save_history(df):
    if df.empty: return 0
    now = datetime.now(IST).isoformat()
    inserted = 0
    with db_conn() as con:
        for _, r in df.iterrows():
            cur = con.execute("""
                INSERT OR IGNORE INTO news_history
                (news_id,published_at,first_seen,symbol,company,headline,description,category,sentiment,impact,priority,source,source_url,sector_impact,order_value,impact_score,freshness)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (r["News ID"], str(r["Date & Time"]), now, str(r["Symbol"]), str(r["Company"]),
                  str(r["News"]), str(r["Short Description"]), str(r["Category"]), str(r["Sentiment"]),
                  str(r["Impact"]), str(r["Priority"]), str(r["Source"]), str(r["Source Link"]),
                  str(r["Potential Sector Impact"]),
                  None if pd.isna(r.get("Order Value (₹ Cr)")) else str(r.get("Order Value (₹ Cr)")),
                  int(r.get("Impact Score", 0)), str(r.get("Freshness", ""))))
            inserted += cur.rowcount
    return inserted

def load_history(days=30):
    cutoff = (datetime.now(IST) - timedelta(days=days)).isoformat()
    with db_conn() as con:
        return pd.read_sql_query("SELECT * FROM news_history WHERE first_seen >= ? ORDER BY published_at DESC", con, params=(cutoff,))

def market_reaction(symbol, published_at):
    if yf is None or not symbol or symbol == "MARKET": return None, None, "Not applicabl
