
import os
import re
import hashlib
import logging
import csv
import io

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import quote

import requests
import feedparser
from supabase import create_client

IST = ZoneInfo("Asia/Kolkata")

NSE_HOME = "https://www.nseindia.com"
NSE_API = NSE_HOME + "/api"

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

DB = create_client(SUPABASE_URL, SUPABASE_KEY)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

POS = [
    "order win", "bagging", "received order", "new order",
    "contract", "agreement", "partnership", "approval",
    "commissioned", "expansion", "profit rises",
    "revenue rises", "dividend", "bonus", "buyback",
    "upgrade", "debt reduced", "commercial production"
]

NEG = [
    "default", "fraud", "penalty", "fine", "show cause",
    "insolvency", "bankruptcy", "loss widens", "profit falls",
    "revenue falls", "downgrade", "shutdown", "suspension",
    "investigation", "raid", "litigation", "cancelled",
    "rating downgrade", "accident", "regulatory action"
]

CATS = {
    "Bulk / Block Deals": ["bulk deal", "block deal"],
    "Order / Contract Wins": [
        "order", "contract", "work order",
        "letter of award", "bagging"
    ],
    "Customer / Partnership": [
        "customer", "client", "agreement", "partnership", "mou"
    ],
    "Bonus / Dividend / Split": [
        "bonus", "dividend", "split"
    ],
    "Results / Financial Performance": [
        "results", "profit", "revenue", "ebitda", "loss"
    ],
    "Expansion / CAPEX": [
        "capex", "expansion", "capacity", "commissioned", "new plant"
    ],
    "Regulatory / Legal": [
        "sebi", "rbi", "penalty", "fine",
        "fraud", "court", "investigation", "default"
    ],
    "Market / Macro": [
        "crude oil", "rupee", "inflation",
        "tariff", "federal reserve"
    ]
}


def safe_float(value, default=None):
    """Safely convert optional numeric values."""
    if value is None:
        return default

    try:
        raw = str(value).strip()
        if not raw:
            return default

        raw = raw.replace(",", "")
        return float(raw)

    except (ValueError, TypeError, OverflowError):
        return default


def safe_int(value, default=0):
    number = safe_float(value, None)
    if number is None:
        return default
    return int(number)


def nse_session():
    session = requests.Session()

    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/124 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
        "Referer": NSE_HOME + "/",
        "Accept-Language": "en-US,en;q=0.9"
    })

    session.get(NSE_HOME, timeout=20)
    return session


def nse_json(path, params):
    session = nse_session()

    response = session.get(
        NSE_API + "/" + path,
        params=params,
        timeout=30
    )

    response.raise_for_status()
    return response.json()


def payload_list(payload):
    if isinstance(payload, list):
        return payload

    if isinstance(payload, dict):
        for key in ("data", "records", "rows", "result"):
            if isinstance(payload.get(key), list):
                return payload[key]

    return []


def dt(value):
    if not value:
        return datetime.now(IST)

    try:
        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            return result.replace(tzinfo=IST)

        return result.astimezone(IST)

    except Exception:
        pass

    for fmt in (
        "%d-%b-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%d-%b-%Y",
        "%Y-%m-%d"
    ):
        try:
            return datetime.strptime(
                str(value), fmt
            ).replace(tzinfo=IST)
        except Exception:
            continue

    return datetime.now(IST)


def classify(head, desc, source):
    text = (head + " " + desc).lower()

    category = next(
        (
            key for key, terms in CATS.items()
            if any(word in text for word in terms)
        ),
        "General Corporate News"
    )

    sentiment = (
        "Positive"
        if any(word in text for word in POS)
        else "Negative"
        if any(word in text for word in NEG)
        else "Neutral"
    )

    score = 25

    if sentiment != "Neutral":
        score += 20

    if any(word in text for word in [
        "100 crore", "500 crore", "1000 crore",
        "multi-year", "multi year", "mega", "large order"
    ]):
        score += 25

    if any(word in text for word in [
        "bonus", "dividend", "buyback", "fraud",
        "default", "insolvency", "sebi", "rbi", "block deal"
    ]):
        score += 20

    score = min(score, 100)

    priority = (
        "P1" if score >= 75
        else "P2" if score >= 55
        else "P3" if score >= 30
        else "P4"
    )

    return category, sentiment, score, priority


def order_value(text):
    match = re.search(
        r"(?:₹|rs\.?|inr)\s*"
        r"([\d,]+(?:\.\d+)?)\s*"
        r"(crore|cr|lakh|million|billion)?",
        str(text or "").lower()
    )

    if not match:
        return None

    number = safe_float(match.group(1))

    if number is None:
        return None

    unit = (match.group(2) or "crore").lower()

    value = (
        number / 100 if unit == "lakh"
        else number * 100 if unit == "billion"
        else number / 10 if unit == "million"
        else number
    )

    return str(round(value, 2))


def row(
    head,
    desc,
    symbol="MARKET",
    company="",
    published=None,
    source="",
    url=""
):
    head = str(head or "").strip()

    desc = re.sub(
        r"<[^>]+>",
        " ",
        str(desc or "")
    ).strip()

    if not head:
        return None

    published = dt(published)

    category, sentiment, score, priority = classify(
        head, desc, source
    )

    news_id = hashlib.sha256(
        "|".join([
            symbol,
            str(published),
            head,
            source
        ]).encode()
    ).hexdigest()

    age = (
        datetime.now(IST) - published
    ).total_seconds() / 3600

    freshness = (
        "Fresh (<6h)" if age < 6
        else "Recent (6–24h)" if age < 24
        else "Older (>24h)"
    )

    return {
        "news_id": news_id,
        "published_at": published.isoformat(),
        "first_seen": datetime.now(IST).isoformat(),
        "symbol": symbol,
        "company": company,
        "headline": head,
        "description": desc[:2000],
        "category": category,
        "sentiment": sentiment,
        "impact": (
            "High" if score >= 55
            else "Medium" if score >= 30
            else "Low"
        ),
        "priority": priority,
        "source": source,
        "source_url": url,
        "sector_impact": "Verify company / sector exposure",
        "order_value": order_value(head + " " + desc),
        "impact_score": score,
        "freshness": freshness
    }


def fetch_nse_announcements(start, today, rows, errors):
    try:
        payload = nse_json(
            "corporate-announcements",
            {
                "index": "equities",
                "from_date": start.strftime("%d-%m-%Y"),
                "to_date": today.strftime("%d-%m-%Y")
            }
        )

        for item in payload_list(payload):
            try:
                if not isinstance(item, dict):
                    continue

                news = row(
                    item.get("desc")
                    or item.get("subject")
                    or item.get("announcement"),

                    item.get("attchmntText")
                    or item.get("details")
                    or item.get("summary"),

                    str(item.get("symbol") or "").upper(),

                    item.get("sm_name")
                    or item.get("companyName")
                    or "",

                    item.get("an_dt")
                    or item.get("broadcastDateTime")
                    or item.get("date"),

                    "NSE Corporate Filing",

                    item.get("attchmntFile")
                    or item.get("url")
                    or ""
                )

                if news:
                    rows.append(news)

            except Exception as error:
                logging.warning(
                    "NSE announcement row skipped: %s",
                    error
                )

    except Exception as error:
        errors.append("NSE announcements: " + str(error))


def fetch_corporate_actions(start, today, rows, errors):
    try:
        payload = nse_json(
            "corporates-corporateActions",
            {
                "index": "equities",
                "from_date": start.strftime("%d-%m-%Y"),
                "to_date": today.strftime("%d-%m-%Y")
            }
        )

        for item in payload_list(payload):
            try:
                if not isinstance(item, dict):
                    continue

                news = row(
                    item.get("subject")
                    or item.get("purpose")
                    or "Corporate Action",

                    item.get("purpose")
                    or item.get("details"),

                    str(item.get("symbol") or "").upper(),

                    item.get("companyName")
                    or item.get("company")
                    or "",

                    item.get("exDate")
                    or item.get("date"),

                    "NSE Corporate Action",
                    ""
                )

                if news:
                    rows.append(news)

            except Exception as error:
                logging.warning(
                    "Corporate action row skipped: %s",
                    error
                )

    except Exception as error:
        errors.append("NSE actions: " + str(error))


def fetch_deals(start, today, rows, errors):
    try:
        session = nse_session()

        for kind in ("bulk_deals", "block_deals"):
            try:
                params = {
                    "optionType": kind,
                    "from": start.strftime("%d-%m-%Y"),
                    "to": today.strftime("%d-%m-%Y"),
                    "csv": "true"
                }

                response = session.get(
                    NSE_API + "/historicalOR/bulk-block-short-deals",
                    params=params,
                    timeout=30
                )

                response.raise_for_status()

                for item in csv.DictReader(
                    io.StringIO(response.text)
                ):
                    try:
                        symbol = (
                            item.get("Symbol")
                            or item.get("symbol")
                            or ""
                        )

                        detail = " | ".join(
                            f"{key}: {value}"
                            for key, value in item.items()
                            if value
                        )

                        news = row(
                            kind.replace("_", " ").title()
                            + " – " + symbol,

                            detail,

                            symbol,

                            item.get("Company")
                            or item.get("company")
                            or "",

                            item.get("Date")
                            or item.get("date"),

                            "NSE " + kind.replace("_", " ").title(),
                            ""
                        )

                        if news:
                            rows.append(news)

                    except Exception as error:
                        logging.warning(
                            "Deal row skipped: %s",
                            error
                        )

            except Exception as error:
                errors.append(
                    "NSE " + kind + ": " + str(error)
                )

    except Exception as error:
        errors.append("NSE deals: " + str(error))


def fetch_rss(start, rows, errors):
    queries = [
        "India stock market RBI policy SEBI government regulation",
        "India stock market trade tariff import export duty",
        "India crude oil rupee inflation interest rate market impact",
        "India sector stocks government order policy news"
    ]

    for query in queries:
        try:
            feed = feedparser.parse(
                "https://news.google.com/rss/search?q="
                + quote(query)
                + "&hl=en-IN&gl=IN&ceid=IN:en"
            )

            for entry in feed.entries:
                try:
                    published = dt(entry.get("published"))

                    if published.date() < start:
                        continue

                    news = row(
                        entry.get("title"),
                        entry.get("summary"),
                        "MARKET",
                        "India / Global Market",
                        published,
                        "Google News RSS",
                        entry.get("link", "")
                    )

                    if news:
                        rows.append(news)

                except Exception as error:
                    logging.warning(
                        "RSS entry skipped: %s",
                        error
                    )

        except Exception as error:
            errors.append("RSS: " + str(error))


def fetch_all():
    today = datetime.now(IST).date()
    start = today - timedelta(days=2)

    rows = []
    errors = []

    fetch_nse_announcements(start, today, rows, errors)
    fetch_corporate_actions(start, today, rows, errors)
    fetch_deals(start, today, rows, errors)
    fetch_rss(start, rows, errors)

    unique = {
        item["news_id"]: item
        for item in rows
    }

    data = list(unique.values())

    if data:
        for index in range(0, len(data), 400):
            batch = data[index:index + 400]

            DB.table("news_history").upsert(
                batch,
                on_conflict="news_id"
            ).execute()

    now = datetime.now(IST).isoformat()

    DB.table("fetch_status").upsert(
        {
            "id": 1,
            "last_attempt": now,
            "last_success": now if not errors else None,
            "rows_seen": len(data),
            "new_source_errors": errors,
            "worker": "github-actions"
        },
        on_conflict="id"
    ).execute()

    logging.info(
        "Rows seen=%s; source errors=%s",
        len(data),
        errors
    )

    if errors:
        logging.warning(
            "Some sources failed: %s",
            errors
        )


if __name__ == "__main__":
    fetch_all()
