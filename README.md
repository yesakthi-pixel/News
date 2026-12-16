# NSE V3.0 News Only Scanner

## Run locally / Replit
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Included
- NSE EQ symbol master loading (all available equity symbols)
- NSE corporate announcements fetch attempt for today + previous day (configurable last 3/7 days)
- News category, keyword sentiment, impact and Tamil summary
- CSV export
- Selected-stock Google News RSS lookup
- Approximate daily price / volume reaction for selected-stock headlines

## Limitations
- Free endpoints can block requests, change schema, or be delayed.
- All-stock feed coverage depends on what NSE publishes; not every stock has news daily.
- Keyword sentiment is a baseline rule engine, not a trained AI model.
- Tamil summary is a template, not full AI translation.
- Yahoo Finance daily reaction is approximate and does not prove causation.
- No live order book, bulk deal, block deal or technical scanner is included: this is News Only.
