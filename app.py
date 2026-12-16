def market_reaction(symbol, published_at):
    if yf is None or not symbol or symbol == "MARKET":
        return None, None, "Not applicable"

    try:
        d = pd.Timestamp(published_at)

        if pd.isna(d):
            return None, None, "Invalid publication date"

        start = (d.date() - timedelta(days=5)).isoformat()
        end = (d.date() + timedelta(days=7)).isoformat()

        hist = yf.Ticker(
            str(symbol) + ".NS"
        ).history(
            start=start,
            end=end,
            interval="1d",
            auto_adjust=False
        )

        if hist.empty:
            return None, None, "Price data unavailable"

        hist.index = pd.to_datetime(hist.index).date

        event_day = d.date()

        before = hist[hist.index < event_day]
        after = hist[hist.index >= event_day]

        if before.empty or after.empty:
            return None, None, "Insufficient trading sessions"

        p0 = float(before.iloc[-1]["Close"])
        p1 = float(after.iloc[0]["Close"])

        pct = ((p1 / p0) - 1) * 100 if p0 else None

        vol0 = float(before.iloc[-1]["Volume"])
        vol1 = float(after.iloc[0]["Volume"])

        vr = vol1 / vol0 if vol0 else None

        return (
            round(pct, 2),
            round(vr, 2) if vr is not None else None,
            "Daily close reaction; not causal proof"
        )

    except Exception as e:
        return None, None, f"Unavailable: {e}"
