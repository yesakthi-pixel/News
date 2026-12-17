import streamlit as st
import pandas as pd
import numpy as np
import requests
import feedparser
import re
import sqlite3
import hashlib
import time
import json
from io import BytesIO
import streamlit.components.v1 as components
try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None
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

st.set_page_config(page_title="NSE V4.1 Smart News Intelligence", page_icon="📰", layout="wide")
st.title("📰 NSE V4.1 — Background Smart News Intelligence")
st.caption("Background fetch every 5 min | Supabase persistent news store | Short headlines | Priority filters | V4.1 fixes")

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

def get_supabase():
    try:
        from supabase import create_client
        url = st.secrets.get("SUPABASE_URL", "")
        key = st.secrets.get("SUPABASE_KEY", "")
    except Exception:
        import os
        from supabase import create_client
        url = os.getenv("SUPABASE_URL", "")
        key = os.getenv("SUPABASE_KEY", "")
    if not url or not key:
        return None
    return create_client(url, key)


def db_conn():
    # Kept only for backward-compatible local migration; V4.0 reads/writes Supabase.
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def render_browser_notifications(alerts):
    """Browser notifications run in the Streamlit component iframe while the app is open."""
    safe_alerts = json.dumps(alerts, ensure_ascii=False).replace("</", "<\\/")
    html = f"""
    <div style="font-family:Arial,sans-serif;padding:6px 2px;color:inherit;">
      <button id="enableNewsNotifications"
        style="background:#1769aa;color:white;border:0;border-radius:8px;padding:10px 14px;font-weight:600;">
        🔔 Enable Browser Notifications
      </button>
      <span id="newsNotificationStatus" style="margin-left:10px;font-size:13px;">
        Allow notifications to receive new-news alerts while this app is open.
      </span>
    </div>
    <script>
    const newsAlerts = {safe_alerts};
    const statusEl = document.getElementById("newsNotificationStatus");
    const button = document.getElementById("enableNewsNotifications");

    function statusText() {{
      if (!("Notification" in window)) {{
        statusEl.textContent = "This browser does not support notifications.";
        button.disabled = true;
        return;
      }}
      if (Notification.permission === "granted") {{
        statusEl.textContent = "Browser notifications enabled.";
      }} else if (Notification.permission === "denied") {{
        statusEl.textContent = "Notifications blocked. Allow them in browser site settings.";
      }} else {{
        statusEl.textContent = "Click Enable Browser Notifications and allow permission.";
      }}
    }}

    button.addEventListener("click", async () => {{
      if (!("Notification" in window)) {{
        statusEl.textContent = "Notifications are not supported in this browser.";
        return;
      }}
      try {{
        const permission = await Notification.requestPermission();
        statusText();
        if (permission === "granted") {{
          new Notification("NSE News Alerts Enabled", {{
            body: "You will receive alerts for newly detected important news while this app is open."
          }});
        }}
      }} catch (e) {{
        statusEl.textContent = "Permission request failed. Check browser settings.";
      }}
    }});

    statusText();

    if ("Notification" in window && Notification.permission === "granted") {{
      newsAlerts.forEach((item) => {{
        const key = "nse_v40_notified_" + item.id;
        try {{
          if (localStorage.getItem(key)) return;
          const n = new Notification(item.title, {{
            body: item.body,
            tag: item.id,
            icon: "https://www.nseindia.com/favicon.ico"
          }});
          n.onclick = () => {{
            window.focus();
            n.close();
          }};
          localStorage.setItem(key, "1");
        }} catch (e) {{
          console.log("Notification error:", e);
        }}
      }});
    }}
    </script>
    """
    components.html(html, height=62, scrolling=False)


def init_db():
    # Remote Supabase schema is created once using supabase_schema.sql.
    return None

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


@st.cache_data(ttl=3600, show_spinner=False)
def extract_filing_text(url):
    """Download and extract text from an NSE filing attachment; never invent missing facts."""
    if not url or not str(url).strip():
        return "", "No attachment URL supplied"
    if PdfReader is None:
        return "", "PDF reader unavailable; install pypdf"
    link = str(url).strip()
    if link.startswith("//"):
        link = "https:" + link
    elif link.startswith("/"):
        link = "https://www.nseindia.com" + link
    if not link.startswith(("http://", "https://")):
        return "", "Unsupported attachment link"
    try:
        session = nse_session()
        response = session.get(link, timeout=25, stream=True)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").lower()
        data = response.content
        if len(data) > 12 * 1024 * 1024:
            return "", "Attachment exceeds 12 MB extraction limit"
        if not (data[:4] == b"%PDF" or "pdf" in content_type or link.lower().split("?")[0].endswith(".pdf")):
            # Some exchange attachments are HTML or plain text rather than PDFs.
            text_body = response.text if hasattr(response, "text") else ""
            cleaned = re.sub(r"<[^>]+>", " ", text_body)
            cleaned = re.sub(r"\s+", " ", cleaned).strip()
            if len(cleaned) > 120:
                return cleaned[:20000], "Extracted from non-PDF attachment"
            return "", f"Attachment is not a readable PDF ({content_type or 'unknown type'})"
        reader = PdfReader(BytesIO(data))
        pages = []
        for page in reader.pages[:35]:
            pages.append(page.extract_text() or "")
        full_text = "\n\n".join(x.strip() for x in pages if x.strip())
        full_text = re.sub(r"[ \t]+", " ", full_text)
        full_text = re.sub(r"\n{3,}", "\n\n", full_text).strip()
        if len(full_text) < 80:
            return "", "PDF appears scanned/image-only or contains too little extractable text"
        return full_text[:30000], f"PDF text extracted ({len(reader.pages)} page(s))"
    except Exception as exc:
        return "", f"Attachment extraction failed: {str(exc)[:180]}"


def filing_facts(text):
    """Extract only explicitly stated filing facts."""
    if not text:
        return {}
    patterns = {
        "Order / Contract Value": r"(?i)(?:order|contract|purchase order|work order)[^.\n]{0,100}?(?:₹|Rs\.?|INR)\s?[\d,]+(?:\.\d+)?\s?(?:crore|cr|lakh|million|billion)?",
        "Customer / Client": r"(?i)(?:customer|client|awarded by|order from|work awarded by)\s*[:\-]?\s*([A-Z0-9][A-Za-z0-9 &.,()/-]{2,100})",
        "Execution / Completion": r"(?i)(?:within|over a period of|execution period|completion period|to be completed in)[^.\n]{0,120}",
        "Nature of Work": r"(?i)(?:scope of work|nature of work|project involves|for supply of|for execution of)[^.\n]{0,180}",
    }
    found = {}
    for label, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            found[label] = re.sub(r"\s+", " ", match.group(0 if label == "Order / Contract Value" else 1 if label == "Customer / Client" else 0)).strip(" :-")
    return found


def fetch_announcements(start_date, end_date):
    payload = fetch_json("corporate-announcements", {
        "index": "equities", "from_date": start_date.strftime("%d-%m-%Y"),
        "to_date": end_date.strftime("%d-%m-%Y")
    })
    rows = []
    for x in list_payload(payload):
        attachment = x.get("attchmntFile") or x.get("attachment") or x.get("url") or ""
        filing_text, filing_status = extract_filing_text(attachment) if attachment else ("", "No attachment URL supplied")
        feed_description = str(x.get("attchmntText") or x.get("details") or x.get("summary") or "").strip()
        combined_description = filing_text or feed_description
        rows.append({
            "Date & Time": parse_dt(x.get("an_dt") or x.get("broadcastDateTime") or x.get("date") or x.get("disseminationDate")),
            "Symbol": str(x.get("symbol") or x.get("Symbol") or "").strip().upper(),
            "Company": x.get("sm_name") or x.get("companyName") or x.get("company") or "",
            "News": str(x.get("desc") or x.get("subject") or x.get("announcement") or "").strip(),
            "Short Description": combined_description,
            "Full Filing Details": filing_text,
            "Filing Extraction Status": filing_status,
            "Source": "NSE Corporate Filing",
            "Source Link": attachment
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
    """Event-aware classification; specific restructuring events take precedence over generic keywords."""
    t = str(text or "").lower()

    if any(x in t for x in ["incorporation of", "incorporated a subsidiary", "incorporation of subsidiary",
                            "step-down subsidiary", "step down subsidiary", "wholly-owned subsidiary",
                            "wholly owned subsidiary", "subsidiary company incorporated"]):
        return "Corporate Restructuring / Subsidiary"
    if any(x in t for x in ["order cancelled", "order cancellation", "contract terminated", "contract cancelled"]):
        return "Order Cancellation"
    if any(x in t for x in ["bagged", "received an order", "receiving of orders", "letter of award",
                            "purchase order", "work order", "order worth", "orders worth", "new order"]):
        return "Order / Contract Wins"
    if any(x in t for x in ["buyback", "buy-back", "buy back"]):
        return "Buyback / Rights / Fund Raise"
    if any(x in t for x in ["bulk deal", "block deal", "short selling"]):
        return "Bulk / Block Deals"
    if any(x in t for x in ["merger", "amalgamation", "demerger", "scheme of arrangement"]):
        return "Merger / Acquisition"
    if any(x in t for x in ["acquired", "acquisition of", "to acquire", "acquires", "stake purchase", "takeover"]):
        return "Merger / Acquisition"

    for cat, words in CATEGORY_RULES.items():
        if any(w in t for w in words):
            return cat
    return "General Corporate News"


def sentiment_impact(text):
    """Conservative sentiment: corporate housekeeping is neutral unless financial impact is explicit."""
    t = str(text or "").lower()

    neutral_events = ["incorporation of", "incorporated a subsidiary", "step-down subsidiary",
                      "step down subsidiary", "wholly-owned subsidiary", "wholly owned subsidiary",
                      "change in registered office", "name change", "change of name",
                      "appointment of", "resignation of", "board meeting"]
    if any(x in t for x in neutral_events) and not any(x in t for x in [
        "investment of", "capital contribution", "acquisition cost", "revenue", "profit", "order worth"]):
        return "Neutral", "Low"

    negative_override = ["order cancelled", "contract terminated", "default", "fraud", "penalty",
                         "fine", "show cause", "insolvency", "bankruptcy", "loss widens",
                         "profit falls", "revenue falls", "rating downgrade", "plant fire"]
    positive_override = ["order win", "bagged", "received an order", "letter of award",
                         "buyback", "bonus issue", "dividend declared", "profit rises",
                         "profit increased", "revenue rises", "rating upgrade", "debt reduced"]
    if any(x in t for x in negative_override):
        return "Negative", "High" if any(x in t for x in ["default", "fraud", "insolvency", "penalty", "fine"]) else "Medium"
    if any(x in t for x in positive_override):
        return "Positive", "High" if any(x in t for x in ["large order", "multi-year", "multi year", "buyback"]) else "Medium"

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
    """Event-aware rule score. It estimates disclosure materiality, not expected share-price movement."""
    category = str(row.get("Category", ""))
    text = f"{row.get('News', '')} {row.get('Short Description', '')}".lower()
    sentiment = str(row.get("Sentiment", "Neutral"))
    value = extract_order_value(text)

    base_scores = {
        "Order / Contract Wins": 34,
        "Order Cancellation": 42,
        "Bulk / Block Deals": 30,
        "Regulatory / Legal / Tax": 38,
        "Bonus / Dividend / Split": 26,
        "Buyback / Rights / Fund Raise": 32,
        "Results / Financial Performance": 34,
        "Merger / Acquisition": 32,
        "Credit Rating": 30,
        "Promoter / Insider / Stake": 28,
        "Expansion / CAPEX / Production": 27,
        "Customer / MNC / Partnership": 24,
        "Government / Policy / Trade": 22,
        "Commodity / Macro / Global": 20,
        "Management / Governance": 18,
        "Corporate Restructuring / Subsidiary": 12,
        "General Corporate News": 10,
    }
    score = base_scores.get(category, 10)
    reasons = [f"Event base: {score}"]

    # Exchange filing improves source confidence, but does not make the event financially material by itself.
    if str(row.get("Source", "")).startswith("NSE"):
        score += 8
        reasons.append("NSE filing +8")

    # Distinguish a real transaction from internal legal-entity housekeeping.
    if category == "Corporate Restructuring / Subsidiary":
        if any(x in text for x in ["investment of", "capital contribution", "investment amount", "project cost"]):
            score += 12
            reasons.append("Capital commitment disclosed +12")
        else:
            score -= 4
            reasons.append("Subsidiary incorporation only -4")

    # Explicit financial amount tiers; no amount means no assumed value.
    if value is not None:
        if value >= 1000:
            bonus = 25
        elif value >= 500:
            bonus = 20
        elif value >= 100:
            bonus = 15
        elif value >= 25:
            bonus = 10
        elif value >= 5:
            bonus = 6
        else:
            bonus = 3
        score += bonus
        reasons.append(f"Disclosed value ₹{value:g}cr +{bonus}")

    if any(x in text for x in ["multi-year", "multi year", "five-year", "5 year", "long-term contract"]):
        score += 8
        reasons.append("Multi-year contract +8")
    if any(x in text for x in ["largest ever", "record order", "record profit", "all-time high"]):
        score += 7
        reasons.append("Record / largest claim +7")
    if any(x in text for x in ["order cancelled", "contract terminated", "default", "fraud", "insolvency"]):
        score += 12
        reasons.append("Severe adverse event +12")
    if any(x in text for x in ["promoter pledge", "pledge invoked", "auditor resignation", "forensic audit"]):
        score += 8
        reasons.append("Governance / pledge risk +8")

    if sentiment == "Positive":
        score += 4
        reasons.append("Positive direction +4")
    elif sentiment == "Negative":
        score += 4
        reasons.append("Negative risk direction +4")

    score = max(0, min(100, int(score)))
    return score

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
    d["Short Description"] = d.apply(
        lambda r: str(r["Short Description"] or r["News"]).strip(), axis=1)
    if "Full Filing Details" not in d:
        d["Full Filing Details"] = ""
    if "Filing Extraction Status" not in d:
        d["Filing Extraction Status"] = "Not applicable for this source"
    d["Full Filing Details"] = d["Full Filing Details"].fillna("").astype(str)
    d["Filing Extraction Status"] = d["Filing Extraction Status"].fillna("").astype(str)
    d["Potential Sector Impact"] = d["News"].apply(
        lambda t: ", ".join([s for s, ws in SECTOR_MAP.items() if any(w in str(t).lower() for w in ws)]) or "Company-specific / verify")
    d["Source Link"] = d["Source Link"].fillna("").astype(str)
    d["Order Value (₹ Cr)"] = d.apply(
        lambda r: extract_order_value(f"{r['News']} {r['Short Description']} {r.get('Full Filing Details', '')}"), axis=1)
    d["Freshness"] = d["Date & Time"].apply(freshness_label)
    d["Impact Score"] = d.apply(impact_score, axis=1)
    d["Materiality"] = d["Impact Score"].apply(materiality_label)
    d["Priority"] = d["Impact Score"].apply(
        lambda score: "P1" if score >= 75 else "P2" if score >= 55 else "P3" if score >= 30 else "P4"
    )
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
    if df.empty:
        return 0
    client = get_supabase()
    if client is None:
        st.error("Supabase connection missing. Configure SUPABASE_URL and SUPABASE_KEY in Streamlit Secrets.")
        return 0
    records = []
    now = datetime.now(IST).isoformat()
    for _, r in df.iterrows():
        records.append({
            "news_id": str(r["News ID"]), "published_at": str(r["Date & Time"]),
            "first_seen": now, "symbol": str(r["Symbol"]), "company": str(r["Company"]),
            "headline": str(r["News"]), "description": str(r["Short Description"]),
            "category": str(r["Category"]), "sentiment": str(r["Sentiment"]),
            "impact": str(r["Impact"]), "priority": str(r["Priority"]),
            "source": str(r["Source"]), "source_url": str(r["Source Link"]),
            "sector_impact": str(r["Potential Sector Impact"]),
            "order_value": None if pd.isna(r.get("Order Value (₹ Cr)")) else str(r.get("Order Value (₹ Cr)")),
            "impact_score": int(r.get("Impact Score", 0)), "freshness": str(r.get("Freshness", ""))
        })
    try:
        client.table("news_history").upsert(records, on_conflict="news_id").execute()
        return len(records)
    except Exception as e:
        st.error(f"Supabase save error: {e}")
        return 0


def load_history(days=30):
    client = get_supabase()
    if client is None:
        return pd.DataFrame()
    cutoff = (datetime.now(IST) - timedelta(days=days)).isoformat()
    try:
        result = client.table("news_history").select("*").gte("first_seen", cutoff).order("published_at", desc=True).limit(3000).execute()
        rows = result.data or []
    except Exception as e:
        st.error(f"Supabase read error: {e}")
        return pd.DataFrame()
    if not rows:
        return pd.DataFrame()
    d = pd.DataFrame(rows).rename(columns={
        "published_at":"Date & Time", "first_seen":"First Seen (IST)", "symbol":"Symbol",
        "company":"Company", "headline":"News", "description":"Short Description",
        "category":"Category", "sentiment":"Sentiment", "impact":"Impact", "priority":"Priority",
        "source":"Source", "source_url":"Source Link", "sector_impact":"Potential Sector Impact",
        "order_value":"Order Value (₹ Cr)", "impact_score":"Impact Score", "freshness":"Freshness",
        "news_id":"News ID"
    })
    # Normalize database timestamps to IST so comparisons and display are consistent.
    d["Date & Time"] = pd.to_datetime(d["Date & Time"], errors="coerce", utc=True).dt.tz_convert(IST)
    if "First Seen (IST)" in d.columns:
        d["First Seen (IST)"] = pd.to_datetime(d["First Seen (IST)"], errors="coerce", utc=True).dt.tz_convert(IST)
    d["Timestamp Check"] = d["Date & Time"].apply(lambda x: "OK" if pd.notna(x) and x <= datetime.now(IST)+timedelta(minutes=10) else "Future timestamp – verify source" if pd.notna(x) else "Missing timestamp")
    d["Materiality"] = pd.to_numeric(d.get("Impact Score", 0), errors="coerce").fillna(0).apply(materiality_label)
    d["Order Value (₹ Cr)"] = pd.to_numeric(d.get("Order Value (₹ Cr)"), errors="coerce")
    return d

def get_background_status():
    client = get_supabase()
    if client is None:
        return None
    try:
        result = client.table("fetch_status").select("*").eq("id", 1).limit(1).execute()
        return (result.data or [None])[0]
    except Exception:
        return None


def market_reaction(symbol, published_at):
    if yf is None or not symbol or symbol == "MARKET": return None, None, "Not applicable"
    try:
        d = pd.Timestamp(published_at)
        start = (d.date() - timedelta(days=5)).isoformat()
        end = (d.date() + timedelta(days=7)).isoformat()
        hist = yf.Ticker(str(symbol)+".NS").history(start=start, end=end, interval="1d", auto_adjust=False)
        if hist.empty: return None, None, "Price data unavailable"
        hist.index = pd.to_datetime(hist.index).date
        event_day = d.date()
        before = hist[hist.index < event_day]
        after = hist[hist.index >= event_day]
        if before.empty or after.empty: return None, None, "Insufficient trading sessions"
        p0 = float(before.iloc[-1]["Close"])
        p1 = float(after.iloc[0]["Close"])
        pct = ((p1/p0)-1)*100 if p0 else None
        vol0 = float(before.iloc[-1]["Volume"])
        vol1 = float(after.iloc[0]["Volume"])
        vr = vol1/vol0 if vol0 else None
        return round(pct, 2), round(vr, 2) if vr is not None else None, "Daily close reaction; not causal proof"
    except Exception as e:
        return None, None, f"Unavailable: {e}"

init_db()

with st.sidebar:
    st.header("Monitoring Controls")
    auto = st.toggle("Auto refresh every 5 minutes", value=True)
    if auto:
        if AUTO_REFRESH_AVAILABLE:
            st_autorefresh(interval=300000, key="news_autorefresh")
        else:
            st.warning("Auto-refresh library unavailable. Add streamlit-autorefresh to requirements.txt.")
    lookback = st.selectbox("News lookback", ["Today", "Last 2 days", "Last 3 days", "Last 7 days"], index=1)
    days = {"Today":0, "Last 2 days":1, "Last 3 days":2, "Last 7 days":6}[lookback]
    include_macro = st.checkbox("Include market-wide macro news", True)
    include_actions = st.checkbox("Include corporate actions", True)
    include_deals = st.checkbox("Include bulk & block deals", True)
    st.caption("Background fetch: GitHub Actions scheduler (5-minute interval). Browser refresh only reloads stored news. Source delays still apply.")

today = datetime.now(IST).date()
start_date = today - timedelta(days=days)
tabs = st.tabs(["🚨 Breaking / P1", "🟢 Positive", "🔴 Negative", "📰 All News", "💹 Deals", "📈 Price Impact", "🗃️ History"])

if "latest_news" not in st.session_state:
    st.session_state["latest_news"] = load_history(max(days + 1, 2))
if "fetch_status" not in st.session_state:
    st.session_state["fetch_status"] = ""
if "browser_alert_queue" not in st.session_state:
    st.session_state["browser_alert_queue"] = []
if "last_successful_fetch" not in st.session_state:
    st.session_state["last_successful_fetch"] = None

def run_fetch():
    pieces, errors = [], []
    try: pieces.append(fetch_announcements(start_date, today))
    except Exception as e: errors.append(f"NSE announcements: {e}")
    if include_actions:
        try: pieces.append(fetch_corporate_actions(start_date, today))
        except Exception as e: errors.append(f"NSE corporate actions: {e}")
    if include_macro:
        try: pieces.append(fetch_market_rss(start_date))
        except Exception as e: errors.append(f"Market RSS: {e}")
    if include_deals:
        for kind in ["Bulk", "Block"]:
            try:
                deals = fetch_deals(start_date, today, kind)
                st.session_state[f"{kind.lower()}_raw"] = deals
                if not deals.empty:
                    symbol_col = next((c for c in deals.columns if str(c).lower() == "symbol"), None)
                    company_col = next((c for c in deals.columns if "company" in str(c).lower()), None)
                    rows = []
                    for _, x in deals.iterrows():
                        rows.append({"Date & Time": parse_dt(x.iloc[0]), "Symbol": x.get(symbol_col, "") if symbol_col else "",
                            "Company": x.get(company_col, "") if company_col else "",
                            "News": f"{kind} Deal: " + " | ".join(f"{k}: {v}" for k,v in x.items()),
                            "Short Description": " | ".join(f"{k}: {v}" for k,v in x.items()),
                            "Source": f"NSE {kind} Deal", "Source Link": ""})
                    pieces.append(pd.DataFrame(rows))
            except Exception as e: errors.append(f"NSE {kind} deals: {e}")
    nonempty = [x for x in pieces if isinstance(x, pd.DataFrame) and not x.empty]
    combined = pd.concat(nonempty, ignore_index=True) if nonempty else pd.DataFrame()
    fresh = enrich(combined)

    # Compare against persistent Supabase history before inserting, so repeat refreshes
    # do not generate duplicate browser alerts.
    existing_ids = set()
    if not fresh.empty:
        stored = load_history(30)
        if not stored.empty and "News ID" in stored:
            existing_ids = set(stored["News ID"].astype(str))

    new_items = fresh[~fresh["News ID"].isin(existing_ids)].copy() if not fresh.empty else pd.DataFrame()
    added = save_history(fresh)

    # Alert on new material or directional items, but avoid routine neutral housekeeping.
    if not new_items.empty:
        alert_candidates = new_items[
            (new_items["Impact Score"] >= 55) |
            (new_items["Sentiment"].isin(["Positive", "Negative"]) &
             new_items["Freshness"].isin(["Fresh (<6h)", "Recent (6–24h)"]))
        ].copy()
        alert_candidates = alert_candidates.sort_values("Impact Score", ascending=False).head(15)
        queue = []
        for _, item in alert_candidates.iterrows():
            symbol = str(item.get("Symbol", "MARKET") or "MARKET")
            headline = str(item.get("News", "New market news"))
            score = int(item.get("Impact Score", 0) or 0)
            sentiment = str(item.get("Sentiment", "Neutral"))
            category = str(item.get("Category", "News"))
            queue.append({
                "id": str(item["News ID"]),
                "title": f"{'🚨 ' if score >= 75 else ''}{symbol}: {headline[:110]}",
                "body": f"{sentiment} | {category} | Impact {score}/100"
            })
        st.session_state["browser_alert_queue"] = queue

    st.session_state["latest_news"] = fresh
    st.session_state["last_successful_fetch"] = datetime.now(IST).strftime("%d-%m-%Y %I:%M:%S %p IST")
    st.session_state["fetch_status"] = (
        f"Fetch complete. Received {len(fresh)} rows; {added} new unique items saved; "
        f"{len(new_items)} newly detected."
    )
    st.session_state["fetch_errors"] = errors

with st.container(border=True):
    left, right = st.columns([2,1])
    left.write(f"**Monitoring window:** {start_date} to {today} (IST)")
    if right.button("🔄 Fetch / Refresh News", type="primary", width='stretch'):
        with st.spinner("Fetching available public news sources…"):
            run_fetch()
    if st.session_state["fetch_status"]:
        st.success(st.session_state["fetch_status"])
    for e in st.session_state.get("fetch_errors", []):
        st.warning(e)

st.subheader("🔔 Browser Notification Center")
st.caption("Enable permission once. New material news saved by the background worker can be alerted on the next app refresh while this app/browser session is open.")

# Always reload persistent rows on every Streamlit rerun. This is a DB read only,
# not a source fetch; the independent GitHub worker performs source collection.
latest = load_history(max(days + 1, 2))
st.session_state["latest_news"] = latest
history = load_history(30)

# Detect newly persisted rows from the independent background worker as well as
# manual fetches. First page load seeds the baseline and does not alert old history.
if not latest.empty and "News ID" in latest.columns:
    current_ids = set(latest["News ID"].dropna().astype(str))
    if "known_news_ids" not in st.session_state:
        st.session_state["known_news_ids"] = current_ids
    else:
        unseen = latest[~latest["News ID"].astype(str).isin(st.session_state["known_news_ids"])].copy()
        st.session_state["known_news_ids"].update(current_ids)
        if not unseen.empty:
            candidates = unseen[
                (pd.to_numeric(unseen["Impact Score"], errors="coerce").fillna(0) >= 55) |
                (unseen["Sentiment"].isin(["Positive", "Negative"]) &
                 unseen["Freshness"].isin(["Fresh (<6h)", "Recent (6–24h)"]))
            ].sort_values("Impact Score", ascending=False).head(15)
            queued = st.session_state.get("browser_alert_queue", [])
            for _, item in candidates.iterrows():
                symbol = str(item.get("Symbol", "MARKET") or "MARKET")
                score = int(item.get("Impact Score", 0) or 0)
                queued.append({
                    "id": str(item["News ID"]),
                    "title": f"{'🚨 ' if score >= 75 else ''}{symbol}: {str(item.get('News', 'New market news'))[:110]}",
                    "body": f"{item.get('Sentiment', 'Neutral')} | {item.get('Category', 'News')} | Impact {score}/100"
                })
            st.session_state["browser_alert_queue"] = queued

render_browser_notifications(st.session_state.get("browser_alert_queue", []))
st.session_state["browser_alert_queue"] = []
if st.session_state.get("last_successful_fetch"):
    st.caption(f"Last successful fetch: {st.session_state['last_successful_fetch']}")

background_status = get_background_status()
if background_status:
    last_ok = background_status.get("last_success") or "No successful background run yet"
    last_attempt = background_status.get("last_attempt") or "Not started"
    a, b, c = st.columns(3)
    a.metric("Background fetch last success", str(last_ok)[:19].replace("T", " "))
    b.metric("Last worker attempt", str(last_attempt)[:19].replace("T", " "))
    c.metric("Rows seen in last run", int(background_status.get("rows_seen") or 0))
    source_errors = background_status.get("new_source_errors") or []
    if source_errors:
        with st.expander("Background source warnings"):
            for source_error in source_errors:
                st.warning(str(source_error))
else:
    st.info("Background worker status கிடைக்கவில்லை. முதலில் GitHub Actions workflow-ஐ ஒருமுறை Run செய்யவும்.")

def show_news(df, key):
    if df.empty:
        st.info("No matching items in the currently fetched data.")
        return

    st.caption(f"{len(df)} news item(s) | Short headline + order value / brief description.")
    ordered = df.sort_values(["Impact Score", "Date & Time"], ascending=[False, False])

    for n, (_, row) in enumerate(ordered.iterrows()):
        symbol = str(row.get("Symbol", "") or "MARKET")
        title = str(row.get("News", "") or "News update").strip()
        published = row.get("Date & Time")
        pub_text = published.strftime("%d-%m-%Y %I:%M %p IST") if pd.notna(published) else "Time unavailable"
        priority = str(row.get("Priority", "P3"))
        sentiment = str(row.get("Sentiment", "Neutral"))
        value_cr = row.get("Order Value (₹ Cr)")
        short_desc = re.sub(r"\\s+", " ", str(row.get("Short Description", "") or "").strip())

        # Keep the card compact: do not expand or print the complete filing text.
        with st.container(border=True):
            c1, c2, c3 = st.columns([2.2, 0.8, 1])
            c1.markdown(f"**{symbol}** · {row.get('Company', '')}")
            c2.markdown(f"**{priority}**")
            c3.markdown(f"**{sentiment}**")
            st.markdown(f"**{title[:180]}**")

            if pd.notna(value_cr):
                st.markdown(f"**Order / Deal Value:** ₹{float(value_cr):,.2f} Cr")
            elif short_desc:
                st.write(short_desc[:240] + ("…" if len(short_desc) > 240 else ""))
            else:
                st.caption("Short description / order value not available in source.")

            st.caption(
                f"{row.get('Category', 'News')}  ·  {pub_text}  ·  "
                f"Impact {int(row.get('Impact Score', 0) or 0)}/100  ·  "
                f"{row.get('Freshness', 'Unknown')}"
            )
            link = str(row.get("Source Link", "") or "")
            source = str(row.get("Source", "Source unavailable"))
            if link.startswith("http"):
                st.markdown(f"Source: [{source}]({link})")
            else:
                st.caption(f"Source: {source}")

    st.download_button(
        "Download CSV",
        df.to_csv(index=False).encode("utf-8-sig"),
        f"{key}.csv",
        "text/csv",
        key=f"dl_{key}"
    )

with tabs[0]:
    st.subheader("Breaking News & P1 Priority")
    if not latest.empty:
        p1 = latest[(latest["Priority"] == "P1") & (latest["Timestamp Check"] == "OK")]
        now = datetime.now(IST)
        # Newly observed items are flagged using the current fetch batch time window.
        if not p1.empty:
            st.error(f"{len(p1)} high-priority item(s). Read the source filing before reacting.")
        show_news(p1, "nse_p1_breaking_news")
    else: st.info("Fetch / Refresh News அழுத்துங்கள். P1 means keyword-screened high priority, not confirmed price impact.")

with tabs[1]:
    st.subheader("Top Positive News")
    positive = latest[(latest["Sentiment"] == "Positive") & (latest["Timestamp Check"] == "OK")].copy() if not latest.empty else pd.DataFrame()
    p_priority = st.multiselect(
        "Positive News Priority Filter",
        ["P1", "P2", "P3", "P4"],
        default=["P1", "P2", "P3", "P4"],
        key="positive_priority_filter"
    )
    if not positive.empty:
        positive = positive[positive["Priority"].isin(p_priority)]
    show_news(positive, "nse_positive_news")

with tabs[2]:
    st.subheader("Top Negative / Risk News")
    negative = latest[(latest["Sentiment"] == "Negative") & (latest["Timestamp Check"] == "OK")].copy() if not latest.empty else pd.DataFrame()
    n_priority = st.multiselect(
        "Negative News Priority Filter",
        ["P1", "P2", "P3", "P4"],
        default=["P1", "P2", "P3", "P4"],
        key="negative_priority_filter"
    )
    if not negative.empty:
        negative = negative[negative["Priority"].isin(n_priority)]
    show_news(negative, "nse_negative_news")

with tabs[3]:
    st.subheader("All Captured News")
    if not latest.empty:
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("News items", len(latest))
        c2.metric("Positive", int((latest["Sentiment"]=="Positive").sum()))
        c3.metric("Negative", int((latest["Sentiment"]=="Negative").sum()))
        c4.metric("P1 high priority", int((latest["Priority"]=="P1").sum()))
        m1, m2, m3 = st.columns(3)
        m1.metric("Critical / High", int(latest["Materiality"].isin(["Critical", "High"]).sum()))
        m2.metric("Fresh (<6h)", int((latest["Freshness"] == "Fresh (<6h)").sum()))
        m3.metric("Order value found", int(latest["Order Value (₹ Cr)"].notna().sum()))
        cats = sorted(latest["Category"].dropna().unique().tolist())
        selected = st.multiselect("Filter categories", cats, default=cats)
        show_news(latest[latest["Category"].isin(selected)], "nse_all_news")
        flagged = latest[latest["Timestamp Check"] != "OK"]
        if not flagged.empty:
            with st.expander(f"Timestamp checks required ({len(flagged)})"):
                st.dataframe(flagged[["Date & Time","First Seen (IST)","Symbol","News","Timestamp Check","Source"]],
                             width='stretch', hide_index=True)
    else: st.info("No fetched news.")

with tabs[4]:
    st.subheader("Bulk & Block Deal Reports")
    for kind in ["bulk","block"]:
        st.markdown(f"**{kind.title()} Deals**")
        raw = st.session_state.get(f"{kind}_raw", pd.DataFrame())
        if isinstance(raw,pd.DataFrame) and not raw.empty:
            st.dataframe(raw, width='stretch', hide_index=True)
        else:
            st.caption("No deal records returned in the latest fetch, or the free endpoint was unavailable.")

with tabs[5]:
    st.subheader("News vs Stock Price / Volume Reaction")
    if latest.empty:
        st.info("Fetch news first.")
    else:
        eligible = latest[latest["Symbol"].astype(str).str.len().gt(0) & (latest["Symbol"] != "MARKET")]
        if eligible.empty:
            st.info("No stock-specific news available for price reaction.")
        else:
            idx = st.selectbox("Choose news item", eligible.index,
                format_func=lambda i: f"{eligible.loc[i,'Symbol']} | {str(eligible.loc[i,'News'])[:100]}")
            item = eligible.loc[idx]
            if st.button("Calculate daily price & volume reaction"):
                pct, vr, note = market_reaction(item["Symbol"], item["Date & Time"])
                a,b,c = st.columns(3)
                a.metric("First available daily price reaction", f"{pct:+.2f}%" if pct is not None else "N/A")
                b.metric("Volume vs previous session", f"{vr:.2f}x" if vr is not None else "N/A")
                c.metric("Interpretation", "See note")
                st.caption(note)
                st.caption("This is an approximate daily session comparison, not proof that the news caused the move.")

with tabs[6]:
    st.subheader("30-Day Captured News History")
    st.caption("Duplicate detection uses a unique fingerprint of symbol, publication timestamp, headline and source.")
    if not history.empty:
        st.metric("Stored unique news items", len(history))
        # load_history() standardizes database fields to display names (e.g. Symbol).
        stock_options = ["All stocks"] + sorted([x for x in history["Symbol"].dropna().astype(str).unique() if x and x != "MARKET"])
        stock_filter = st.selectbox("Stock-wise history", stock_options)
        if stock_filter != "All stocks":
            history = history[history["Symbol"] == stock_filter]
        st.dataframe(history, width='stretch', hide_index=True)
        st.download_button("Download 30-day history CSV", history.to_csv(index=False).encode("utf-8-sig"),
                           "nse_news_history.csv", "text/csv")
    else:
        st.info("History will populate after the first successful fetch. Streamlit Cloud local storage may reset after app rebuild/redeploy; use an external database for durable long-term history.")

with st.expander("Coverage & limitations"):
    st.markdown("""
- Auto refresh reruns the app every five minutes only while the app/session is active.\n- Browser notifications require permission and the app/browser session to remain active; mobile browsers may restrict background delivery.\n- Notification deduplication uses browser localStorage and news fingerprints stored in SQLite.
- News history and duplicate detection are stored in Supabase when credentials and the required tables are configured.
- The local SQLite connection is retained only as a legacy helper; V4.0 history reads/writes use Supabase.
- Free NSE endpoints and RSS feeds may be delayed, incomplete, blocked, or change schema.
- Sentiment, impact score, materiality and sector mapping are transparent keyword/rule-based triage, not a trained AI model or price prediction.
- NSE attachment PDFs are downloaded where available and up to 35 pages / 30,000 characters are text-extracted; scanned PDFs may not yield text.
- Filing fact labels are regex-assisted excerpts from extracted source text, not verified AI interpretation. Check the original filing before acting.
- Order value extraction only detects explicit amounts in supported formats; missing value does not mean the order has no value.
- Freshness is calculated from the publication timestamp: under 6 hours, 6–24 hours, or over 24 hours.
- Price reaction uses daily Yahoo Finance candles and is not causal attribution or intraday execution data.
- A P1 tag means potentially material text was detected; it does not mean the stock will rise or fall. Future-dated or missing timestamps are excluded from positive/negative/P1 ranking and remain visible in All News for audit.\n- Publication time and first-detected time are stored separately; first-seen preservation depends on the Supabase upsert/schema strategy.
- No free tool can promise zero missed news. For stronger coverage, add BSE/company filings and licensed news feeds.
    """)
    st.markdown("[NSE Corporate Filings](https://www.nseindia.com/companies-listing/corporate-filings-announcements) · [BSE Announcements](https://www.bseindia.com/corporates/ann.html)")

st.divider()
st.caption("NSE V4.1 | Supabase history + corrected history filters + IST timestamp handling. Validate source filings and data freshness before making a trading decision.")
