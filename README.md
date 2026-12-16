# NSE V3.3 Market News Intelligence

## Run
```bash
pip install -r requirements.txt
streamlit run app.py
```

## V3.3 updates
- News cards with headline, short description, category, sentiment, impact, Tamil summary and source link
- Publication timestamp separated from first-detected timestamp
- Naive exchange timestamps are interpreted as IST; timezone-aware timestamps are converted to IST
- Future/missing timestamp flags; such items are excluded from Positive / Negative / P1 ranking pending verification
- Duplicate headline fingerprinting within a fetch
- Stock-wise history filter
- Retains optional 5-minute refresh, SQLite history, deals and daily price reaction

## Limitations
- Free public sources cannot guarantee complete or real-time news coverage.
- SQLite on Streamlit Cloud may be reset on redeploy/rebuild; durable history needs external database.
- Sentiment and priority are keyword-based triage, not verified AI judgments.
- Price reaction is approximate daily movement and does not prove news causation.
