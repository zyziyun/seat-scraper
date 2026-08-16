# seat-scraper

Captures UCLA enrollment snapshots and POSTs them to the Bruin Seat Watch ingest
API. Runs every 15 minutes from GitHub Actions.

This is a separate repo from the web app on purpose. It holds `INGEST_TOKEN` and
never sees the database credentials, so a leak here cannot drop your tables.

## Run

```bash
pip install -r requirements.txt

# generated data, printed, no network at all
python scraper.py --mock --dry-run

# generated data, posted to a running app
API_BASE=http://localhost:3000 INGEST_TOKEN=local-dev-token python scraper.py --mock

# the real thing, once fetch_real is implemented
python scraper.py --term 26F --subjects "COM SCI,MATH"
```

## Why the real fetch is a stub

`fetch_real()` raises `NotImplementedError`. That is the assignment, not an
oversight.

The UCLA Schedule of Classes at https://sa.ucla.edu/ro/public/soc is a
JavaScript app, so fetching the page HTML gives you an empty shell. The seat
counts arrive over separate XHR requests that have to be found by hand, once:

1. Open the site in Chrome, open DevTools, Network tab, filter to Fetch/XHR
2. Pick a term and a subject area, click into a course
3. Find the request that returns seat counts. It is usually under
   `/ro/public/soc/Results/` and returns an HTML fragment rather than JSON
4. Record the URL, every query parameter, and a sample response in `NOTES.md`
5. Then fill in `fetch_real()`

Do the investigation before writing any parsing code. An hour in the network tab
saves a day of guessing.

## Scraping rules, not optional

- Read and honour `robots.txt`
- At most 1 request per second, `time.sleep(REQUEST_DELAY_SECONDS)` between every
  request
- Send a real `User-Agent` with a contact email, set via `SCRAPER_USER_AGENT`
- Reuse one `requests.Session()` so connections are pooled
- Never request anything behind a login
- If UCLA asks you to stop, stop

Getting blocked by your own university for hammering their server is a bad story
to tell in an interview.

## Scheduling

`.github/workflows/scrape.yml` runs on a 15 minute cron. Two things that will
bite you:

- **GitHub disables scheduled workflows after 60 days with no repo activity.**
  The only warning is one email. If the data quietly stops, check this first.
- **Scheduled runs are best effort.** Delays of 10 to 30 minutes are normal under
  load. Never assume an even 15 minute grid. Trust `captured_at` from the
  scraper, which is why the scraper stamps it rather than the server.

Repository secrets required, under Settings, Secrets and variables, Actions:

- `API_BASE`, for example `https://bruin-seat-watch.vercel.app`
- `INGEST_TOKEN`, matching the value in Vercel
- `SCRAPER_USER_AGENT`, optional

Test with `workflow_dispatch` before trusting the schedule. The workflow includes
it for exactly that reason.

## Failure handling

A scrape returning zero sections exits non zero, which turns the GitHub Actions
run red. An empty result is almost always a broken scraper, not an empty
university, and a silent zero is how you discover three weeks later that you have
no data.
