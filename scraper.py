"""
Bruin Seat Watch scraper.

Captures one enrollment snapshot for a set of UCLA sections and POSTs them to
the Bruin Seat Watch ingest API. Runs on a schedule from GitHub Actions.

Three modes:

    python scraper.py --mock --dry-run
        Generate fake sections and print them. No network at all. Use this to
        see the data shape before you have touched the real site.

    python scraper.py --mock
        Generate fake sections and POST them to the API. Use this to prove the
        whole pipeline works end to end before the real scraping exists.

    python scraper.py --term 26F --subjects "COM SCI,MATH"
        The real thing. NOT IMPLEMENTED YET on purpose. See fetch_real() below.

Why the real fetch is a stub: the UCLA Schedule of Classes is a JavaScript app,
so the endpoints have to be discovered from the browser network tab. That
discovery is the first real task, and it has to be done by a human once.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Iterable

import requests

SOC_BASE = "https://sa.ucla.edu/ro/public/soc"

# Identify yourself. A scraper with no contact address is the kind that gets
# blocked, and being blocked by your own university is a bad interview story.
USER_AGENT = os.environ.get(
    "SCRAPER_USER_AGENT",
    "BruinSeatWatch/0.1 (student project; contact: mikeltchan@gmail.com)",
)

# One request per second, minimum. Slower is fine. Faster is not.
REQUEST_DELAY_SECONDS = 1.0


@dataclass
class Snapshot:
    capturedAt: str
    term: str
    classId: str
    subjectCode: str
    subjectName: str
    courseNumber: str
    courseTitle: str
    activity: str
    instructor: str | None
    seatsTotal: int
    seatsTaken: int
    waitlistTotal: int
    waitlistTaken: int
    status: str


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------
# Mock source
# --------------------------------------------------------------------------

MOCK_CATALOG = [
    ("COM SCI", "Computer Science", "31", "Introduction to Computer Science I", 400),
    ("COM SCI", "Computer Science", "32", "Introduction to Computer Science II", 350),
    ("COM SCI", "Computer Science", "M51A", "Logic Design of Digital Systems", 180),
    ("COM SCI", "Computer Science", "M148", "Introduction to Data Science", 150),
    ("MATH", "Mathematics", "115A", "Linear Algebra", 120),
    ("MATH", "Mathematics", "170E", "Introduction to Probability", 200),
    ("STATS", "Statistics", "20", "Introduction to Statistical Programming with R", 160),
]


def fetch_mock(term: str) -> list[Snapshot]:
    out = []
    captured = now_iso()
    for i, (code, name, number, title, seats) in enumerate(MOCK_CATALOG):
        taken = min(seats, int(seats * random.uniform(0.75, 1.0)))
        full = taken >= seats
        out.append(
            Snapshot(
                capturedAt=captured,
                term=term,
                classId=str(100000 + i),
                subjectCode=code,
                subjectName=name,
                courseNumber=number,
                courseTitle=title,
                activity="Lec 1",
                instructor=None,
                seatsTotal=seats,
                seatsTaken=taken,
                waitlistTotal=40,
                waitlistTaken=random.randint(0, 25) if full else 0,
                status="Waitlist" if full else "Open",
            )
        )
    return out


# --------------------------------------------------------------------------
# Real source, to be implemented
# --------------------------------------------------------------------------


def fetch_real(term: str, subjects: Iterable[str]) -> list[Snapshot]:
    """
    Not implemented yet. Do this first, by hand, once:

    1. Open https://sa.ucla.edu/ro/public/soc in Chrome.
    2. Open DevTools, Network tab, filter to Fetch/XHR.
    3. Pick a term and a subject area, then click through to a course.
    4. Write down the request URL, the query parameters, and the response body
       for the request that returns seat counts. It is usually under
       /ro/public/soc/Results/ and it returns an HTML fragment, not JSON.
    5. Put all of that in NOTES.md, then come back and fill this function in.

    Rules that are not optional:
      - honour robots.txt
      - session = requests.Session() so connections are reused
      - time.sleep(REQUEST_DELAY_SECONDS) between every request
      - send the User-Agent above
      - never request anything that needs a login
    """
    raise NotImplementedError(
        "Discover the endpoints first and write them into NOTES.md. "
        "Run with --mock until then."
    )


# --------------------------------------------------------------------------
# Sink
# --------------------------------------------------------------------------


def post_snapshots(api_base: str, token: str, snapshots: list[Snapshot]) -> int:
    url = api_base.rstrip("/") + "/api/ingest"
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
        json={"snapshots": [asdict(s) for s in snapshots]},
        timeout=60,
    )
    if resp.status_code >= 400:
        raise SystemExit(f"ingest failed {resp.status_code}: {resp.text[:500]}")
    return resp.json()["data"]["inserted"]


def main() -> int:
    ap = argparse.ArgumentParser(description="Bruin Seat Watch scraper")
    ap.add_argument("--term", default="26F", help="UCLA term code, for example 26F")
    ap.add_argument("--subjects", default="COM SCI,MATH", help="comma separated subject areas")
    ap.add_argument("--mock", action="store_true", help="generate fake data instead of scraping")
    ap.add_argument("--dry-run", action="store_true", help="print instead of posting")
    args = ap.parse_args()

    if args.mock:
        snapshots = fetch_mock(args.term)
    else:
        subjects = [s.strip() for s in args.subjects.split(",") if s.strip()]
        snapshots = fetch_real(args.term, subjects)

    # A scrape that returns nothing is almost always a broken scrape, not an
    # empty university. Fail loudly so the scheduled job goes red.
    if not snapshots:
        print("ERROR: scrape returned zero sections", file=sys.stderr)
        return 1

    if args.dry_run:
        print(json.dumps([asdict(s) for s in snapshots], indent=2))
        print(f"\n{len(snapshots)} snapshots, not posted because --dry-run", file=sys.stderr)
        return 0

    api_base = os.environ.get("API_BASE")
    token = os.environ.get("INGEST_TOKEN")
    if not api_base or not token:
        print("ERROR: API_BASE and INGEST_TOKEN must be set", file=sys.stderr)
        return 1

    inserted = post_snapshots(api_base, token, snapshots)
    print(f"inserted {inserted} snapshots at {now_iso()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
