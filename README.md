# NSE News Scanner V4.0 — Background Fetch

## What this package does
- GitHub Actions runs `background_fetcher.py` on a 5-minute cron, even when the Streamlit browser is closed.
- Worker fetches NSE corporate announcements, corporate actions, bulk/block deal data, and Google News RSS.
- Supabase stores normalized rows with `news_id` as the deduplication key.
- Streamlit app reads persistent rows from Supabase. The browser refresh only reloads stored news; it is not responsible for background fetching.
- Existing short headline, order-value/brief-description cards, positive/negative priority filters, and price-reaction tab are retained.

## Setup (one time)
1. Create a Supabase project.
2. Open Supabase SQL Editor and run `supabase_schema.sql`.
3. In Supabase Project Settings → API, copy Project URL, anon/publishable key, and service-role/secret key.
4. In your GitHub repository, add these Actions secrets:
   - `SUPABASE_URL` = Project URL
   - `SUPABASE_SERVICE_ROLE_KEY` = service-role key (never put this in app code or Streamlit secrets)
5. Commit/push `.github/workflows/news_fetch.yml` and `background_fetcher.py` to the same GitHub repository connected to Streamlit.
6. In Streamlit Community Cloud → App → Settings → Secrets, add:

```toml
SUPABASE_URL = "https://YOUR_PROJECT.supabase.co"
SUPABASE_KEY = "YOUR_SUPABASE_ANON_OR_PUBLISHABLE_KEY"
```

7. Replace the deployed app entrypoint with `NSE_V4_0_Background_News_Scanner.py` (rename to `app.py` if your deployment entrypoint is `app.py`). Merge `requirements_v4.txt` into your repository's `requirements.txt`.
8. In GitHub → Actions, enable workflows and run **NSE News Background Fetch** once manually. Check the run logs and Supabase `fetch_status` row.

## Important limitations
- GitHub scheduled workflows are best-effort, not guaranteed to start at the exact second/minute. A 5-minute cron is a requested cadence; GitHub may delay or skip a run during service load/maintenance.
- NSE public endpoints and RSS can be delayed, blocked, rate-limited, or change format. This cannot guarantee every news item or real-time delivery.
- The worker records source errors in `fetch_status`; a successful workflow does not mean every upstream source returned data.
- Supabase free-tier limits and GitHub Actions usage limits apply.
- Do not expose the Supabase service-role key in Streamlit app secrets or public repository. Only the frontend anon/publishable key belongs in Streamlit Secrets.
- The app's browser notification permission still only works while the browser/app is open. Background collection works while it is closed; push notifications to a closed browser are a separate feature and are not included in this V4.0 package.
