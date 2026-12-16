# NSE V3.2 Market News Intelligence

## Run
```bash
pip install -r requirements.txt
streamlit run app.py
```

## New features
- Optional 5-minute auto-refresh while the app session is active
- SQLite duplicate detection using a stable news fingerprint
- Local 30-day captured-news history and CSV export
- P1 high-priority / breaking-news screening
- Positive and negative news tabs
- Bulk and block deal data panels (if NSE public endpoint responds)
- Selected stock daily price and volume reaction lookup via Yahoo Finance

## Important limitations
- Auto-refresh does not guarantee source updates or alert delivery when the app is closed.
- SQLite history is local to the Streamlit runtime. Streamlit Cloud may reset local files on rebuild/redeploy; durable history needs an external database.
- Free public endpoints/RSS are not complete or guaranteed real-time. No system can promise zero missed news.
- Sentiment, priority and sector mapping are keyword-based triage, not trained AI or verified causal analysis.
- Price reaction uses daily bars and cannot prove news caused the move.
- Verify all material items against original NSE/BSE/company filings.
