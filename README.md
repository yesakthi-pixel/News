# NSE V3.1 Market News Intelligence

News-only Streamlit app for NSE-listed equities:
- NSE corporate announcements
- NSE corporate actions (bonus, dividend, split, rights, buyback where reported)
- NSE bulk and block deals
- Supplementary market-wide macro/policy RSS headlines
- Top positive / top negative / all news views
- Short description, Tamil summary, category, sentiment, impact and source link

Run:
```bash
pip install -r requirements.txt
streamlit run app.py
```

Limitations:
- Free public feeds are not guaranteed complete or real-time.
- NSE may change endpoint parameters/schema or block automated access.
- BSE filings, all company websites, paid wires and all global news are not fully ingested.
- Sentiment and impact are preliminary keyword-based classifications, not verified AI judgments.
- Verify original filings before trading.
