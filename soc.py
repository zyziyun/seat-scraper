"""
UCLA Schedule of Classes client.

What is verified working:
  - fetch_course_list()    subject area -> every course, with the model object
                           the site uses internally
  - parse_summary()        seat and waitlist counts out of a course summary
                           fragment

What is not solved yet:
  - fetch_course_summary() returns 200 with a well formed fragment, but the
                           server returns the same course no matter which model
                           we send. See NOTES.md, "The open problem".

Run `python soc.py --subject "COM SCI"` to see the current state for yourself.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from html import unescape
from typing import Any

import requests

BASE = "https://sa.ucla.edu/ro/Public/SOC"
SOC_PAGE = "https://sa.ucla.edu/ro/public/soc"

USER_AGENT = "BruinSeatWatch/0.1 (student project; contact: mikeltchan@gmail.com)"
REQUEST_DELAY_SECONDS = 1.0

TERMS = {"26F": ("Fall", "2026"), "27W": ("Winter", "2027"), "27S": ("Spring", "2027")}


@dataclass
class Course:
    path: str          # COMSCI0032
    title: str         # "32 - Introduction to Computer Science II"
    model: dict        # the object the site passes back to GetCourseSummary


@dataclass
class SectionCounts:
    class_id: str
    activity: str
    status: str
    seats_taken: int
    seats_total: int
    waitlist_taken: int
    waitlist_total: int


def new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": SOC_PAGE,
        }
    )
    # Land on the search page first so the server issues whatever cookies it
    # wants. This did not turn out to be what fixes the open problem, but it is
    # what a browser does and it costs one request.
    s.get(SOC_PAGE, timeout=30)
    time.sleep(REQUEST_DELAY_SECONDS)
    return s


def search_model(term: str, subject_code: str, subject_name: str) -> str:
    term_txt, year_txt = TERMS[term]
    # Nested JSON: the site sends this object as a *string* inside the request
    # body. Sending it as a nested object does not work.
    return json.dumps(
        {
            "term_txt": term_txt,
            "term_year_txt": year_txt,
            "term_cd": term,
            "ses_grp_cd": "%",
            "class_no": None,
            "crs_catlg_no": None,
            "subj_area_cd": subject_code,
            "subj_area_name": subject_name,
            "class_prim_act_fl": "y",
        }
    )


def fetch_course_list(
    session: requests.Session, term: str, subject_code: str, subject_name: str
) -> list[Course]:
    """VERIFIED. Returns every course in a subject area for a term."""
    body = {
        "search_by": "subject",
        "model": search_model(term, subject_code, subject_name),
        "filterFlags": "{}",
        "isFilter": False,
    }
    resp = session.post(f"{BASE}/Results/GetCourseTitlesPage", data=json.dumps(body), timeout=60)
    resp.raise_for_status()
    time.sleep(REQUEST_DELAY_SECONDS)

    fragment = resp.json().get("ClassPartialViewData", "")
    return parse_course_list(fragment)


def parse_course_list(fragment: str) -> list[Course]:
    titles = dict(
        re.findall(r'id="([A-Za-z0-9_]+)-title"[^>]*>([^<]+)<', fragment)
    )
    courses = []
    for path, raw in re.findall(
        r'AddToCourseData\("([^"]+)",\s*(\{.*?\})\);', fragment, re.S
    ):
        try:
            model = json.loads(raw)
        except json.JSONDecodeError:
            continue
        courses.append(Course(path=path, title=unescape(titles.get(path, "")).strip(), model=model))
    return courses


def fetch_course_summary(session: requests.Session, course: Course) -> str:
    """
    NOT SOLVED. Returns 200 and a valid fragment, but the server ignores the
    model and returns the same course every time. See NOTES.md.
    """
    body = {
        "model": json.dumps(course.model),
        "FilterFlags": "{}",
        "IsMultiListedTitles": "false",
    }
    resp = session.post(f"{BASE}/Results/GetCourseSummary", data=json.dumps(body), timeout=60)
    resp.raise_for_status()
    time.sleep(REQUEST_DELAY_SECONDS)
    return resp.text


# The counts render as plain text inside the fragment:
#   "Open  168 of 200 Enrolled  32 Spots Left  0 of 10 Taken"
ENROLLED_RE = re.compile(r"(\d+)\s+of\s+(\d+)\s+Enrolled")
WAITLIST_RE = re.compile(r"(\d+)\s+of\s+(\d+)\s+Taken")
# Anchor the status to the counts that follow it. A bare search for "Waitlist"
# matches the "Waitlist Status" column header instead, which silently reports
# every open class as waitlisted.
STATUS_RE = re.compile(r"\b(Open|Closed|Waitlist Full|Cancelled)\s+\d+\s+of\s+\d+\s+Enrolled")
SECTION_ID_RE = re.compile(r'id="(\d+)_([A-Za-z0-9]+)-status_data"')


def parse_summary(fragment: str) -> list[SectionCounts]:
    """VERIFIED against a real response. The format is confirmed."""
    text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", fragment)))

    enrolled = ENROLLED_RE.search(text)
    waitlist = WAITLIST_RE.search(text)
    status = STATUS_RE.search(text)
    section = SECTION_ID_RE.search(fragment)
    if not (enrolled and section):
        return []

    activity = re.search(r"\b(Lec|Dis|Lab|Sem|Tut|Act)\s*\d+", text)

    return [
        SectionCounts(
            class_id=section.group(1),
            activity=activity.group(0) if activity else "Lec 1",
            status=status.group(1) if status else "Unknown",
            seats_taken=int(enrolled.group(1)),
            seats_total=int(enrolled.group(2)),
            waitlist_taken=int(waitlist.group(1)) if waitlist else 0,
            waitlist_total=int(waitlist.group(2)) if waitlist else 0,
        )
    ]


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Probe the UCLA SoC endpoints")
    ap.add_argument("--term", default="26F")
    ap.add_argument("--subject", default="COM SCI")
    ap.add_argument("--subject-name", default="Computer Science")
    ap.add_argument("--limit", type=int, default=3)
    args = ap.parse_args()

    s = new_session()
    courses = fetch_course_list(s, args.term, args.subject, args.subject_name)
    print(f"course list: {len(courses)} courses for {args.subject} {args.term}\n")
    for c in courses[: args.limit]:
        print(f"  {c.path:16} {c.title}")
    print()

    if courses:
        frag = fetch_course_summary(s, courses[0])
        print(f"summary for {courses[0].path}:")
        for sec in parse_summary(frag) or ["  parsed nothing"]:
            print(" ", sec)
        print(
            "\nIf the line above is not the course you asked for, that is the known\n"
            "open problem. Read NOTES.md, section 'The open problem'."
        )
