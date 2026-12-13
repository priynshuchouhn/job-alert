#!/usr/bin/env python3
"""
Job Alert: see the jobs a company posted today that fit you, with the apply
link and LinkedIn searches for people there who could refer you.

Run it with no arguments. The first time, it asks a few questions (about a
minute). After that it shows today's jobs and opens them in your browser.

    Mac / Linux:  python3 job_alert.py
    Windows:      python job_alert.py

Other commands
    search <company> [<company> ...]   one-off search, e.g.  search Akamai --exp fresher
    today [--days N]                   jobs posted in the last N days at your companies
    add <company> [...]                start watching more companies
    add <company> --url <job link>     watch a company that isn't built in
    find <company>                     look a company up (changes nothing)
    remove <company> [...]             stop watching a company
    companies                          list the companies you watch
    skills                             the skills your matching jobs ask for, most wanted first
    resume                             your background for resumes, and the resumes written (setup, make, list)
    setup                              answer the setup questions again
    setup --role 1 --exp fresher --loc india --college "..." --companies "Google, Amazon" --background yes
                                       the same, in one line
    install                            check every 30 min in the background and alert you
    uninstall                          stop the background checks
    run                                check once and alert about new jobs
    watch                              keep checking in this window (instead of install)
    test-notify                        send a test alert

Company names with spaces: use quotes or commas, e.g.  search "Goldman Sachs", Stripe
Needs Python 3.8+ and nothing else.
"""

import argparse
import difflib
import gzip
import hashlib
import html
import json
import os
import pathlib
import platform
import random
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import string
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import resume
import tracker
from tracker import job_key

# Optional, for whoever hands this script out: put a link to your own copy of
# companies.json here (for example a GitHub "raw" link). Every copy of the
# script then picks up the companies you add, once a day.
DIRECTORY_URL = "https://raw.githubusercontent.com/perryvegehan/job-alert/main/companies.json"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("JOB_ALERT_HOME") or os.path.join(os.path.expanduser("~"), ".job-alert")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
RESULTS_HTML = os.path.join(DATA_DIR, "results.html")
ALERTS_HTML = os.path.join(DATA_DIR, "alerts.html")
SKILLS_HTML = os.path.join(DATA_DIR, "skills.html")
DASHBOARD_DIR = os.path.join(HERE, "dashboard")
SKILLS_DB = os.path.join(DATA_DIR, "skills.db")
LOG_PATH = os.path.join(DATA_DIR, "log.txt")
REMOTE_DIRECTORY = os.path.join(DATA_DIR, "companies.remote.json")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 30
WORKDAY_GAP = 4.0           # seconds between Workday requests
WORKDAY_MAX_PAGES = 5       # 20 jobs a page, newest first
SF_MAX_PAGES = 8           # SuccessFactors search pages to read per site (10 to 50 jobs each)
MAX_DETAIL_FETCHES = 12     # job descriptions downloaded per company per check
MAX_DESC_CHARS = 20000      # of each description kept for the results and alerts pages
ALERT_MAX_AGE_DAYS = 1      # for sites we only read the newest jobs of, alert on jobs this fresh
WORKDAY_PAUSE_MINS = 60     # background checks leave a Workday server group alone this long after a refusal...
WORKDAY_PAUSE_MAX_MINS = 180  # ...and longer each time it refuses again, up to this
WORKDAY_CATCH_UP_DAYS = 7   # if a Workday company wasn't read for a while, look back up to this far
STALE_HOURS = 24            # tell the student about companies that couldn't be read for this long
STALE_REMIND_DAYS = 7       # ...and remind them this often
SKILL_DAYS = 30             # rank skills over matching jobs posted in this many days
SKILL_TOP = 10              # alert when a skill climbs into this many at the top
SKILL_NEWS_DAYS = 7         # show skill news this long; no second "top" alert for a skill within it
SKILL_KEEP_DAYS = 365       # keep jobs and old rankings in skills.db this long
SEEN_KEEP_DAYS = 120        # forget a job this long after first seeing it, once it's off the site
SEEN_MAX = 6000             # per careers site

DEFAULT_CONFIG = {
    "profile": {},
    "companies": [],
    "check_every_minutes": 30,
    "notify": {"desktop": True, "ntfy_topic": "", "telegram_bot_token": "", "telegram_chat_id": ""},
}

# --------------------------------------------------------------------------- #
# What students pick from
# --------------------------------------------------------------------------- #
# (menu label, title keywords, short name used in LinkedIn searches)
ROLE_PRESETS = [
    ("Software engineering (SDE, developer, backend, frontend, full stack, mobile)",
     ["software engineer", "software developer", "software development engineer",
      "software dev engineer", "sde", "swe", "developer", "programmer",
      "member of technical staff", "mts", "backend engineer", "back end engineer",
      "frontend engineer", "front end engineer", "full stack", "fullstack",
      "mobile engineer", "android engineer", "ios engineer", "web engineer",
      "application engineer", "applications engineer", "platform engineer"],
     "software engineer"),
    ("Data / ML / AI (data scientist, analyst, data engineer, ML engineer)",
     ["data scientist", "data analyst", "data engineer", "machine learning", "ml engineer",
      "ai engineer", "applied scientist", "research scientist", "analytics engineer",
      "business intelligence", "bi engineer", "deep learning", "nlp", "computer vision",
      "genai", "llm", "ai ml", "ml ops", "mlops"],
     "data scientist"),
    ("DevOps / Cloud / SRE / Security",
     ["devops", "site reliability", "sre", "cloud engineer", "infrastructure engineer",
      "platform engineer", "systems engineer", "network engineer", "security engineer",
      "devsecops", "cloud architect"],
     "devops engineer"),
    ("QA / Testing",
     ["qa", "quality assurance", "quality engineer", "test engineer", "sdet",
      "automation engineer", "tester", "test automation"],
     "qa engineer"),
    ("Product / Business / Analyst",
     ["product manager", "associate product manager", "apm", "business analyst",
      "product analyst", "program manager", "technical program manager"],
     "product manager"),
    ("Hardware / VLSI / Embedded",
     ["vlsi", "asic", "design engineer", "verification engineer", "physical design", "rtl",
      "embedded", "firmware", "hardware engineer", "silicon", "analog", "dft", "fpga"],
     "hardware engineer"),
]

SENIOR = ["senior", "sr", "staff", "principal", "lead", "manager", "director", "head",
          "architect", "vp", "vice president", "chief", "distinguished", "fellow"]
ENTRY = ["intern", "internship", "new grad", "graduate", "fresher", "trainee",
         "apprentice", "entry level", "junior", "jr"]

LEVELS = {
    "intern": {"label": "Internship",
               "need": ["intern", "internship", "trainee", "apprentice", "co op"],
               "skip": [], "max_years": None},
    "fresher": {"label": "Fresher (0-1 year)",
                "skip": SENIOR + ["ii", "iii", "iv", "2", "3", "4", "sde2", "sde3", "swe2",
                                  "swe3", "intern", "internship", "experienced"],
                "max_years": 1},
    "1-3": {"label": "1-3 years",
            "skip": SENIOR + ["iii", "iv", "3", "4", "sde3", "swe3", "intern", "internship"],
            "max_years": 3},
    "3-6": {"label": "3-6 years",
            "skip": ["principal", "staff", "director", "vp", "vice president", "chief", "head",
                     "distinguished", "fellow"] + ENTRY,
            "max_years": 6},
    "6+": {"label": "6+ years", "skip": ENTRY + ["associate"], "max_years": None},
    "any": {"label": "Any experience", "skip": [], "max_years": None},
}
LEVEL_ORDER = ["intern", "fresher", "1-3", "3-6", "6+", "any"]

INDIA_PLACES = [
    "india", "ind", "bangalore", "bengaluru", "hyderabad", "pune", "mumbai", "chennai",
    "gurgaon", "gurugram", "noida", "delhi", "new delhi", "ncr", "kolkata", "ahmedabad",
    "kochi", "cochin", "trivandrum", "thiruvananthapuram", "jaipur", "chandigarh",
    "coimbatore", "indore", "mysore", "mysuru", "mangalore", "nagpur", "vadodara",
    "bhubaneswar", "lucknow", "visakhapatnam", "vizag", "goa", "karnataka", "telangana",
    "maharashtra", "tamil nadu", "haryana", "uttar pradesh", "kerala", "gujarat",
    "west bengal", "hyd", "blr",
]
PLACE_ALIASES = {
    "india": INDIA_PLACES,
    "bangalore": ["bangalore", "bengaluru", "blr"], "bengaluru": ["bangalore", "bengaluru", "blr"],
    "gurgaon": ["gurgaon", "gurugram"], "gurugram": ["gurgaon", "gurugram"],
    "mumbai": ["mumbai", "bombay"], "bombay": ["mumbai", "bombay"],
    "chennai": ["chennai", "madras"],
    "delhi": ["delhi", "new delhi", "ncr", "gurgaon", "gurugram", "noida"],
    "ncr": ["delhi", "new delhi", "ncr", "gurgaon", "gurugram", "noida"],
    "hyderabad": ["hyderabad", "hyd"],
    "kochi": ["kochi", "cochin"], "trivandrum": ["trivandrum", "thiruvananthapuram"],
    "remote": ["remote", "work from home", "wfh", "anywhere"],
}


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
class FetchError(Exception):
    pass


def now_utc():
    return datetime.now(timezone.utc)


def _norm(s):
    return " " + re.sub(r"[^a-z0-9+#]+", " ", (s or "").lower()).strip() + " "


def _words(s):
    return _norm(s).split()


def has_phrase(text, phrase):
    """Whole-word, in-order match: 'sde' doesn't match 'inside'."""
    p = _norm(phrase)
    return p.strip() != "" and p in _norm(text)


def has_words(text, phrase):
    """Every word of phrase is in text, any order; 'engineer' also matches 'engineering'."""
    tw = set(_words(text))
    pw = _words(phrase)
    return bool(pw) and all(any(v in tw for v in (w, w + "s", w + "es", w + "ing")) for w in pw)


def html_to_text(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"(?i)<li\b[^>]*>", "\n\u2022 ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t\r\f\v]+", " ", html.unescape(s)).strip()


def tidy_desc(text):
    """A description as readable plain text: no stray blank lines, not endlessly long."""
    t = "\n".join(line.strip() for line in (text or "").replace("\xa0", " ").splitlines())
    t = re.sub(r"\u2022\s*\n\s*", "\u2022 ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if len(t) > MAX_DESC_CHARS:
        t = t[:MAX_DESC_CHARS].rsplit(" ", 1)[0] + "...\n\n(Cut short. The full text is on the job page.)"
    return t


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def parse_iso(s):
    """ISO-8601 to an aware UTC datetime. Works on Python 3.8 (no 'Z' support there)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?"
                 r"\s*(Z|[+-]\d{2}:?\d{2})?", s or "")
    if not m:
        return None
    y, mo, d, hh, mi, ss, tz = m.groups()
    dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mi or 0), int(ss or 0))
    if tz and tz != "Z":
        t = tz[1:].replace(":", "")
        off = timedelta(hours=int(t[:2]), minutes=int(t[2:]))
        dt = dt.replace(tzinfo=timezone(off if tz[0] == "+" else -off))
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15}
YEARS_RE = re.compile(r"(?<![\d.$])(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?"
                      r"(?:years?|yrs?)\b", re.I)


def min_years(text):
    """Smallest 'N years of experience' a description asks for, or None."""
    if not text:
        return None
    t = re.sub(r"\b(%s)\b" % "|".join(NUM_WORDS),
               lambda m: str(NUM_WORDS[m.group(1).lower()]), text, flags=re.I)
    found = []
    for m in YEARS_RE.finditer(t):
        n = int(m.group(1))
        around = t[max(0, m.start() - 40): m.end() + 80].lower()
        if n <= 20 and re.search(r"experience|\bexp\b|working|industry|professional", around):
            found.append(n)
    return min(found) if found else None


def mkjob(jid, title, location, url, posted=None, age_days=None, text=None, desc=None):
    """text: what we look for "N+ years" in. desc: the description to show, if the job list has it."""
    if posted is not None:
        age_h, precision = max(0.0, (now_utc() - posted).total_seconds() / 3600), "time"
    elif age_days is not None:
        age_h, precision = max(0, age_days) * 24.0, "day"
    else:
        age_h, precision = None, "time"
    return {"id": str(jid), "title": (title or "").strip(), "location": (location or "").strip(),
            "url": url or "", "age_h": age_h, "precision": precision, "text": text,
            "desc": desc or ""}


def age_label(j):
    h = j.get("age_h")
    if h is None:
        return "date not shown"
    if j.get("precision") == "day" or h >= 24:
        d = int(round(h / 24)) if j.get("precision") == "day" else int(h // 24)
        return "today" if d == 0 else "yesterday" if d == 1 else f"{d} days ago"
    if h < 1:
        return "just now" if h * 60 < 5 else f"{int(h * 60)} min ago"
    return f"{int(h)} hour{'s' if int(h) != 1 else ''} ago"


def log(msg):
    line = f"[{datetime.now():%Y-%m-%d %H:%M}] {msg}"
    if sys.stdout is not None and sys.stdout.isatty():
        print(line)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 300000:
            with open(LOG_PATH, encoding="utf-8", errors="replace") as f:
                tail = f.read()[-100000:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.write(tail)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def interactive():
    return sys.stdin is not None and sys.stdin.isatty()


def ask(prompt, default=""):
    try:
        ans = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        ans = ""
    return ans or default


def ask_yes(prompt, default=True):
    ans = ask(f"{prompt} ({'Y/n' if default else 'y/N'})").lower()
    return default if not ans else ans.startswith("y")


# --------------------------------------------------------------------------- #
# HTTP (standard library only; falls back to the system's curl if Python's
# own certificates are missing, which happens with python.org installs on Mac)
# --------------------------------------------------------------------------- #
WORKDAY_BUSY = "Workday asked us to slow down; trying again later"
WORKDAY_CHALLENGE = "Workday's security check is refusing this script; trying again later"
_state = {"curl": False, "last_workday": 0.0, "workday_blocked": {}}   # server group -> why


def _via_urllib(url, method, data, headers):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _via_curl(url, method, data, headers):
    cmd = ["curl", "-sS", "-L", "--max-time", str(TIMEOUT), "-X", method, "-w", "\n%{http_code}"]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    if data is not None:
        cmd += ["--data-binary", "@-"]
    cmd.append(url)
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT + 15, **_no_window())
    if p.returncode != 0:
        raise OSError(p.stderr.decode("utf-8", "replace").strip() or f"curl exit {p.returncode}")
    body, _, code = p.stdout.rpartition(b"\n")
    return int(code or 0), body


def _unzip(raw):
    """We ask for gzip (job boards shrink about 10x). Check the bytes themselves, so this
    works the same through urllib and curl, and for servers that ignore the request."""
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


def _is_cert_error(e):
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def http(url, method="GET", body=None, want="json", workday=None):
    """workday: the Workday server group (src["group"]), for Workday requests only."""
    host = urllib.parse.urlparse(url).netloc
    if workday in _state["workday_blocked"]:
        raise FetchError(_state["workday_blocked"][workday])
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip",
               "Accept": "application/json" if want == "json" else "text/html,*/*"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    err = None
    for attempt in range(3):
        if workday:
            wait = _state["last_workday"] + WORKDAY_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _state["last_workday"] = time.time()
        try:
            fn = _via_curl if _state["curl"] else _via_urllib
            code, raw = fn(url, method, data, headers)
            raw = _unzip(raw)
        except Exception as e:
            if not _state["curl"] and _is_cert_error(e) and shutil.which("curl"):
                _state["curl"] = True
                continue
            if _is_cert_error(e):
                raise FetchError("Python can't check secure connections on this computer. On a Mac, "
                                 "open Applications > Python 3.x and double-click "
                                 "'Install Certificates.command', then try again.")
            err = e
            time.sleep(2 * (attempt + 1))
            continue
        if code == 200:
            text = raw.decode("utf-8", "replace")
            if want != "json":
                return text
            try:
                return json.loads(text)
            except ValueError:
                raise FetchError(f"{host} sent back a page instead of job data (it may be blocking scripts)")
        # Cloudflare, in front of some Workday server groups, answers scripts with a "prove
        # you're a browser" page. We can't pass it and don't try to: we just leave that group alone.
        challenge = workday and code in (403, 429, 503) and b"challenge-platform" in raw
        if workday and (code == 429 or challenge):
            _state["workday_blocked"][workday] = WORKDAY_CHALLENGE if challenge else WORKDAY_BUSY
            raise FetchError(_state["workday_blocked"][workday])
        if code == 429:
            err = FetchError(f"{host} is rate-limiting us")
            time.sleep(5)
            continue
        if code in (400, 401, 403, 404, 405, 410, 422):
            raise FetchError(f"HTTP {code} from {host}")
        err = FetchError(f"HTTP {code} from {host}")
        time.sleep(2 * (attempt + 1))
    raise FetchError(f"couldn't reach {host}: {err}")


def _no_window():
    if platform.system() == "Windows":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


# --------------------------------------------------------------------------- #
# Career sites. detect_source() turns a careers link into a source dict;
# FETCHERS[ats](src, ctx) returns a list of jobs (see mkjob);
# DETAILS[ats](src, job) returns (description text, full location or "").
# --------------------------------------------------------------------------- #
LOCALE_RE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")


def detect_source(url):
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urllib.parse.urlparse(url)
    host = (u.netloc or "").lower().split(":")[0]
    parts = [p for p in u.path.split("/") if p]
    query = urllib.parse.parse_qs(u.query)

    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        locale = parts[0] if parts and LOCALE_RE.match(parts[0]) else ""
        if locale:
            parts = parts[1:]
        if host.endswith(".myworkdaysite.com"):
            if len(parts) < 3 or parts[0] != "recruiting":
                raise ValueError("Workday link should look like https://wd1.myworkdaysite.com/recruiting/<company>/<site>")
            tenant, site = parts[1], parts[2]
            web = f"https://{host}/{locale + '/' if locale else ''}recruiting/{tenant}/{site}"
        else:
            if not parts:
                raise ValueError("Workday link is missing the site name, e.g. "
                                 "https://company.wd1.myworkdayjobs.com/en-US/External")
            tenant, site = host.split(".")[0], parts[0]
            web = f"https://{host}/{locale + '/' if locale else ''}{site}"
        # Workday runs on separate server groups (wd1, wd5...). Some refuse scripts, others don't.
        group = re.search(r"(?:^|\.)(wd\d+)\.", host)
        return {"ats": "workday", "group": group.group(1) if group else host, "key": f"workday:{tenant}/{site}", "label": "Workday",
                "api": f"https://{host}/wday/cxs/{tenant}/{site}", "web": web}

    if host.endswith("greenhouse.io"):
        slug = (query.get("for") or [None])[0] or (parts[0] if parts and parts[0] != "embed" else None)
        if slug:
            api = "boards-api.eu.greenhouse.io" if ".eu." in host else "boards-api.greenhouse.io"
            return {"ats": "greenhouse", "key": f"greenhouse:{slug.lower()}", "label": "Greenhouse",
                    "slug": slug, "api": api}
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and parts:
        api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
        return {"ats": "lever", "key": f"lever:{parts[0].lower()}", "label": "Lever",
                "slug": parts[0], "api": api}
    if host == "jobs.ashbyhq.com" and parts:
        return {"ats": "ashby", "key": f"ashby:{parts[0].lower()}", "label": "Ashby", "slug": parts[0]}
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and parts:
        return {"ats": "smartrecruiters", "key": f"smartrecruiters:{parts[0].lower()}",
                "label": "SmartRecruiters", "slug": parts[0]}
    if host.endswith("oraclecloud.com") and "sites" in parts and parts.index("sites") + 1 < len(parts):
        site = parts[parts.index("sites") + 1]
        return {"ats": "oracle", "key": f"oracle:{host.split('.')[0]}/{site}", "label": "Oracle",
                "host": host, "site": site}
    if host.endswith("amazon.jobs"):
        return {"ats": "amazon", "key": "amazon", "label": "amazon.jobs"}
    if host == "careers.google.com" or (host.endswith("google.com") and "careers" in u.path):
        return {"ats": "google", "key": "google", "label": "Google Careers"}

    if host.endswith(".keka.com") and host not in ("www.keka.com", "app.keka.com", "help.keka.com", "cdn.keka.com"):
        return {"ats": "keka", "key": f"keka:{host.split('.')[0]}", "label": "Keka", "host": host}
    # SuccessFactors runs on the company's own address (careers.ey.com/ey), so go by the shape of the link.
    m = re.match(r"((?:/[^/]+)?)/(?:search/?$|job/[^/]+/\d{6,}/?$)", u.path)
    if m and re.search(r"career|jobs", host):
        return {"ats": "successfactors", "key": f"successfactors:{host}{m.group(1).lower()}",
                "label": "SuccessFactors", "host": host, "base": f"https://{host}{m.group(1)}"}
    if re.search(r"(^|\.)darwinbox\.(in|com)$", host):
        raise ValueError("Darwinbox's security check refuses scripts, so its job sites can't be read.")

    raise ValueError("This careers site isn't supported. Links that work contain myworkdayjobs.com, "
                     "greenhouse.io, lever.co, ashbyhq.com, smartrecruiters.com, oraclecloud.com, keka.com, "
                     "amazon.jobs or google.com/about/careers. A job link from a SuccessFactors site works too.")


def workday_days(s):
    s = (s or "").lower()
    if "today" in s:
        return 0
    if "yesterday" in s:
        return 1
    m = re.search(r"(\d+)\+?\s*day", s)
    return int(m.group(1)) if m else None


def _workday_location_filter(data, places):
    """Pick the Workday location facet (countries, cities...) that matches the
    student's places, so we only download jobs there. {} if none fits."""
    groups = []

    def walk(f):
        leaves = [v for v in f.get("values") or [] if v.get("id") and "values" not in v]
        param = f.get("facetParameter") or ""
        if leaves and re.search(r"loc|country|site|region|city", param, re.I):
            ids = [v["id"] for v in leaves if strict_place_match(v.get("descriptor"), places)]
            total = sum(v.get("count") or 0 for v in leaves if v["id"] in ids)
            if ids:
                groups.append((total, -len(ids), param, ids))
        for v in f.get("values") or []:
            if "values" in v:
                walk(v)

    for f in data.get("facets") or []:
        walk(f)
    if not groups:
        return {}
    _, _, param, ids = max(groups)
    return {param: ids}


def fetch_workday(src, ctx):
    out, seen = [], set()
    places = [p for p in ctx.get("places") or [] if " ".join(_words(p)) != "remote"]
    use_filter = bool(places) and len(places) == len(ctx.get("places") or [])
    cache = ctx.get("cache", {}).setdefault("workday_filters", {})
    sig = ",".join(sorted(" ".join(_words(p)) for p in places))
    cached = cache.get(src["key"])
    facets = cached["facets"] if (use_filter and cached and cached.get("sig") == sig
                                  and time.time() - cached.get("t", 0) < 7 * 86400) else None

    def get(offset, applied):
        return http(src["api"] + "/jobs", "POST",
                    {"appliedFacets": applied, "limit": 20, "offset": offset, "searchText": ""},
                    workday=src["group"])

    try:
        first = get(0, facets or {})
    except FetchError as e:
        if not facets or "HTTP 4" not in str(e):
            raise
        facets, first = None, get(0, {})   # saved filter went stale
    if use_filter and facets is None:
        facets = _workday_location_filter(first, places)
        cache[src["key"]] = {"sig": sig, "facets": facets, "t": int(time.time())}
        if facets:
            first = get(0, facets)
    for page in range(WORKDAY_MAX_PAGES):
        data = first if page == 0 else get(page * 20, facets or {})
        posts = data.get("jobPostings") or []
        ages = []
        for p in posts:
            path = p.get("externalPath") or ""
            if not path or path in seen:
                continue
            seen.add(path)
            days = workday_days(p.get("postedOn"))
            ages.append(99 if days is None else days)
            out.append(mkjob(path, p.get("title"), p.get("locationsText"), src["web"] + path,
                             age_days=days))
        # Most companies list newest first: then stop once a page reaches older jobs
        # than we need. A few sort differently; for those, read up to the page limit.
        # (one out-of-order job is allowed: some sites pin an old "featured" job on top)
        newest_first = sum(1 for a, b in zip(ages, ages[1:]) if b < a - 1) <= 1
        if len(posts) < 20 or (ages and newest_first and max(ages) > ctx["days"]):
            break
    return out


def detail_workday(src, job):
    d = http(src["api"] + job["id"], workday=src["group"])
    info = d.get("jobPostingInfo") or {}
    locs = [info.get("location") or ""] + list(info.get("additionalLocations") or [])
    return html_to_text(info.get("jobDescription")), " | ".join(l for l in locs if l)


def fetch_greenhouse(src, ctx):
    data = http(f"https://{src['api']}/v1/boards/{src['slug']}/jobs")
    return [mkjob(j["id"], j.get("title"), (j.get("location") or {}).get("name"),
                  j.get("absolute_url"),
                  posted=parse_iso(j.get("first_published") or j.get("updated_at")))
            for j in data.get("jobs") or []]


def detail_greenhouse(src, job):
    d = http(f"https://{src['api']}/v1/boards/{src['slug']}/jobs/{job['id']}")
    return html_to_text(html.unescape(d.get("content") or "")), ""


def fetch_lever(src, ctx):
    data = http(f"https://{src['api']}/v0/postings/{src['slug']}?mode=json")
    out = []
    for j in data if isinstance(data, list) else []:
        cats = j.get("categories") or {}
        locs = cats.get("allLocations") or [cats.get("location") or ""]
        lists = [f"{l.get('text', '')}\n{html_to_text(l.get('content'))}" for l in j.get("lists") or []]
        text = "\n\n".join([j.get("descriptionPlain") or ""] + lists + [j.get("additionalPlain") or ""])
        created = j.get("createdAt")
        out.append(mkjob(j["id"], j.get("text"), ", ".join(l for l in locs if l), j.get("hostedUrl"),
                         posted=datetime.fromtimestamp(created / 1000, timezone.utc) if created else None,
                         text=text, desc=text))
    return out


def fetch_ashby(src, ctx):
    data = http(f"https://api.ashbyhq.com/posting-api/job-board/{src['slug']}")
    out = []
    for j in data.get("jobs") or []:
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
        if j.get("isRemote"):
            locs.append("Remote")
        out.append(mkjob(j["id"], j.get("title"), ", ".join(l for l in locs if l), j.get("jobUrl"),
                         posted=parse_iso(j.get("publishedAt")), text=j.get("descriptionPlain") or "",
                         desc=j.get("descriptionPlain")))
    return out


def fetch_smartrecruiters(src, ctx):
    out, offset = [], 0
    while offset < 1000:
        data = http(f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings"
                    f"?limit=100&offset={offset}")
        content = data.get("content") or []
        for j in content:
            loc = j.get("location") or {}
            where = ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
            if loc.get("remote"):
                where = (where + ", Remote").strip(", ")
            out.append(mkjob(j["id"], j.get("name"), where,
                             f"https://jobs.smartrecruiters.com/{src['slug']}/{j['id']}",
                             posted=parse_iso(j.get("releasedDate"))))
        offset += 100
        if len(content) < 100:
            break
    return out


def detail_smartrecruiters(src, job):
    d = http(f"https://api.smartrecruiters.com/v1/companies/{src['slug']}/postings/{job['id']}")
    sections = ((d.get("jobAd") or {}).get("sections") or {})
    return "\n\n".join(html_to_text((sections.get(k) or {}).get("text"))
                       for k in ("jobDescription", "qualifications", "additionalInformation")), ""


def fetch_amazon(src, ctx):
    out, seen = [], set()
    today = now_utc().date()
    for page in range(3):
        params = {"base_query": "", "sort": "recent", "result_limit": 100, "offset": page * 100}
        if ctx.get("country") == "IND":
            params["country"] = "IND"
        data = http("https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(params))
        jobs = data.get("jobs") or []
        ages = []
        for j in jobs:
            jid = str(j.get("id_icims") or j.get("id"))
            if jid in seen:
                continue
            seen.add(jid)
            try:
                posted = datetime.strptime(re.sub(r"\s+", " ", j.get("posted_date") or ""), "%B %d, %Y").date()
                days = (today - posted).days
            except ValueError:
                days = None
            ages.append(99 if days is None else days)
            out.append(mkjob(jid, j.get("title"), j.get("normalized_location") or j.get("location"),
                             "https://www.amazon.jobs" + (j.get("job_path") or ""), age_days=days,
                             text=html_to_text(j.get("basic_qualifications")),
                             desc="\n\n".join(f"{head}\n{html_to_text(j[k])}".strip() for head, k in (
                                 ("", "description"), ("Basic qualifications", "basic_qualifications"),
                                 ("Preferred qualifications", "preferred_qualifications")) if j.get(k))))
        if len(jobs) < 100 or (ages and min(ages) > ctx["days"]):
            break
    return out


def fetch_oracle(src, ctx):
    """Oracle Recruiting Cloud (JPMorgan, Oracle, Texas Instruments...). Newest first."""
    out, seen = [], set()
    today = now_utc().date()
    base = (f"https://{src['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
            f"?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;"
            f"siteNumber={src['site']},sortBy=POSTING_DATES_DESC,limit=100,offset=")
    for page in range(5):
        items = http(base + str(page * 100)).get("items") or [{}]
        reqs = items[0].get("requisitionList") or []
        ages = []
        for j in reqs:
            jid = str(j.get("Id"))
            if jid in seen:
                continue
            seen.add(jid)
            try:
                days = (today - datetime.strptime((j.get("PostedDate") or "")[:10], "%Y-%m-%d").date()).days
            except ValueError:
                days = None
            ages.append(99 if days is None else days)
            locs = [j.get("PrimaryLocation") or ""] + [s.get("Name") or "" for s in j.get("secondaryLocations") or []]
            out.append(mkjob(jid, j.get("Title"), " | ".join(dict.fromkeys(l for l in locs if l)),
                             f"https://{src['host']}/hcmUI/CandidateExperience/en/sites/{src['site']}/job/{jid}",
                             age_days=days,
                             text=f"{j.get('ExternalQualificationsStr') or ''} {j.get('ShortDescriptionStr') or ''}"))
        if len(reqs) < 100 or (ages and max(ages) > ctx["days"]):
            break
    return out


def detail_oracle(src, job):
    finder = urllib.parse.quote(f'ById;Id="{job["id"]}",siteNumber={src["site"]}', safe=";=,")
    items = http(f"https://{src['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
                 f"?expand=all&onlyData=true&finder={finder}").get("items") or [{}]
    return "\n\n".join(html_to_text(items[0][k]) for k in (
        "ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr") if items[0].get(k)), ""


def _at(row, *idx):
    for i in idx:
        if not isinstance(row, list) or i >= len(row):
            return None
        row = row[i]
    return row


def fetch_google(src, ctx):
    out, seen = [], set()
    for page in range(1, 4):
        params = {"sort_by": "date", "page": page}
        if ctx.get("country") == "IND":
            params["location"] = "India"
        page_html = http("https://www.google.com/about/careers/applications/jobs/results?"
                         + urllib.parse.urlencode(params), want="text")
        m = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel: \{\}\}\);</script>",
                      page_html, re.S)
        try:
            rows = json.loads(m.group(1))[0] or []
        except (AttributeError, ValueError, IndexError, TypeError):
            raise FetchError("Google changed its careers page; this script needs an update")
        ages = []
        for r in rows:
            jid, title = _at(r, 0), _at(r, 1)
            if not jid or jid in seen:
                continue
            seen.add(jid)
            ts = _at(r, 13, 0) or _at(r, 12, 0)
            posted = datetime.fromtimestamp(ts, timezone.utc) if isinstance(ts, (int, float)) else None
            locs = [l[0] for l in (_at(r, 9) or []) if isinstance(l, list) and l and l[0]]
            quals = " ".join(x for x in (_at(r, 4, 1), _at(r, 19, 1)) if isinstance(x, str))
            job = mkjob(jid, title, " | ".join(locs),
                        f"https://www.google.com/about/careers/applications/jobs/results/{jid}-{slugify(title)}",
                        posted=posted, text=html_to_text(quals),
                        desc="\n\n".join(f"{head}\n{html_to_text(_at(r, i, 1))}".strip() for head, i in (
                            ("", 10), ("Responsibilities", 3), ("", 4)) if isinstance(_at(r, i, 1), str)))
            out.append(job)
            ages.append(99 if job["age_h"] is None else job["age_h"] / 24)
        if len(rows) < 20 or (ages and max(ages) > ctx["days"]):
            break
    return out


def fetch_keka(src, ctx):
    """Keka (Indian startups). The careers page names the list of jobs to ask for."""
    site = f"https://{src['host']}/careers"
    lists = ctx.get("cache", {}).setdefault("keka_lists", {})

    def read():
        if src["key"] not in lists:
            m = re.search(r"(?:/ats/documents/|/embedjobs/(?:[a-z]+/)*)([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})",
                          http(site + "/", want="text"), re.I)
            if not m:
                raise FetchError(f"{src['host']} has no public job list")
            lists[src["key"]] = m.group(1)
        return http(f"{site}/api/embedjobs/default/active/{lists[src['key']]}")

    cached = src["key"] in lists
    try:
        data = read()
    except FetchError:
        lists.pop(src["key"], None)
        if not cached:
            raise
        data = read()   # the company may have replaced its careers page
    out = []
    for j in data if isinstance(data, list) else []:
        locs = [", ".join(dict.fromkeys(x for x in (l.get("city") or l.get("name"), l.get("state"), l.get("countryName"))
                                        if x)) for l in j.get("jobLocations") or []]
        desc = html_to_text(j.get("description"))
        out.append(mkjob(j["id"], html.unescape(j.get("title") or ""), " | ".join(l for l in locs if l), f"{site}/jobdetails/{j['id']}",
                         posted=parse_iso(j.get("publishedOn")),
                         text=f"Experience: {j.get('experience') or ''}\n{desc}", desc=desc))
    return out


def _sf_date(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    for f in ("%b %d, %Y", "%d %b %Y", "%B %d, %Y", "%d %B %Y", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def _sf_place(s):
    """"Pune, MH, IN, 411045" ends in the country's code. Spell out India ("IN" can also be Indiana)."""
    s = re.sub(r"\s+", " ", html.unescape(s or "")).strip()
    codes = list(re.finditer(r"(?:^|(?<=, ))[A-Z]{2}(?=,|$)", s))
    return s[:codes[-1].start()] + "India" + s[codes[-1].end():] if codes and codes[-1].group() == "IN" else s


def fetch_successfactors(src, ctx):
    """SAP SuccessFactors career sites (Deloitte, EY, SAP...): their normal search page, newest first.
    Their robots.txt rules out /services/, so sites that only list jobs through it aren't supported."""
    out, ids, today = [], set(), now_utc().date()
    known = (ctx.get("cache", {}).get("seen") or {}).get(src["key"]) or {}
    place = "&locationsearch=India" if ctx.get("country") == "IND" else ""
    for page in range(SF_MAX_PAGES):
        if page:
            time.sleep(1)
        text = http(f"{src['base']}/search/?q={place}&sortColumn=referencedate&sortDirection=desc&locale=en_US"
                    f"&startrow={len(ids)}", want="text")
        rows = re.split(r'<(?:tr|li)\b[^>]*class="(?:data-row|job-tile job-id)', text)[1:]
        if not page and not rows and "noresults" not in text:
            raise FetchError(f"{src['host']} doesn't show its jobs in a way this script can read")
        before, ages = len(ids), []
        for row in rows:
            m = re.search(r'href="([^"]*/job/[^"]*?/(\d{6,})/?)[^"]*"[^>]*>\s*([^<]+)', row)
            if not m or m.group(2) in ids:
                continue
            ids.add(m.group(2))
            date = re.search(r'(?:class="jobDate[^"]*"|id="[^"]*section-date-value")[^>]*>\s*([^<]+)', row)
            # The narrow-screen copy starts with an empty wrapper, so take the first one with text.
            place_text = next((t for t in re.findall(r'(?:class="jobLocation[^"]*"|id="[^"]*section-location-value")[^>]*>\s*([^<]*)',
                                                     row) if t.strip() not in ("", "Location")), "")
            posted = _sf_date(date.group(1)) if date else None
            days = (today - posted).days if posted else None
            if days is None and known and m.group(2) not in known and sum(i in known for i in ids) >= 5:
                continue   # no dates here: an unseen job below ones we know is an old one moving up, not a new one
            ages.append(days)
            out.append(mkjob(m.group(2), html.unescape(m.group(3)), _sf_place(place_text),
                             urllib.parse.urljoin(src["base"] + "/", html.unescape(m.group(1))), age_days=days))
        dated = [a for a in ages if a is not None]
        if len(ids) == before or (dated and max(dated) > ctx["days"]):
            break
        if not dated and sum(i in known for i in ids) >= 5:
            break
    return out


def detail_successfactors(src, job):
    text = http(job["url"], want="text")
    m = re.search(r'<[^>]+class="jobdescription"[^>]*>(.*?)(?:<[^>]+class="[^"]*(?:applylink|job-footer|jobmarkets)|<footer|$)',
                  text, re.S)
    return html_to_text(m.group(1)) if m else "", ""


FETCHERS = {"keka": fetch_keka, "successfactors": fetch_successfactors, "workday": fetch_workday, "greenhouse": fetch_greenhouse, "lever": fetch_lever,
            "ashby": fetch_ashby, "smartrecruiters": fetch_smartrecruiters,
            "oracle": fetch_oracle, "amazon": fetch_amazon, "google": fetch_google}
DETAILS = {"workday": detail_workday, "greenhouse": detail_greenhouse,
           "smartrecruiters": detail_smartrecruiters, "oracle": detail_oracle, "successfactors": detail_successfactors}
# Sites where we read every open job (so any job we haven't seen is new).
FULL_BOARD = {"greenhouse", "lever", "ashby", "smartrecruiters", "keka"}


# --------------------------------------------------------------------------- #
# Matching a job to the student
# --------------------------------------------------------------------------- #
def expand_place(p):
    key = " ".join(_words(p))
    return PLACE_ALIASES.get(key, [key])


def is_multi_location(loc):
    return bool(re.match(r"^\s*\d+\s+locations?\s*$", loc or "", re.I))


def strict_place_match(loc, wanted):
    n = _norm(loc)
    return bool(loc) and any(_norm(v) in n for w in wanted for v in expand_place(w))


def loc_ok(loc, wanted):
    if not wanted or not loc or is_multi_location(loc):
        return True
    return strict_place_match(loc, wanted)


def title_ok(title, profile):
    roles = profile.get("roles") or []
    matched = [r for r in roles if has_words(title, r)]
    if roles and not matched:
        return False
    level = LEVELS.get(profile.get("level") or "any", LEVELS["any"])
    if level.get("need") and not any(has_phrase(title, n) for n in level["need"]):
        return False
    # A word that's part of the role itself isn't a reason to skip it:
    # "manager" in "Product Manager", "staff" in "Member of Technical Staff".
    role_words = {w for r in matched for w in _words(r)}
    for x in level.get("skip", []):
        if set(_words(x)) <= role_words:
            continue
        if has_phrase(title, x):
            return False
    return True


def years_ok(job, profile):
    mx = LEVELS.get(profile.get("level") or "any", LEVELS["any"]).get("max_years")
    y = job.get("min_years")
    return mx is None or y is None or y <= mx


def country_hint(profile):
    locs = profile.get("locations") or []
    if locs and all(any(_norm(v) in _norm(" ".join(INDIA_PLACES)) for v in expand_place(l))
                    for l in locs if " ".join(_words(l)) not in ("remote",)):
        return "IND"
    return None


def enrich(src, jobs, profile, state):
    """Get descriptions (only for the few jobs that already match), to show them and to find
    'N+ years' and, for Workday's '3 Locations', the actual cities."""
    limit = 5 if src["ats"] == "workday" else MAX_DETAIL_FETCHES  # go easy on Workday
    fetches = 0
    for j in jobs:
        text, j["text"] = j.get("text"), None
        ckey = f"{src['key']}|{j['id']}"
        cached = state["details"].get(ckey)
        if cached and "d" in cached:
            j["min_years"], j["desc"] = cached.get("y"), cached["d"]
            j["location"] = cached.get("loc") or j["location"]
            continue
        if src["ats"] in DETAILS and fetches < limit:
            fetches += 1
            try:
                full, locs = DETAILS[src["ats"]](src, j)
            except FetchError:
                full, locs = "", ""
            if full:
                j["min_years"], j["desc"] = min_years(full), tidy_desc(full)
                j["location"] = locs or j["location"]
                state["details"][ckey] = {"y": j["min_years"], "loc": locs, "d": j["desc"], "t": int(time.time())}
                continue
        if cached:   # saved by an older version, without the description
            j["min_years"] = cached.get("y")
            j["location"] = cached.get("loc") or j["location"]
        else:
            j["min_years"] = min_years(text)
        j["desc"] = tidy_desc(j.get("desc") or text)


def company_urls(c):
    return list(c.get("urls") or ([c["url"]] if c.get("url") else []))


def is_workday(company):
    for url in company_urls(company):
        try:
            if detect_source(url)["ats"] == "workday":
                return True
        except ValueError:
            pass
    return False


def is_paused(company):
    """True if every careers site of the company is on a Workday server group that refused us."""
    try:
        srcs = [detect_source(u) for u in company_urls(company)]
    except ValueError:
        return False
    return bool(srcs) and all(s.get("group") in _state["workday_blocked"] for s in srcs)


def workday_boards(company, state):
    """Our notes on each of a company's Workday sites: when we last tried it and last read it."""
    boards = state["workday"]["boards"]
    out = []
    for url in company_urls(company):
        try:
            src = detect_source(url)
        except ValueError:
            continue
        if src["ats"] == "workday":
            out.append(boards.setdefault(src["key"], {"since": int(time.time())}))
    return out


def check_order(companies, state):
    """Workday last, starting with the companies we tried longest ago. One refusal skips
    the rest of that server group, so a fixed order might never reach the companies at the end."""
    workday = [c for c in companies if is_workday(c)]
    others = [c for c in companies if not is_workday(c)]
    return others + sorted(workday, key=lambda c: min(b.get("try", 0) for b in workday_boards(c, state)))


def pause_workday(state, group):
    w, now = state["workday"]["pauses"].setdefault(group, {}), time.time()
    if now >= w.get("paused_until", 0):   # don't count several refusals in one pause twice
        w["refusals"] = w.get("refusals", 0) + 1
    mins = min(WORKDAY_PAUSE_MAX_MINS, WORKDAY_PAUSE_MINS * 2 ** (min(w.get("refusals", 1), 10) - 1))
    w["paused_until"] = int(max(w.get("paused_until", 0), now + mins * 60))
    w["why"] = _state["workday_blocked"][group]


def check_source(src, profile, days, state, only_new, collect=None):
    if src["ats"] != "workday":
        return _check_source(src, profile, days, state, only_new, collect)
    group = src["group"]
    if group in _state["workday_blocked"]:
        raise FetchError(_state["workday_blocked"][group])
    pauses = state["workday"]["pauses"]
    now = int(time.time())
    board = state["workday"]["boards"].setdefault(src["key"], {"since": now})
    last_try, board["try"] = board.get("try", 0), now
    if only_new and board.get("ok"):
        # It may be days since this company's last turn: look back that far, or we'd miss jobs.
        gap = -(-(now - board["ok"]) // 86400)
        days = max(days, min(WORKDAY_CATCH_UP_DAYS, gap))
    try:
        result = _check_source(src, profile, days, state, only_new, collect)
        if only_new:
            board["ok"] = now
        pauses[group] = {"refusals": 0}
        return result
    except FetchError:
        # Refused right after others got through: not this company's fault, so it keeps its
        # place in line. Refused first: it goes to the back, so another one gets a chance.
        if group in _state["workday_blocked"] and pauses.get(group, {}).get("refusals") == 0:
            board["try"] = last_try
        raise
    finally:
        if group in _state["workday_blocked"]:   # refused just now, here or while reading descriptions
            pause_workday(state, group)


def _check_source(src, profile, days, state, only_new, collect=None):
    """collect: {"known": job keys already in skills.db, "jobs": []}. Matching jobs that aren't
    in there yet are added to its "jobs", even ones too old to alert about."""
    ctx = {"days": days, "country": country_hint(profile),
           "places": profile.get("locations") or [], "cache": state}
    raw = FETCHERS[src["ats"]](src, ctx)
    seen = state["seen"].get(src["key"])
    first = seen is None

    def recent(j, max_days):
        if j["age_h"] is not None:
            return j["age_h"] <= max_days * 24
        # The site doesn't show a date: use when we first saw the job (not on our first look).
        t = None if first else seen.get(j["id"])
        return not first and (t is None or time.time() - t <= max_days * 86400)

    if only_new:
        pool = [] if first else [j for j in raw if j["id"] not in seen]
        if src["ats"] not in FULL_BOARD:
            pool = [j for j in pool if recent(j, days)]
    else:
        pool = [j for j in raw if recent(j, days)]
    locs = profile.get("locations") or []
    cand = [j for j in pool if title_ok(j["title"], profile) and loc_ok(j["location"], locs)]
    fresh = []
    if collect is not None:
        fits = {j["id"] for j in cand}
        fresh = [j for j in raw if f"{src['key']}|{j['id']}" not in collect["known"]
                 and j["age_h"] is not None and j["age_h"] <= SKILL_DAYS * 24
                 and (j["id"] in fits or (title_ok(j["title"], profile) and loc_ok(j["location"], locs)))]
    # Jobs to show or alert about come first: descriptions are limited per check.
    enrich(src, cand + [j for j in fresh if j["id"] not in fits] if fresh else cand, profile, state)
    if fresh:
        collect["jobs"] += [dict(j, key=f"{src['key']}|{j['id']}") for j in fresh
                            if j["desc"] and years_ok(j, profile) and loc_ok(j["location"], locs)]
    final = [j for j in cand if years_ok(j, profile) and loc_ok(j["location"], locs)]
    # Only a background check has considered every job for an alert. "today" and "search" may
    # use another role or period, so they mark just the jobs they showed; otherwise the
    # student would never be alerted about the rest. (A first look marks all, as a start point.)
    mark_seen(state, src["key"], raw if only_new or first else final)
    prune_seen(state, src["key"], raw)
    return final, first


def check_company(company, profile, days, state, only_new=False, collect=None):
    """Checks every job site of a company. Returns (site names, matching jobs,
    whether this was the first look at all of them)."""
    labels, jobs, firsts, errors = [], {}, [], []
    for url in company_urls(company):
        try:
            src = detect_source(url)
            found, first = check_source(src, profile, days, state, only_new, collect)
        except (FetchError, ValueError) as e:
            errors.append(e)
            continue
        labels.append(src["label"])
        firsts.append(first)
        for j in found:
            jobs.setdefault(j["url"] or j["id"], j)
    if errors and not labels:
        raise errors[0]
    final = sorted(jobs.values(), key=lambda j: j["age_h"] if j["age_h"] is not None else 1e9)
    return " + ".join(dict.fromkeys(labels)), final, all(firsts)


# --------------------------------------------------------------------------- #
# LinkedIn: links the student opens while signed in (we don't scrape LinkedIn)
# --------------------------------------------------------------------------- #
NOT_A_CITY = {"india", "ind", "in", "usa", "us", "uk", "remote", "hybrid", "onsite", "on-site", "office", "anywhere",
              "multiple locations", "various locations", "home based", "work from home", "apac", "asia"}
CITY_NAMES = {"bangalore": "Bengaluru", "blr": "Bengaluru", "gurgaon": "Gurugram"}   # as LinkedIn writes them


def cities_in(*locations):
    """The cities in job locations, such as "BENGALURU, KARNATAKA, India" or "India - Pune | India - Hyderabad"."""
    out = []
    for place in re.split(r"\s*[|;]\s*", " | ".join(x for x in locations if x)):
        for word in re.split(r"\s*,\s*|\s+[-\u2013]\s+|[()]", place):
            word = word.strip()
            if not word or word.lower() in NOT_A_CITY or re.search(r"\d", word) or len(word) > 30:
                continue
            city = CITY_NAMES.get(word.lower()) or (word.title() if word.isupper() or word.islower() else word)
            if city not in out:
                out.append(city)
            break
    return out


def people_links(company, profile, *locations):
    """Searches for people who could refer the student, in the cities of these jobs if they name any."""
    search = "https://www.linkedin.com/search/results/people/?"
    q = lambda s: search + "keywords=" + urllib.parse.quote(s)
    role = profile.get("role_label") or "software engineer"
    region = "India" if country_hint(profile) == "IND" else ((profile.get("locations") or [""])[0])
    links = []
    if profile.get("college"):
        links.append((f"Alumni from {profile['college']}", q(f"{company} {profile['college']}")))
    nice = " ".join(w.upper() if len(w) <= 3 and w not in ("and", "of") else w.capitalize() for w in role.split())
    cities = cities_in(*locations)[:3]
    for city in cities:
        links.append((f"{nice}s in {city}", q(f"{company} {role} {city}")))
        links.append((f"Recruiters in {city}", q(f"{company} recruiter {city}")))
        links.append((f"Anyone in {city}", q(f"{company} {city}")))
    if not cities:
        links.append((f"{nice}s at {company}", q(f"{company} {role} {region}".strip())))
        links.append((f"Recruiters at {company}", q(f"{company} recruiter {region}".strip())))
    # network F: first-degree connections only
    links.append((f"People you know at {company}", q(company) + "&network=" + urllib.parse.quote('["F"]')))
    return links


# --------------------------------------------------------------------------- #
# Finding a company's job board from its name
# --------------------------------------------------------------------------- #
SUFFIXES = r"\b(inc|incorporated|ltd|limited|llc|llp|pvt|private|corp|corporation|co|company|plc|the|india)\b"


def norm_name(s):
    s = (s or "").lower().replace("&", "and")
    short = re.sub(r"[^a-z0-9]", "", re.sub(SUFFIXES, " ", s))
    return short or re.sub(r"[^a-z0-9]", "", s)


def _refresh_remote_directory():
    if not DIRECTORY_URL:
        return
    try:
        if os.path.exists(REMOTE_DIRECTORY) and time.time() - os.path.getmtime(REMOTE_DIRECTORY) < 86400:
            return
        data = http(DIRECTORY_URL)
        if isinstance(data, dict) and data.get("companies"):
            save_json(REMOTE_DIRECTORY, data)
    except Exception:
        pass


COMPANY_TYPES = ["Product", "Service", "Startup"]   # a company can be more than one


def load_directory(refresh=True):
    if refresh:
        _refresh_remote_directory()
    entries = {}
    for path in (os.path.join(HERE, "companies.json"), REMOTE_DIRECTORY):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        for e in data.get("companies") or []:
            if e.get("name"):
                key = norm_name(e["name"])
                if company_urls(entries.get(key) or {}) and not company_urls(e):
                    continue   # an older list, from before this site could be read
                if not e.get("types") and (entries.get(key) or {}).get("types"):   # an older list doesn't have them
                    e = dict(e, types=entries[key]["types"])
                entries[key] = e
    index = {}
    for e in entries.values():
        for n in [e["name"]] + list(e.get("aliases") or []):
            index.setdefault(norm_name(n), e)
    return index


def company_types(cfg, names):
    """{company: its types}. The ones the student chose come first, then the built-in list's."""
    own = {norm_name(c["name"]): c.get("types") for c in cfg["companies"] if c.get("types")}
    directory, found = load_directory(refresh=False), {}
    for name in names:
        key = norm_name(name)
        types = own.get(key) or (directory.get(key) or {}).get("types") or []
        if types:
            found[name] = [t for t in COMPANY_TYPES if t in types]
    return found


def slug_variants(name):
    words = re.findall(r"[a-z0-9]+", re.sub(SUFFIXES, " ", name.lower().replace("&", "and"))) \
        or re.findall(r"[a-z0-9]+", name.lower())
    out = ["".join(words), "-".join(words)]
    return [s for s in dict.fromkeys(out) if s]


def _probe(ats, slug):
    """Light check: does this board exist, how many jobs, a few examples."""
    try:
        if ats == "greenhouse":
            jobs = http(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs").get("jobs") or []
            sample = [(j.get("title"), (j.get("location") or {}).get("name")) for j in jobs[:3]]
            count, url = len(jobs), f"https://job-boards.greenhouse.io/{slug}"
        elif ats == "lever":
            jobs = http(f"https://api.lever.co/v0/postings/{slug}?mode=json")
            jobs = jobs if isinstance(jobs, list) else []
            sample = [(j.get("text"), (j.get("categories") or {}).get("location")) for j in jobs[:3]]
            count, url = len(jobs), f"https://jobs.lever.co/{slug}"
        elif ats == "ashby":
            jobs = http(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").get("jobs") or []
            sample = [(j.get("title"), j.get("location")) for j in jobs[:3]]
            count, url = len(jobs), f"https://jobs.ashbyhq.com/{slug}"
        else:
            d = http(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=3")
            sample = [(j.get("name"), (j.get("location") or {}).get("city")) for j in d.get("content") or []]
            count, url = d.get("totalFound") or 0, f"https://jobs.smartrecruiters.com/{slug}"
    except FetchError:
        return None
    return {"ats": ats, "url": url, "count": count, "sample": sample} if count else None


def guess_boards(name):
    tasks = [(ats, s) for s in slug_variants(name) for ats in ("greenhouse", "lever", "ashby", "smartrecruiters")]
    with ThreadPoolExecutor(8) as ex:
        hits = [h for h in ex.map(lambda t: _probe(*t), tasks) if h]
    uniq = {h["url"].lower(): h for h in hits}
    return sorted(uniq.values(), key=lambda h: -h["count"])


def resolve_company(name, directory, ask_user=True):
    """Company name -> {"name", "url" (None if we can't read its jobs), "careers"?}."""
    key = norm_name(name)
    entry = directory.get(key)
    if not entry and ask_user:
        close = difflib.get_close_matches(key, list(directory), n=1, cutoff=0.82)
        if close and ask_yes(f"  Did you mean {directory[close[0]]['name']}?", True):
            entry = directory[close[0]]
    if entry:
        c = {"name": entry["name"], "url": entry.get("url"), "careers": entry.get("careers", "")}
        if entry.get("urls"):
            c["urls"] = list(entry["urls"])
        return c
    if not ask_user:
        return None

    print(f"  {name} isn't in the built-in list. Looking for its job board...")
    for hit in guess_boards(name)[:2]:
        print(f"  Found a board on {hit['ats'].title()} with {hit['count']} open jobs, for example:")
        for t, l in hit["sample"]:
            print(f"     - {t}" + (f" ({l})" if l else ""))
        if ask_yes(f"  Is this {name}?", True):
            return {"name": name, "url": hit["url"]}

    print(f"\n  Couldn't find {name} automatically. Open {name}'s careers page, click any job,")
    print("  then click Apply. Copy the link from your browser's address bar and paste it here.")
    link = ask("  Job link (or press Enter to skip)")
    if "." not in link or " " in link.strip():
        print(f"  Skipped. You'll still get LinkedIn links for {name}.")
        return {"name": name, "url": None, "careers": ""}
    try:
        detect_source(link)
        return {"name": name, "url": link}
    except ValueError:
        print(f"  That careers site isn't one this script can read, so it can't check {name}'s jobs.")
        print(f"  You'll still get LinkedIn links for {name}.")
        return {"name": name, "url": None, "careers": link}


# --------------------------------------------------------------------------- #
# Config / state
# --------------------------------------------------------------------------- #
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_config():
    cfg = load_json(CONFIG_PATH, None) or json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, json.loads(json.dumps(v)))
    return cfg


def load_state():
    st = load_json(STATE_PATH, {})
    st.setdefault("seen", {})
    st.setdefault("details", {})
    st.setdefault("alerts", [])
    st.setdefault("workday", {}).setdefault("boards", {})
    st["workday"].setdefault("pauses", {})
    return st


def mark_seen(state, key, jobs):
    now = int(time.time())
    seen = state["seen"].setdefault(key, {})
    for j in jobs:
        seen.setdefault(j["id"], now)


def prune_seen(state, key, jobs):
    """Forget old jobs, but never ones still on the site: we'd alert about them again."""
    if not jobs:
        return
    listed = {j["id"] for j in jobs}
    cutoff = time.time() - SEEN_KEEP_DAYS * 86400
    ids = state["seen"].get(key) or {}
    if len(ids) > SEEN_MAX or any(t < cutoff and i not in listed for i, t in ids.items()):
        keep = sorted(((i in listed, t, i) for i, t in ids.items() if i in listed or t >= cutoff), reverse=True)
        state["seen"][key] = {i: t for _, t, i in keep[:max(SEEN_MAX, len(listed))]}


def save_state(state):
    det_cut = time.time() - 60 * 86400
    state["details"] = {k: v for k, v in state["details"].items() if v.get("t", 0) >= det_cut}
    state["alerts"] = state["alerts"][-300:]
    save_json(STATE_PATH, state)


def split_names(items):
    joined = " ".join(items)
    names = joined.split(",") if "," in joined else items
    return [n.strip() for n in names if n.strip()]


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
def notify_desktop(title, msg):
    system = platform.system()
    try:
        if system == "Darwin":
            esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", f'display notification "{esc(msg)}" with title '
                                               f'"{esc(title)}" sound name "Glass"'],
                           check=False, timeout=10, capture_output=True)
        elif system == "Windows":
            esc = lambda s: s.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$n=New-Object System.Windows.Forms.NotifyIcon;"
                  "$n.Icon=[System.Drawing.SystemIcons]::Information;"
                  f"$n.BalloonTipTitle='{esc(title)}';$n.BalloonTipText='{esc(msg)}';"
                  "$n.Visible=$true;$n.ShowBalloonTip(10000);Start-Sleep -Seconds 8;$n.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                           check=False, timeout=30, capture_output=True, **_no_window())
        else:
            subprocess.run(["notify-send", title, msg], check=False, timeout=10, capture_output=True)
    except Exception as e:
        log(f"(desktop notification failed: {e})")


def _ascii(s):
    return s.encode("ascii", "ignore").decode()


def notify_ntfy(topic, title, msg, url, actions=()):
    headers = {"Title": _ascii(title), "Tags": "briefcase", "User-Agent": UA}
    if url:
        headers["Click"] = url
    if actions:
        headers["Actions"] = "; ".join(f"view, {_ascii(label)[:40]}, {link}" for label, link in actions[:2])
    req = urllib.request.Request(f"https://ntfy.sh/{urllib.parse.quote(topic)}",
                                 data=msg.encode("utf-8"), headers=headers, method="POST")
    urllib.request.urlopen(req, timeout=TIMEOUT).read()


def notify_telegram(token, chat_id, text):
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text,
                                   "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage",
                           data=body, timeout=TIMEOUT).read()


def send_notice(cfg, title, msg, desktop_hint, url=None):
    """One alert that isn't about a particular job, on every channel the student uses."""
    n = cfg.get("notify") or {}
    if n.get("desktop", True):
        notify_desktop(title, f"{msg} {desktop_hint}")
    try:
        if n.get("ntfy_topic"):
            notify_ntfy(n["ntfy_topic"], title, msg, url)
        if n.get("telegram_bot_token") and n.get("telegram_chat_id"):
            notify_telegram(n["telegram_bot_token"], n["telegram_chat_id"], f"{title}\n{msg}")
    except Exception as e:
        log(f"(phone alert failed: {e})")


def send_alerts(cfg, company, jobs, people):
    n = cfg.get("notify") or {}
    if n.get("desktop", True):
        first = jobs[0]
        more = f" (+{len(jobs) - 1} more)" if len(jobs) > 1 else ""
        notify_desktop(f"New job at {company}", f"{first['title']}{more}. Open alerts.html for links.")
    for j in jobs[:5]:
        msg = f"{j['title']}\n{j['location']}".strip()
        if n.get("ntfy_topic"):
            try:
                notify_ntfy(n["ntfy_topic"], f"New job at {company}", msg, j["url"], people[:2])
            except Exception as e:
                log(f"(ntfy failed: {e})")
        if n.get("telegram_bot_token") and n.get("telegram_chat_id"):
            try:
                ppl = "\n".join(f"{label}: {link}" for label, link in people)
                notify_telegram(n["telegram_bot_token"], n["telegram_chat_id"],
                                f"New job at {company}\n{msg}\nApply: {j['url']}\n\n{ppl}")
            except Exception as e:
                log(f"(telegram failed: {e})")


# --------------------------------------------------------------------------- #
# Output: terminal + an HTML page with clickable links
# --------------------------------------------------------------------------- #
CSS = """
body{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
     margin:0;background:#f5f6f8;color:#1c2330}
main{max-width:860px;margin:0 auto;padding:28px 16px 64px}
h1{font-size:22px;margin:0 0 4px}.sub{color:#5a6374;margin:0 0 22px}
section{background:#fff;border:1px solid #e1e5ea;border-radius:10px;padding:16px 18px;margin:0 0 14px}
h2{font-size:17px;margin:0 0 8px}h2 small{font-weight:400;color:#5a6374;font-size:13px}
.job{border-top:1px solid #edf0f3;padding:10px 0}.job:first-of-type{border-top:0;padding-top:2px}
.t{font-weight:600}.meta{color:#5a6374;font-size:13px}
.tag{display:inline-block;border-radius:4px;padding:0 6px;font-size:12px;margin-left:6px;background:#e6f2ea;color:#1d6a3a}
.tag.y{background:#fbefdf;color:#86500f}
a.b,button.b{display:inline-block;margin:6px 8px 0 0;padding:4px 11px;border-radius:6px;border:1px solid #c8d0db;
    text-decoration:none;color:#1c2330;font-size:13px}
form.r{display:inline}button.b{font-family:inherit;line-height:inherit;background:#fff;cursor:pointer}
a.b.apply{background:#1d5dbd;border-color:#1d5dbd;color:#fff}
.people{margin-top:10px;padding-top:8px;border-top:1px dashed #e1e5ea;font-size:13px;color:#5a6374}
.none{color:#5a6374;font-size:14px}.err{color:#a3332b;font-size:14px}
.desc{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px;margin:8px 0 4px;padding:10px 12px;
      background:#f5f6f8;border-radius:6px;max-height:420px;overflow:auto}
details{margin-top:8px}summary{cursor:pointer;color:#5a6374}
"""


def _resume_button(url, label):
    """Sends the click to the helper (see "Generate resume" below). Needs no JavaScript."""
    return (f'<form class="r" method="post" target="_blank" action="{html.escape(helper_url("job", job_key(url)))}">'
            f'<button class="b">{label}</button></form>')


def _resume_html(url, link=None):
    """link: how to link to a file. The alerts page opens the files directly."""
    e = html.escape
    r = RESUMES.get(url)
    if not r:
        return _resume_button(url, "Generate resume") if RESUME_BUTTONS else ""
    if r["status"] == "ready":
        alerts_page, link = not link, link or (lambda p: pathlib.Path(p).as_uri())
        files = "".join(f'<a class="b" href="{e(link(p))}" target="_blank">{label}</a>'
                        for p, label in ((r["pdf"], "Resume (PDF)"), (r["docx"], "Edit in Word")) if p and os.path.exists(p))
        if not files and RESUME_BUTTONS:   # the student deleted them
            return _resume_button(url, "Generate resume")
        total = len(r["matched"]) + len(r["missing"])
        gaps = (f'<div class="meta">Resume has {len(r["matched"])} of the {total} skills this job names.'
                + (f' Not on it: {e(", ".join(r["missing"]))}.' if r["missing"] else "") + "</div>" if total else "")
        gaps += "".join(f'<div class="meta">Check before you send it: {e(n)}.</div>' for n in r["notes"])
        failed = f'<div class="meta">A new one couldn\'t be written: {e(r["error"])}. This one is unchanged.</div>' if r["error"] else ""
        if RESUME_BUTTONS:
            files += (f'<a href="{e(helper_url("job", job_key(url)))}" target="_blank">Regenerate or delete</a>' if alerts_page else
                      f'<form class="r" method="post" action="{e(helper_url("job", job_key(url), "again-%s" % r["made"]))}">'
                      '<button class="b">Regenerate</button></form>'
                      f'<form class="r" method="post" action="{e(helper_url("job", job_key(url), "delete"))}">'
                      '<button class="b">Delete</button></form>'
                      '<div class="meta">Regenerating takes a minute or two and uses your OpenRouter credit. Either way, this '
                      'resume moves to the Deleted folder inside Job Alert Resumes.</div>')
        return files + failed + gaps
    if r["status"] == "waiting":
        return (_resume_button(url, "Resume: see progress") if RESUME_BUTTONS else
                '<div class="meta">Your resume for this job is being written.</div>')
    return ((_resume_button(url, "Try the resume again") if RESUME_BUTTONS else "")
            + f'<div class="meta">No resume yet: {e(r["error"] or "it could not be written")}.</div>')


def _job_html(j, profile):
    e = html.escape
    tags = f'<span class="tag">{e(age_label(j))}</span>'
    if j.get("min_years") is not None:
        cls = "tag" if years_ok(j, profile) else "tag y"
        tags += f'<span class="{cls}">asks for {j["min_years"]}+ yrs</span>'
    desc = (f'<details><summary>Job description</summary><div class="desc">{e(j["desc"])}</div></details>'
            if j.get("desc") else "")
    return (f'<div class="job"><div class="t">{e(j["title"])}{tags}</div>'
            f'<div class="meta">{e(j["location"] or "Location not shown")}</div>'
            f'<a class="b apply" href="{e(j["url"])}" target="_blank" rel="noopener">Apply</a>{_resume_html(j["url"])}{desc}</div>')


def _people_html(people):
    e = html.escape
    links = "".join(f'<a class="b" href="{e(u)}" target="_blank" rel="noopener">{e(l)}</a>' for l, u in people)
    return f'<div class="people">Ask for a referral (opens LinkedIn):<br>{links}</div>'


RESUMES = {}   # job url -> its resume, refreshed each time a page is written
RESUME_BUTTONS = False   # only the alerts page has them: the helper looks jobs up in the saved alerts


def write_results_html(path, heading, subtitle, blocks, profile, notice=""):
    e = html.escape
    try:
        RESUMES.clear()
        RESUMES.update(resume.by_url())
    except sqlite3.Error as err:
        log(f"(resume database: {err})")
    with_jobs = [b for b in blocks if b["jobs"]]
    without = [b for b in blocks if not b["jobs"]]
    parts = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>{e(heading)}</title><style>{CSS}</style></head><body><main>"
             f"<h1>{e(heading)}</h1><p class='sub'>{e(subtitle)}"
             + (f" <a href='{e(helper_url(''))}'>Open your dashboard</a>" if os.path.exists(HELPER_PATH) else "")
             + (" <a href='skills.html'>See the skills these jobs ask for</a>" if os.path.exists(SKILLS_HTML) else "")
             + f"</p>{notice}"]
    for b in with_jobs:
        parts.append(f"<section><h2>{e(b['name'])} <small>{len(b['jobs'])} job(s) &middot; "
                     f"{e(b.get('label', ''))}</small></h2>")
        parts += [_job_html(j, profile) for j in b["jobs"]]
        parts.append(_people_html(b["people"]) + "</section>")
    for b in without:
        parts.append(f"<section><h2>{e(b['name'])} <small>{e(b.get('label', ''))}</small></h2>")
        link = (f" <a href='{e(b['careers'])}' target='_blank' rel='noopener'>Open their careers page</a>"
                if b.get("careers") else "")
        if b.get("error"):
            parts.append(f"<div class='err'>Couldn't check: {e(b['error'])}.{link}</div>")
        elif b.get("unsupported"):
            parts.append(f"<div class='none'>This script can't read {e(b['name'])}'s careers site.{link}</div>")
        else:
            parts.append("<div class='none'>No matching jobs in this period.</div>")
        parts.append(_people_html(b["people"]) + "</section>")
    parts.append("</main></body></html>")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Written aside, then swapped in: the helper and a background check can both be writing this page.
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        os.chmod(tmp, 0o600)   # the resume buttons hold the helper's key
        f.write("".join(parts))
    os.replace(tmp, path)


def stale_companies(companies, state):
    """Workday companies the background checks haven't managed to read for a day or more."""
    cutoff = time.time() - STALE_HOURS * 3600
    return [c for c in companies
            if any(max(b.get("ok", 0), b["since"]) < cutoff for b in workday_boards(c, state))]


def _stale_html(stale):
    if not stale:
        return ""
    e = html.escape
    links = "".join(f'<a class="b" href="{e(company_urls(c)[0])}" target="_blank" rel="noopener">{e(c["name"])}</a>'
                    for c in stale)
    return (f"<section><div class='err'>{len(stale)} companies couldn't be checked in the last day, because "
            f"Workday's security check is refusing this script. New jobs there won't show up here.</div>"
            f"<details><summary>Open their careers pages yourself</summary>{links}</details></section>")


def warn_stale(cfg, stale, state):
    w = state["workday"]
    if not stale:
        return
    if time.time() - w.get("warned", 0) < STALE_REMIND_DAYS * 86400:
        return
    w["warned"] = int(time.time())
    names = ", ".join(c["name"] for c in stale[:3]) + (f" and {len(stale) - 3} more" if len(stale) > 3 else "")
    title, msg = "Some companies aren't being checked", f"Workday's security check is refusing this script for {names}."
    log(f"{title}: {msg}")
    send_notice(cfg, title, msg, "Open alerts.html for links.", company_urls(stale[0])[0])


def write_alerts_html(state, profile, stale=()):
    global RESUME_BUTTONS
    try:
        RESUME_BUTTONS = _resumes_on(load_config())
        _write_alerts_html(state, profile, stale)
    finally:
        RESUME_BUTTONS = False


def _write_alerts_html(state, profile, stale):
    by_company = []
    for a in reversed(state["alerts"]):
        by_company.append({"name": f"{a['company']} - {a['when']}", "label": "",
                           "jobs": [a["job"]], "people": people_links(a["company"], profile, a["job"].get("location"))})
    fetched = state.get("last_fetch")
    last_fetch = (datetime.fromtimestamp(fetched).strftime("%d %b %Y, %I:%M %p")
                  if fetched else "Not fetched yet")
    subtitle = f"Newest first. Last fetched: {last_fetch}. Click Apply as early as you can."
    write_results_html(ALERTS_HTML, "New job alerts", subtitle,
                       by_company or [{"name": "No alerts yet", "jobs": [], "people": []}], profile,
                       notice=_stale_html(stale))


# --------------------------------------------------------------------------- #
# Skills: which ones the matching jobs ask for. Jobs and skills are saved in
# skills.db (SQLite); the ranking is redone on the first check of each day.
# --------------------------------------------------------------------------- #
# category -> {skill: pattern}. Patterns ignore case unless they start with "=",
# which is for names that are also ordinary words (Go, React, Spring).
SKILLS = {
    "Languages": {
        "Java": r"\bjava\b(?!\s?script)", "Python": r"\bpython\b", "C++": r"\bc\+\+",
        "C": r"=\bC\b(?=\s*(?:,|/|or|and)\s*(?:C\+\+|C#|Java\b|Python))", "C# / .NET": r"\bc#|\.net\b",
        "Go": r"=\bGolang\b|(?:[,/(]\s*|\bor |\band |\bin )Go\b(?=\s*(?:[,/).;]|or\b|and\b))",
        "JavaScript": r"\bjavascript\b", "TypeScript": r"\btypescript\b", "Kotlin": r"\bkotlin\b",
        "Swift": r"=\bSwift\b", "Objective-C": r"\bobjective-c\b", "Scala": r"\bscala\b", "Rust": r"=\bRust\b",
        "Ruby": r"\bruby\b", "PHP": r"\bphp\b", "SQL": r"\bsql\b", "Shell / Bash": r"\bbash\b|\bshell script",
        "R": r"=\bR\b(?=\s*(?:,|/|or|and)\s*(?:Python|SQL|SAS))|Python(?:,|/| or| and)\s*R\b",
        "MATLAB": r"\bmatlab\b", "Verilog / VHDL": r"\b(?:system)?verilog\b|\bvhdl\b",
    },
    "Frameworks and web": {
        "React": r"=\bReact(?:\.?js| Native)?\b(?! (?:quickly|fast|to)\b)", "Angular": r"=\bAngular(?:JS)?\b", "Vue": r"\bvue(?:\.?js)?\b",
        "Node.js": r"\bnode\.?js\b", "Spring / Spring Boot": r"=\bSpring ?(?:Boot|MVC|Cloud|Framework)\b|\bJava[ ,/]+(?:and )?Spring\b",
        "Django / Flask": r"=(?i:\bdjango\b|\bfastapi\b)|\bFlask\b", "HTML / CSS": r"\bhtml5?\b|\bcss3?\b",
        "REST APIs": r"=\bREST(?:ful)?\b", "GraphQL": r"\bgraphql\b", "gRPC": r"\bgrpc\b",
        "API development": r"\bapis?\b", "Android": r"=\bAndroid\b", "iOS": r"=\biOS\b",
    },
    "Cloud and DevOps": {
        "AWS": r"\baws\b|amazon web services", "Google Cloud": r"\bgcp\b|google cloud", "Azure": r"\bazure\b",
        "Oracle Cloud": r"=\bOCI\b|Oracle Cloud", "Docker / containers": r"\bdocker\b|\bcontaineri[sz]|\bcontainers\b",
        "Kubernetes": r"\bkubernetes\b|\bk8s\b", "Terraform / IaC": r"\bterraform\b|infrastructure[- ]as[- ]code",
        "Ansible": r"\bansible\b", "CI/CD": r"\bci ?/ ?cd\b|continuous (?:integration|delivery|deployment)",
        "Jenkins": r"\bjenkins\b", "Git": r"=\bGit\b|\bGitHub\b|\bGitLab\b", "Linux / Unix": r"\blinux\b|\bunix\b",
        "DevOps": r"\bdevops\b", "Networking": r"\btcp ?/ ?ip\b|\bnetworking (?:protocols|concepts|fundamentals)|computer network",
        "Monitoring / observability": r"\bobservability\b|\bmonitoring\b|\bgrafana\b|\bprometheus\b|\bdatadog\b|\bsplunk\b",
    },
    "Data": {
        "Relational databases": r"\brelational\b|\bpostgres(?:ql)?\b|\bmysql\b|\brdbms\b|\boracle database\b",
        "NoSQL": r"\bnosql\b|\bmongodb\b|\bdynamodb\b|\bcassandra\b", "Redis / caching": r"\bredis\b|\bcaching\b",
        "Kafka / event streaming": r"\bkafka\b|event[- ]driven|event streaming|stream processing",
        "Spark": r"=\bSpark\b", "Hadoop / Hive": r"=(?i:\bhadoop\b)|\bHive\b", "Airflow": r"\bairflow\b",
        "Data pipelines / ETL": r"\betl\b|\belt\b|data pipelines?", "Data warehousing": r"data warehous|\bsnowflake\b|\bbigquery\b|\bredshift\b",
        "Data modeling": r"data model", "Tableau / Power BI": r"\btableau\b|\bpower ?bi\b", "Excel": r"=(?:Microsoft|MS) Excel\b|\bExcel(?=[,/)])",
        "Statistics / A/B testing": r"\bstatistic(?:s|al)\b|\ba/b test", "Elasticsearch": r"\belastic ?search\b|\bopensearch\b",
    },
    "AI": {
        "Machine learning": r"=(?i:\bmachine learning\b)|\bML\b", "Deep learning": r"\bdeep learning\b",
        "Generative AI / LLMs": r"\bgenerative ai\b|\bgen ?ai\b|\bllms?\b|large language model",
        "AI agents": r"\bagentic\b|\bai agents?\b", "PyTorch / TensorFlow": r"\bpytorch\b|\btensorflow\b",
        "NLP": r"\bnlp\b|natural language processing", "Computer vision": r"\bcomputer vision\b",
        "AI coding tools": r"=\bCursor\b|\bClaude Code\b|(?i:\bcopilot\b|\bai[- ](?:assisted|powered) (?:coding|development|engineering|software)|\bcoding (?:assistants?|agents?)\b)",
    },
    "Engineering": {
        "System design / architecture": r"\bsystems? design\b|\barchitect(?:ure|ures|ural|ing)\b",
        "Distributed systems": r"\bdistributed (?:systems?|computing|services|applications)\b",
        "Scalable systems": r"\bscalab(?:le|ility)\b|\blarge[- ]scale\b|\bat scale\b",
        "Reliability / high availability": r"\breliab(?:le|ility)\b|\bhigh(?:ly)?[- ]availab",
        "Performance optimization": r"\bperformance (?:optimi[sz]|tuning|engineering)|\blow[- ]latency\b|optimi[sz](?:e|ing) (?:\w+ )?performance",
        "Microservices": r"\bmicro[- ]?services?\b", "Object-oriented design": r"\bobject[- ]oriented\b|\boop\b",
        "Design patterns": r"\bdesign patterns?\b", "Data structures and algorithms": r"\bdata structures?\b|\balgorithms?\b",
        "Multithreading": r"\bmulti-?thread|\bconcurren(?:t|cy)\b", "Operating systems": r"\boperating systems?\b",
        "Security": r"\b(?:application|cloud|information|data|network|software|cyber) ?security\b|\bsecure (?:coding|software|code|design)|\bsecurity (?:best practices|principles|standards)",
        "Embedded / firmware": r"\bembedded (?:systems?|software|c\b|linux)|\bfirmware\b", "FPGA / ASIC": r"\bfpga\b|\basic\b(?=[ ,/]*(?:design|verif|fpga|soc))|\brtl\b",
    },
    "Testing": {
        "Testing": r"\btest(?:ing|s|able)?\b", "Unit testing": r"\bunit[- ]test", "Integration testing": r"\bintegration[- ]test",
        "Test automation": r"\btest automation\b|\bautomated test|\bautomation framework", "Selenium": r"\bselenium\b",
        "Debugging / troubleshooting": r"\bdebug|\btroubleshoot", "Code reviews": r"\bcode reviews?\b|\breview(?:ing)? code\b",
    },
    "Ways of working": {
        "Agile / Scrum": r"\bagile\b|\bscrum\b", "Software development lifecycle": r"\bsdlc\b|development life ?-?cycle",
        "On-call / operational excellence": r"\bon-?call\b|\boperational excellence\b", "Technical documentation": r"\bdesign docs?\b|\btechnical (?:documentation|writing)\b|\bdocumentation\b",
        "Mentoring": r"\bmentor", "Cross-functional work": r"\bcross[- ]functional", "Stakeholder management": r"\bstakeholders?\b",
        "Product roadmap": r"\broadmaps?\b", "Project management": r"\b(?:project|program) management\b", "Jira": r"\bjira\b",
    },
}


SKILL_RES = [(name, category, re.compile(p[1:]) if p.startswith("=") else re.compile(p, re.I))
             for category, skills in SKILLS.items() for name, p in skills.items()]
SKILLS_VERSION = hashlib.sha1(json.dumps(SKILLS).encode()).hexdigest()[:12]


def find_skills(text):
    return [name for name, _, pattern in SKILL_RES if pattern.search(text)]


def _today():
    return f"{datetime.now():%Y-%m-%d}"


def profile_key(profile):
    """Rankings are per role, experience and place, so changing those starts a new one."""
    what = [sorted(profile.get("roles") or []), profile.get("level"), sorted(profile.get("locations") or [])]
    return hashlib.sha1(json.dumps(what).encode()).hexdigest()[:12]


def skills_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(SKILLS_DB, timeout=15)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT, profile TEXT, company TEXT, title TEXT, location TEXT, url TEXT,
            posted INTEGER, saved INTEGER, description TEXT, skills_version TEXT, PRIMARY KEY (id, profile));
        CREATE TABLE IF NOT EXISTS skills (skill TEXT PRIMARY KEY, category TEXT);
        CREATE TABLE IF NOT EXISTS job_skills (
            job_id TEXT, profile TEXT, skill TEXT, PRIMARY KEY (job_id, profile, skill));
        CREATE TABLE IF NOT EXISTS rankings (
            day TEXT, profile TEXT, rank INTEGER, skill TEXT, jobs INTEGER, companies INTEGER, score REAL,
            PRIMARY KEY (day, profile, skill));
        CREATE TABLE IF NOT EXISTS ranking_runs (
            day TEXT, profile TEXT, skills_version TEXT, PRIMARY KEY (day, profile));
        CREATE TABLE IF NOT EXISTS skill_news (
            day TEXT, profile TEXT, skill TEXT, kind TEXT, rank INTEGER, was INTEGER, jobs INTEGER,
            sent INTEGER DEFAULT 0, PRIMARY KEY (day, profile, skill));
    """)
    return con


def _save_job_skills(con, job_id, profile, text):
    con.execute("DELETE FROM job_skills WHERE job_id=? AND profile=?", (job_id, profile))
    con.executemany("INSERT INTO job_skills VALUES (?,?,?)", [(job_id, profile, s) for s in find_skills(text)])
    con.execute("UPDATE jobs SET skills_version=? WHERE id=? AND profile=?", (SKILLS_VERSION, job_id, profile))


def skill_collector(profile):
    """See _check_source. None (collect nothing) if the database can't be used: skills are an
    extra, so a problem here must never stop the job alerts."""
    try:
        con = skills_db()
        known = {i for (i,) in con.execute("SELECT id FROM jobs WHERE profile=?", (profile_key(profile),))}
        con.close()
        return {"known": known, "jobs": []}
    except sqlite3.Error as e:
        log(f"(skills database: {e})")
        return None


def save_skill_jobs(company, collect, profile):
    if not collect or not collect["jobs"]:
        return
    jobs, collect["jobs"] = collect["jobs"], []
    key, now = profile_key(profile), int(time.time())
    try:
        con = skills_db()
        with con:
            for j in jobs:
                con.execute("INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                            (j["key"], key, company, j["title"], j["location"], j["url"],
                             int(now - j["age_h"] * 3600), now, j["desc"]))
                _save_job_skills(con, j["key"], key, j["desc"])
        con.close()
        collect["known"].update(j["key"] for j in jobs)
    except sqlite3.Error as e:
        log(f"(skills database: {e})")


def rank_skills_daily(cfg):
    """The first check of each day ranks the skills again, and alerts about what's new."""
    profile = cfg["profile"]
    key = profile_key(profile)
    try:
        con = skills_db()
        done = con.execute("SELECT 1 FROM rankings WHERE day=? AND profile=? LIMIT 1", (_today(), key)).fetchone()
        con.close()
        if not done or not os.path.exists(SKILLS_HTML):
            rank_skills(profile)
        # Separate from ranking: running "skills" by hand ranks too, and mustn't swallow the alert.
        con = skills_db()
        with con:
            news = con.execute("SELECT skill, kind, rank, was, jobs FROM skill_news WHERE day=? AND profile=? "
                               "AND sent=0 ORDER BY rank", (_today(), key)).fetchall()
            con.execute("UPDATE skill_news SET sent=1 WHERE day=? AND profile=?", (_today(), key))
        con.close()
    except (sqlite3.Error, OSError) as e:
        log(f"(skills ranking: {e})")
        return
    if news:
        msg = skill_news_text(news)
        log(f"Skills: {msg}")
        send_notice(cfg, "Skills in demand changed", msg, "Open skills.html for the jobs.")


def find_skill_news(con, key, today):
    """Compare today's ranking with earlier ones and save what's worth telling the student:
    a skill never ranked before, one that climbed into the top SKILL_TOP, or a new number 1."""
    last = con.execute("SELECT MAX(day) FROM rankings WHERE profile=? AND day<?", (key, today)).fetchone()[0]
    if not last:
        return   # the first ranking: everything would be new
    version = con.execute("SELECT skills_version FROM ranking_runs WHERE profile=? AND day=?", (key, last)).fetchone()
    if version and version[0] != SKILLS_VERSION:
        return   # the script's own skill list changed, so differences aren't about the jobs
    week = min(last, f"{datetime.now() - timedelta(days=SKILL_NEWS_DAYS):%Y-%m-%d}")
    ranked = {x for (x,) in con.execute("SELECT DISTINCT skill FROM rankings WHERE profile=? AND day<?", (key, today))}
    best = dict(con.execute("SELECT skill, MIN(rank) FROM rankings WHERE profile=? AND day>=? AND day<? "
                            "GROUP BY skill", (key, week, today)))
    was = dict(con.execute("SELECT skill, rank FROM rankings WHERE profile=? AND day=?", (key, last)))
    for skill, rank, jobs in con.execute("SELECT skill, rank, jobs FROM rankings WHERE profile=? AND day=?",
                                         (key, today)).fetchall():
        if rank == 1 and best.get(skill) != 1:
            kind = "first"
        elif skill not in ranked:
            kind = "new"
        elif rank <= SKILL_TOP < best.get(skill, SKILL_TOP + 1):
            kind = "top"
        else:
            continue
        con.execute("INSERT OR IGNORE INTO skill_news VALUES (?,?,?,?,?,?,?,0)",
                    (today, key, skill, kind, rank, was.get(skill), jobs))


def skill_news_text(news, limit=3):
    parts = []
    for kind, label in (("first", "Now number 1"), ("top", f"Into the top {SKILL_TOP}"), ("new", "New")):
        names = []
        for skill, k, rank, was, _ in news:
            if k == kind:
                notes = ([] if kind == "first" else [f"#{rank}"]) + ([f"was #{was}"] if was else [])
                names.append(f"{skill} ({', '.join(notes)})" if notes else skill)
        if names:
            more = f" and {len(names) - limit} more" if len(names) > limit else ""
            parts.append(f"{label}: {', '.join(names[:limit])}{more}.")
    return " ".join(parts)


def _count_skills(con, key):
    """(jobs of the last SKILL_DAYS days, [(skill, jobs, companies, score, numbers of its jobs)], most wanted first)."""
    jobs = con.execute("SELECT id, company, title, location, url, posted FROM jobs WHERE profile=? "
                       "AND posted >= ? ORDER BY posted DESC", (key, int(time.time()) - SKILL_DAYS * 86400)).fetchall()
    number = {j[0]: i for i, j in enumerate(jobs)}
    wanted = {}
    for job_id, skill in con.execute("SELECT job_id, skill FROM job_skills WHERE profile=?", (key,)):
        if job_id in number:
            wanted.setdefault(skill, []).append(number[job_id])
    companies = len({j[1] for j in jobs})
    rows = []
    for skill, idx in wanted.items():
        n = len({jobs[i][1] for i in idx})
        rows.append((skill, len(idx), n, (len(idx) / len(jobs) + n / companies) / 2, sorted(idx)))
    rows.sort(key=lambda x: (-x[3], -x[1], x[0]))
    return jobs, rows


def _skills_report(con, key, jobs, rows):
    """What the skills pages show: the ranking with its jobs and the change since a week ago, and this week's news."""
    today = _today()
    news = con.execute("SELECT day, skill, kind, rank, was, jobs FROM skill_news WHERE profile=? AND day>? "
                       "ORDER BY day DESC, rank", (key, f"{datetime.now() - timedelta(days=SKILL_NEWS_DAYS):%Y-%m-%d}")
                       ).fetchall()
    # Compare with a week ago, or the oldest ranking if there isn't one from then.
    week = f"{datetime.now() - timedelta(days=7):%Y-%m-%d}"
    days = [d for (d,) in con.execute("SELECT DISTINCT day FROM rankings WHERE profile=? AND day < ? "
                                      "ORDER BY day", (key, today))]
    before = max([d for d in days if d <= week], default=days[0] if days else None)
    old = dict(con.execute("SELECT skill, rank FROM rankings WHERE profile=? AND day=?", (key, before)))
    category = {name: cat for name, cat, _ in SKILL_RES}
    return {"jobs": [{"t": j[2], "c": j[1], "l": j[3], "u": j[4], "p": j[5]} for j in jobs],
            "skills": [{"n": x[0], "g": category.get(x[0], ""), "j": x[4], "r": i, "o": old.get(x[0])}
                       for i, x in enumerate(rows, 1)],
            "before": f"{datetime.strptime(before, '%Y-%m-%d'):%d %b}" if before else None}, news


def rank_skills(profile):
    """Ranks skills over the matching jobs of the last SKILL_DAYS days and writes the page.
    Half the score is the share of jobs asking for a skill, half the share of companies, so
    one company with many openings doesn't decide the order. False if there are no jobs yet."""
    key, today, now = profile_key(profile), _today(), int(time.time())
    con = skills_db()
    with con:
        con.execute("DELETE FROM jobs WHERE posted < ?", (now - SKILL_KEEP_DAYS * 86400,))
        con.execute("DELETE FROM job_skills WHERE NOT EXISTS (SELECT 1 FROM jobs WHERE id=job_id "
                    "AND jobs.profile=job_skills.profile)")
        for table in ("rankings", "ranking_runs", "skill_news"):
            con.execute(f"DELETE FROM {table} WHERE day < ?",
                        (f"{datetime.now() - timedelta(days=SKILL_KEEP_DAYS):%Y-%m-%d}",))
        # The skill list changed since these were read: look through the saved descriptions again.
        for job_id, text in con.execute("SELECT id, description FROM jobs WHERE profile=? AND skills_version "
                                        "IS NOT ?", (key, SKILLS_VERSION)).fetchall():
            _save_job_skills(con, job_id, key, text)
        con.execute("DELETE FROM skills")
        con.executemany("INSERT INTO skills VALUES (?,?)", [(name, cat) for name, cat, _ in SKILL_RES])

        jobs, rows = _count_skills(con, key)
        con.execute("DELETE FROM rankings WHERE day=? AND profile=?", (today, key))
        con.executemany("INSERT INTO rankings VALUES (?,?,?,?,?,?,?)",
                        [(today, key, i, x[0], x[1], x[2], round(x[3], 4)) for i, x in enumerate(rows, 1)])
        con.execute("INSERT OR REPLACE INTO ranking_runs VALUES (?,?,?)", (today, key, SKILLS_VERSION))
        find_skill_news(con, key, today)
        data, news = _skills_report(con, key, jobs, rows)
    con.close()
    if not jobs:
        return False
    write_skills_html(data, profile, news)
    return True


SKILLS_CSS = """
.bar{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 14px}
.bar label{font-size:13px;color:#5a6374}.bar .grow{flex:1 1 180px}
.bar select,.bar input{display:block;width:100%;box-sizing:border-box;margin-top:3px;padding:7px 9px;font:inherit;
     font-size:14px;color:#1c2330;background:#fff;border:1px solid #c8d0db;border-radius:6px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;font-weight:400;font-size:13px;color:#5a6374;padding:0 8px 8px}
td{border-top:1px solid #edf0f3;padding:8px;vertical-align:middle}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.s{cursor:pointer}tr.s:hover td{background:#f5f6f8}
.s button{all:unset;cursor:pointer;font-weight:600}.s button:focus-visible{outline:2px solid #1d5dbd;outline-offset:3px;border-radius:2px}
.g{color:#5a6374;font-size:13px}.m{width:30%}.m div{height:10px;background:#1d5dbd;border-radius:0 4px 4px 0;min-width:2px}
.open ul{margin:0;padding:0 0 4px;list-style:none}.open li{padding:5px 0}.open td{border-top:0;padding-top:0}
.news ul{margin:0;padding:0;list-style:none;font-size:14px}.news li{padding:3px 0}.news b{font-weight:600}
.open a{color:#1d5dbd}.note{font-size:13px;color:#5a6374;margin:0 0 12px}
@media(max-width:640px){.hide{display:none}.m{width:24%}td,th{padding-left:4px;padding-right:4px}}
"""
SKILLS_JS = """
const D=JSON.parse(document.getElementById('data').textContent),$=i=>document.getElementById(i);
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const uniq=a=>[...new Set(a)];let open=null;
const plural=(n,one,many)=>n+' '+(n===1?one:many);
for(const c of uniq(D.jobs.map(j=>j.c)).sort()){const n=D.jobs.filter(j=>j.c===c).length;$('co').add(new Option(c+' ('+n+')',c))}
for(const g of uniq(D.skills.map(s=>s.g)))$('cat').add(new Option(g,g));
function draw(){
  const co=$('co').value,cat=$('cat').value,q=$('q').value.trim().toLowerCase();
  const total=D.jobs.filter(j=>!co||j.c===co).length;
  let rows=D.skills.map(s=>({...s,k:co?s.j.filter(i=>D.jobs[i].c===co):s.j})).filter(s=>s.k.length);
  if(co){rows.sort((a,b)=>b.k.length-a.k.length||a.r-b.r);rows.forEach((s,i)=>{s.r=i+1})}
  rows=rows.filter(s=>(!cat||s.g===cat)&&(!q||s.n.toLowerCase().includes(q)));
  const trend=!co&&D.before;$('chh').hidden=!trend;
  const b=$('rows');b.textContent='';
  for(const s of rows){
    const tr=el('tr','s'),pct=Math.round(100*s.k.length/total),isOpen=open===s.n;
    tr.append(el('td','n g',s.r));
    const name=el('td'),bt=el('button',null,s.n);bt.setAttribute('aria-expanded',isOpen);name.append(bt);tr.append(name);
    tr.append(el('td','g hide',s.g));
    const m=el('td','m'),f=el('div');f.style.width=pct+'%';m.append(f);tr.append(m);
    tr.append(el('td','n',pct+'%'),el('td','n',s.k.length),el('td','n hide',uniq(s.k.map(i=>D.jobs[i].c)).length));
    if(trend){const d=s.o==null?null:s.o-s.r;
      tr.append(el('td','n g hide',d===null?'new':d>0?'\\u2191 '+d:d<0?'\\u2193 '+(-d):'same'))}
    tr.onclick=()=>{open=isOpen?null:s.n;draw();
      const again=[...document.querySelectorAll('.s button')].find(x=>x.textContent===s.n);if(again)again.focus({preventScroll:true})};
    b.append(tr);
    if(isOpen){const o=el('tr','open'),td=el('td');td.colSpan=8;const ul=el('ul');
      for(const i of s.k){const j=D.jobs[i],li=el('li'),a=el('a',null,j.t);
        if(/^https?:/i.test(j.u)){a.href=j.u;a.target='_blank';a.rel='noopener'}
        li.append(a,el('div','g',[j.c,j.l,'posted '+new Date(j.p*1000).toLocaleDateString(undefined,{day:'numeric',month:'short'})].filter(Boolean).join(' \\u00b7 ')));ul.append(li)}
      td.append(ul);o.append(td);b.append(o)}
  }
  $('none').hidden=rows.length>0;
  const by={};D.jobs.forEach(j=>by[j.c]=(by[j.c]||0)+1);const top=Object.entries(by).sort((a,b)=>b[1]-a[1])[0];
  $('note').textContent=co?'Ranked by the number of '+co+' jobs that mention each skill.':
    'Ranked by how many jobs and how many companies mention each skill, counted equally.'+
    (top[1]/D.jobs.length>.4?' '+top[0]+' posted '+top[1]+' of these '+D.jobs.length+' jobs, so it weighs heavily here.':'')+
    (trend?' Change is since '+D.before+'.':'');
}
for(const i of ['co','cat'])$(i).onchange=draw;$('q').oninput=draw;draw();
"""


def _skill_news_html(news):
    if not news:
        return ""
    e = html.escape
    items = []
    for day, skill, kind, rank, was, jobs in news:
        what = {"first": "is now number 1", "top": f"moved into the top {SKILL_TOP}, at number {rank}",
                "new": f"is new, at number {rank}"}[kind]
        items.append(f"<li><b>{e(skill)}</b> {what}" + (f" (was {was})" if was else "") +
                     f" <span class='g'>{jobs} job{'s' if jobs != 1 else ''} &middot; "
                     f"{datetime.strptime(day, '%Y-%m-%d'):%d %b}</span></li>")
    more = (f"<details><summary>{len(items) - 6} more</summary><ul>{''.join(items[6:])}</ul></details>"
            if len(items) > 6 else "")
    return f"<section class='news'><h2>New this week</h2><ul>{''.join(items[:6])}</ul>{more}</section>"


def write_skills_html(data, profile, news=()):
    e = html.escape
    level = LEVELS.get(profile.get("level") or "any", LEVELS["any"])["label"].lower()
    where = ", ".join(profile.get("locations") or []) or "anywhere"
    n, companies = len(data["jobs"]), len({j["c"] for j in data["jobs"]})
    sub = (f"{profile.get('role_label', 'Jobs').capitalize()} roles, {level}, in {where}. From {n} matching "
           f"job{'s' if n != 1 else ''} at {companies} compan{'y' if companies == 1 else 'ies'}, posted in the last "
           f"{SKILL_DAYS} days. Ranked {datetime.now():%d %b, %H:%M}; updates once a day.")
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")   # "</script>" in a title can't end the block
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Skills in demand</title>
<style>{CSS}{SKILLS_CSS}</style></head><body><main>
<h1>Skills in demand</h1><p class="sub">{e(sub)}</p>
{_skill_news_html(news)}
<div class="bar"><label class="grow">Find a skill<input id="q" type="search"></label>
<label class="grow">Type<select id="cat"><option value="">All types</option></select></label>
<label class="grow">Company<select id="co"><option value="">All companies</option></select></label></div>
<p class="note"><span id="note"></span> Click a skill to see the jobs that ask for it.</p>
<section><table><thead><tr><th class="n">#</th><th>Skill</th><th class="hide">Type</th><th colspan="2">Share of jobs</th>
<th class="n">Jobs</th><th class="n hide">Companies</th><th class="n hide" id="chh">Change</th></tr></thead>
<tbody id="rows"></tbody></table><p class="none" id="none" hidden>No skills match. Clear a filter to see more.</p></section>
</main><script type="application/json" id="data">{blob}</script><script>{SKILLS_JS}</script></body></html>"""
    with open(SKILLS_HTML, "w", encoding="utf-8") as f:
        f.write(page)


def print_block(b, show_empty):
    if not b["jobs"] and not show_empty:
        return
    print(f"\n== {b['name']} ==  " + (f"{len(b['jobs'])} job(s)" if b["jobs"] else
                                      ("could not check" if b.get("error") else
                                       "can't read this careers site" if b.get("unsupported") else
                                       "no matching jobs")))
    if b.get("error"):
        print(f"   {b['error']}")
    if (b.get("unsupported") or b.get("error")) and b.get("careers"):
        print(f"   Careers page: {b['careers']}")
    for j in b["jobs"]:
        extra = f"  |  asks for {j['min_years']}+ yrs" if j.get("min_years") is not None else ""
        print(f" * {j['title']}")
        print(f"   {j['location'] or 'Location not shown'}  |  {age_label(j)}{extra}")
        print(f"   Apply: {j['url']}")
    print("   Ask for a referral (LinkedIn):")
    for label, url in b["people"]:
        print(f"     {label}: {url}")


def open_file(path):
    try:
        webbrowser.open(path if path.startswith("http") else pathlib.Path(path).resolve().as_uri())
    except Exception:
        pass


def run_checks(companies, profile, days, state, progress=True, collect=None):
    blocks = []
    for c in check_order(companies, state):
        b = {"name": c["name"], "jobs": [], "people": people_links(c["name"], profile)}
        urls = company_urls(c)
        if not urls:
            b.update(unsupported=True, careers=c.get("careers", ""))
            blocks.append(b)
            continue
        if progress:
            print(f"Checking {c['name']}...", end="", flush=True)
        try:
            label, jobs, _ = check_company(c, profile, days, state, collect=collect)
            save_skill_jobs(c["name"], collect, profile)
            b.update(jobs=jobs, label=label,
                     people=people_links(c["name"], profile, *[j["location"] for j in jobs]))
            if progress:
                print(f" {len(jobs)} matching job(s)")
        except (FetchError, ValueError) as e:
            b.update(error=str(e), careers=c.get("careers") or urls[0])
            if progress:
                print(" couldn't check")
        blocks.append(b)
    position = {c["name"]: i for i, c in enumerate(companies)}
    return sorted(blocks, key=lambda b: position[b["name"]])


def describe_profile(profile, days):
    level = LEVELS.get(profile.get("level") or "any", LEVELS["any"])["label"]
    where = ", ".join(profile.get("locations") or []) or "anywhere"
    period = "the last 24 hours" if days == 1 else f"the last {days} days"
    return f"{profile.get('role_label', 'Jobs').title()} roles, {level.lower()}, in {where}, posted in {period}."


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_today(args, cfg):
    if not cfg["companies"]:
        print("You're not watching any companies yet. Add some with:  add Google, Amazon, Stripe")
        return
    state = load_state()
    days = max(1, args.days)
    blocks = run_checks(cfg["companies"], cfg["profile"], days, state, collect=skill_collector(cfg["profile"]))
    save_state(state)
    rank_skills_daily(cfg)
    total = sum(len(b["jobs"]) for b in blocks)
    for b in blocks:
        print_block(b, show_empty=False)
    print(f"\n{total} matching job(s). {describe_profile(cfg['profile'], days)}")
    if total == 0:
        print("Nothing new yet. Try  today --days 7  to see the past week.")
    write_results_html(RESULTS_HTML, "Jobs for you", describe_profile(cfg["profile"], days), blocks, cfg["profile"])
    print(f"Clickable version: {RESULTS_HTML}")
    if not args.no_open:
        open_file(RESULTS_HTML)


def cmd_search(args, cfg):
    profile = dict(cfg.get("profile") or {})
    if args.role:
        profile["roles"] = [r.strip() for r in args.role.split(",") if r.strip()]
        profile["role_label"] = profile["roles"][0]
    if args.exp:
        profile["level"] = parse_level(args.exp) or profile.get("level", "any")
    if args.loc:
        profile["locations"] = parse_locations(args.loc)
    profile.setdefault("locations", ["india"])
    profile.setdefault("roles", ROLE_PRESETS[0][1])
    profile.setdefault("role_label", ROLE_PRESETS[0][2])
    profile.setdefault("level", "any")
    directory = load_directory()
    companies = []
    for name in split_names(args.company):
        known = next((c for c in cfg["companies"] if norm_name(c["name"]) == norm_name(name)), None)
        c = known or resolve_company(name, directory, ask_user=interactive())
        if c is None:
            print(f"{name}: not in the built-in list. Run this in a terminal to set it up.")
            continue
        companies.append(c)
    if not companies:
        return
    state = load_state()
    days = max(1, args.days)
    blocks = run_checks(companies, profile, days, state)
    save_state(state)
    for b in blocks:
        print_block(b, show_empty=True)
    print(f"\n{describe_profile(profile, days)}")
    if not any(b["jobs"] for b in blocks):
        print("Nothing in that period. Try  --days 7  to see the past week.")
    write_results_html(RESULTS_HTML, "Search results", describe_profile(profile, days), blocks, profile)
    print(f"Clickable version: {RESULTS_HTML}")
    if not args.no_open:
        open_file(RESULTS_HTML)
    new = [c for c in companies if norm_name(c["name"]) not in {norm_name(x["name"]) for x in cfg["companies"]}]
    if new and cfg.get("profile") and interactive():
        names = ", ".join(c["name"] for c in new)
        if ask_yes(f"\nWatch {names} for new jobs from now on?", True):
            cfg["companies"] += new
            save_json(CONFIG_PATH, cfg)
            print("Added.")


def cmd_run(args, cfg):
    start_helper()
    if not cfg["companies"]:
        log("No companies to check. Run setup first.")
        return
    state = load_state()
    profile = cfg["profile"]
    found, skipped, fetched = 0, {}, False
    # Set on every check, not just at start: "watch" keeps running in the same process.
    _state["workday_blocked"] = {g: p.get("why") or WORKDAY_BUSY for g, p in state["workday"]["pauses"].items()
                                 if time.time() < p.get("paused_until", 0)}
    collect = skill_collector(profile)
    for c in check_order(cfg["companies"], state):
        if not company_urls(c):
            continue
        if is_paused(c):
            group = detect_source(company_urls(c)[0])["group"]
            skipped[group] = skipped.get(group, 0) + 1
            continue
        try:
            label, new, first = check_company(c, profile, ALERT_MAX_AGE_DAYS, state, True, collect)
            fetched = True
            save_skill_jobs(c["name"], collect, profile)
        except (FetchError, ValueError) as e:
            log(f"{c['name']}: couldn't check ({e})")
            continue
        if first:
            log(f"{c['name']}: started watching. You'll be alerted about jobs posted from now on.")
            continue
        log(f"{c['name']}: {len(new)} new matching job(s)")
        if new:
            people = people_links(c["name"], profile, *[j["location"] for j in new])
            when = datetime.now().strftime("%d %b, %I:%M %p")
            for j in new:
                log(f"  NEW {j['title']} | {j['location']} | {j['url']}")
                state["alerts"].append({"company": c["name"], "when": when, "at": int(time.time()),
                                        "source": label, "job": j, "people": people})
            write_alerts_html(state, profile, stale_companies(cfg["companies"], state))
            sync_tracker(cfg, state)
            send_alerts(cfg, c["name"], new, people)
            queue_resumes(cfg, c["name"], new)
            found += len(new)
            save_state(state)   # so a check that gets cut off doesn't alert twice
    for group, count in skipped.items():
        until = datetime.fromtimestamp(state["workday"]["pauses"][group]["paused_until"])
        log(f"Workday {group}: skipped {count} more companies until {until:%d %b, %H:%M} "
            f"({_state['workday_blocked'][group]})")
    stale = stale_companies(cfg["companies"], state)
    warn_stale(cfg, stale, state)
    rank_skills_daily(cfg)
    if fetched:
        state["last_fetch"] = int(time.time())
    write_alerts_html(state, profile, stale)
    save_state(state)
    if make_resumes(cfg, state):   # last: writing takes a while, and the job alerts shouldn't wait for it
        write_alerts_html(state, profile, stale)
        save_state(state)
    return found


# Too general to be worth listing as missing from a resume.
SOFT_SKILLS = {name for name, category, _ in SKILL_RES if category in ("Engineering", "Testing", "Ways of working")}


def resume_settings(cfg):
    # auto: write one for every new job. Off, so nothing is spent until the student clicks "Generate resume".
    return dict({"enabled": True, "auto": False, "model": resume.DEFAULT_MODEL, "max_per_day": resume.MAX_PER_DAY},
                **(cfg.get("resume") or {}))


def top_skills(cfg, limit=30):
    """The latest daily ranking of skills the matching jobs ask for, most wanted first."""
    con = skills_db()
    key = profile_key(cfg["profile"])
    rows = con.execute("SELECT skill FROM rankings WHERE profile=? AND day=(SELECT MAX(day) FROM rankings WHERE profile=?) "
                       "ORDER BY rank LIMIT ?", (key, key, limit)).fetchall()
    con.close()
    return [skill for (skill,) in rows]


def _alert_time(alert):
    """When an alert was sent. Older ones only say "12 Dec, 02:56 PM"."""
    if alert.get("at"):
        return alert["at"]
    now = datetime.now()
    for year in (now.year, now.year - 1):
        try:
            t = datetime.strptime(f"{alert['when']} {year}", "%d %b, %I:%M %p %Y")
        except (KeyError, ValueError):
            continue
        if t <= now + timedelta(days=1):
            return int(t.timestamp())
    return int(time.time())


def sync_tracker(cfg, state):
    """Copies alerts the dashboard doesn't have yet into tracker.db. Like resumes, a problem
    here is logged and never stops the job alerts."""
    try:
        known, jobs, source = tracker.known_jobs(), [], {}
        for c in cfg["companies"]:
            for url in company_urls(c)[:1]:
                source[c["name"]] = url
        for a in state["alerts"]:
            j = a.get("job") or {}
            if not j.get("url") or known.get(job_key(j["url"])):
                continue
            label = a.get("source")
            for url in (j["url"], source.get(a["company"])):
                if not label and url:
                    try:
                        label = detect_source(url)["label"]
                    except ValueError:
                        pass
            at = _alert_time(a)
            jobs.append({"company": a["company"], "title": j.get("title"), "location": j.get("location"), "url": j["url"],
                         "source": label, "min_years": j.get("min_years"), "found": at, "people": a.get("people"),
                         "posted": int(at - j["age_h"] * 3600) if j.get("age_h") is not None else None,
                         "description": j.get("desc") or _saved_description(j["url"])})
        if jobs:
            tracker.record_jobs(jobs)
        tracker.backup()
    except Exception as e:
        log(f"(tracker: {type(e).__name__}: {e})")


def _saved_description(url):
    con = skills_db()
    row = con.execute("SELECT description FROM jobs WHERE url=? AND description<>''", (url,)).fetchone()
    con.close()
    return row[0] if row else ""


def queue_resumes(cfg, company, jobs):
    """Resumes are an extra: a problem with them is logged and never stops the job alerts."""
    try:
        # Off until the student has given their background.
        settings = resume_settings(cfg)
        if settings["enabled"] and settings["auto"] and os.path.exists(resume.DB_PATH) and resume.load_answers():
            resume.queue(company, jobs)
    except (sqlite3.Error, OSError, ValueError) as e:
        log(f"(resumes: {e})")


def make_resumes(cfg, state):
    """Writes the waiting resumes and tells the student. True if something changed."""
    settings = resume_settings(cfg)
    try:
        if not settings["enabled"] or not settings["auto"] or not any(r["status"] == "waiting" for r in resume.by_url().values()):
            return False
        done, failed, problem = resume.work(find_skills, settings["model"], max_per_day=settings["max_per_day"],
                                            soft=SOFT_SKILLS, top=top_skills(cfg))
    except Exception as e:
        log(f"(resumes: {type(e).__name__}: {e})")
        return False
    for r in done:
        log(f"Resume ready: {r['title']} at {r['company']} (${r['cost']:.3f}) {r['pdf']}")
        send_notice(cfg, f"Resume ready: {r['company']}", f"{r['title']}. Check it, then apply.",
                    "Open alerts.html for the resume and apply link.", r["url"])
    for r in failed:
        log(f"No resume for {r['title']} at {r['company']}: {r['error']}")
        send_notice(cfg, f"No resume for {r['company']}", f"{r['title']}: it couldn't be written. You can still apply.",
                    "Open alerts.html for the link.", r["url"])
    if problem:
        log(f"Resumes are waiting: {problem}")
        if state.get("resume_warned") != _today():
            state["resume_warned"] = _today()
            send_notice(cfg, "Resumes are on hold", f"{problem[:1].upper()}{problem[1:]}.", "")
    return bool(done or failed or problem)


# --------------------------------------------------------------------------- #
# "Generate resume" on the alerts page. A page opened from a file can't run
# anything, so the button sends the click to a small helper on this computer.
# It listens on 127.0.0.1 only (nothing else on the network can reach it), and
# every address holds a random key, so other websites can't use it.
# --------------------------------------------------------------------------- #
HELPER_PATH = os.path.join(DATA_DIR, "helper.json")
WORKING, WORK_LOCK, PAGE_LOCK, CHANGE_LOCK = set(), threading.Lock(), threading.Lock(), threading.Lock()


def helper_info():
    info = load_json(HELPER_PATH, {})
    if not (info.get("port") and info.get("key")):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))   # any free port; kept from then on
            info = {"port": s.getsockname()[1], "key": secrets.token_urlsafe(24)}
        os.makedirs(DATA_DIR, exist_ok=True)
        with os.fdopen(os.open(HELPER_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(info, f)
    return info


def helper_url(*parts):
    info = helper_info()
    return f"http://127.0.0.1:{info['port']}/{info['key']}/" + "/".join(parts)


def helper_running():
    try:
        socket.create_connection(("127.0.0.1", helper_info()["port"]), timeout=1).close()
        return True
    except OSError:
        return False


def start_helper():
    """Windows and Linux. On a Mac, launchd keeps it running (see cmd_install)."""
    if platform.system() == "Darwin" or helper_running():
        return
    script = os.path.join(DATA_DIR, "app", "job_alert.py")
    if os.path.exists(script):
        how = ({"creationflags": 0x00000008 | 0x00000200} if platform.system() == "Windows"   # detached, own group
               else {"start_new_session": True})
        subprocess.Popen([sys.executable, script, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, cwd=os.path.dirname(script), **how)


def find_alert(key):
    """(company, job) for a button on the alerts page."""
    for a in reversed(load_state()["alerts"]):
        if job_key(a["job"]["url"]) == key:
            job = dict(a["job"])
            if not job.get("desc"):   # alerts from before descriptions were saved
                job["desc"] = _saved_description(job["url"])
            return a["company"], job
    try:   # state.json only keeps the newest alerts; the tracker keeps them all
        j = tracker.get_job(key)
        return j["company"], {"id": j["id"], "title": j["title"], "location": j["location"], "url": j["url"], "desc": j["description"]}
    except (tracker.Problem, sqlite3.Error):
        return None, None


def start_resume(company, job, replace=None):
    """Starts writing, unless it's already done or under way: clicking twice must not pay twice.
    replace: when the resume to write again was made, so an old page can't replace a newer one."""
    url = job["url"]
    with WORK_LOCK:
        r = resume.by_url().get(url)
        ready = r and r["status"] == "ready" and r["pdf"] and os.path.exists(r["pdf"])
        if url in WORKING or (ready and str(r["made"]) != str(replace)) or not job.get("desc"):
            return
        if ready:
            resume.rewrite(url)
        else:
            resume.queue(company, [job], again=True)
        settings = resume_settings(load_config())
        if resume.made_today() + len(WORKING) >= settings["max_per_day"]:
            resume.give_up(f"you've reached today's limit of {settings['max_per_day']} resumes", url)
            return
        WORKING.add(url)
    threading.Thread(target=_write_resume, args=(company, job), daemon=True).start()


def _write_resume(company, job):
    url, done = job["url"], []
    try:
        cfg = load_config()
        done, _, problem = resume.work(find_skills, resume_settings(cfg)["model"], urls=[url],
                                       soft=SOFT_SKILLS, top=top_skills(cfg))
        if not done:
            resume.give_up(problem or resume.by_url()[url]["error"] or "it could not be written", url)
    except Exception as e:
        log(f"(resumes: {type(e).__name__}: {e})")
        resume.give_up("something went wrong; see log.txt", url)
    finally:
        WORKING.discard(url)
    try:
        for r in done:
            log(f"Resume ready: {r['title']} at {r['company']} (${r['cost']:.3f}) {r['pdf']}")
            send_notice(cfg, f"Resume ready: {r['company']}", f"{r['title']}. Check it, then apply.",
                        "Open alerts.html for the resume and apply link.", url)
        _redraw_alerts()
    except Exception as e:
        log(f"(resumes: {type(e).__name__}: {e})")


def delete_resume(url):
    with WORK_LOCK:
        if url in WORKING:
            raise resume.ResumeError("this resume is being written. Wait until it's done")
        resume.delete(url)
    _redraw_alerts()


def _redraw_alerts():
    with PAGE_LOCK:
        cfg, state = load_config(), load_state()
        write_alerts_html(state, cfg["profile"], stale_companies(cfg["companies"], state))


def _progress_page(key, company, job):
    """What a click on the button shows: progress, then the files."""
    global RESUME_BUTTONS
    e, url = html.escape, job["url"]
    working = url in WORKING
    with PAGE_LOCK:
        RESUMES.clear()
        RESUMES.update(resume.by_url())
        if working:
            body = "<p>Writing your resume. This usually takes one to two minutes, and this page updates by itself.</p>"
        elif not job.get("desc"):
            body = "<div class='err'>This job's description wasn't saved, so a resume can't be matched to it.</div>"
        else:
            RESUME_BUTTONS = True
            body = _resume_html(url, lambda p: helper_url("file", key + os.path.splitext(p)[1])).replace(
                ' target="_blank" action', " action")
            RESUME_BUTTONS = False
            if RESUMES.get(url, {}).get("status") == "ready":
                body = "<p>Your resume is ready. Read it before you send it.</p>" + body
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            + ("<meta http-equiv='refresh' content='3'>" if working else "")
            + f"<title>{'Writing...' if working else 'Resume'} - {e(company)}</title><style>{CSS}</style></head><body><main>"
            f"<h1>{e(job['title'])}</h1><p class='sub'>{e(company)}</p><section><div class='job'>{body}"
            f"<a class='b apply' href='{e(url)}' target='_blank' rel='noopener noreferrer'>Apply</a></div></section>"
            f"</main></body></html>")


# --------------------------------------------------------------------------- #
# The dashboard: pages in dashboard/, data from tracker.py, served by the helper.
# --------------------------------------------------------------------------- #
MATCHES = {"stamp": None, "mine": None, "jobs": {}}   # job id -> [skills the student has, skills they don't]


def _resumes_on(cfg):
    return bool(resume_settings(cfg)["enabled"] and os.path.exists(resume.DB_PATH)
                and not resume.missing_sections(resume.load_answers()))


def _my_skills():
    """Skills in the student's saved background, or None if there isn't one. Forgets old matches when it changes."""
    stamp = os.path.getmtime(resume.DB_PATH) if os.path.exists(resume.DB_PATH) else None
    if stamp != MATCHES["stamp"]:
        answers = {k: v for k, v in resume.load_answers().items() if k not in ("contact", "preferences")} if stamp else {}
        MATCHES.update(stamp=stamp, jobs={}, mine=set(find_skills(json.dumps(answers, ensure_ascii=False))) if answers else None)
    return MATCHES["mine"]


def skills_data():
    """The dashboard's Skills page. Each skill says if the student has it: True, False, or None when that isn't compared."""
    con = skills_db()
    try:
        key = profile_key(load_config().get("profile") or {})
        data, news = _skills_report(con, key, *_count_skills(con, key))
    finally:
        con.close()
    mine, ids = _my_skills(), {j["url"]: j["id"] for j in tracker.snapshot()["jobs"]}
    for j in data["jobs"]:
        j["id"] = ids.get(j["u"])
    for x in data["skills"]:
        x["have"] = None if mine is None or x["n"] in SOFT_SKILLS else x["n"] in mine
    data.update(days=SKILL_DAYS, top=SKILL_TOP, background=mine is not None,
                news=[dict(zip(("day", "skill", "kind", "rank", "was", "jobs"), n)) for n in news])
    return data


def _skill_matches(ids):
    """Which of the skills each job names are in the student's saved background. {} if there isn't one."""
    if not _my_skills():
        return {}
    for i in ids:
        if i not in MATCHES["jobs"]:
            names = [n for n in find_skills(tracker.get_job(i)["description"]) if n not in SOFT_SKILLS]
            MATCHES["jobs"][i] = [[n for n in names if n in MATCHES["mine"]], [n for n in names if n not in MATCHES["mine"]]]
    return MATCHES["jobs"]


def dashboard_data():
    cfg, state = load_config(), load_state()
    data, made = tracker.snapshot(), resume.by_url()
    matches = _skill_matches([j["id"] for j in data["jobs"] if j["has_description"]])
    for j in data["jobs"]:
        j["match"] = matches.get(j["id"])
        r = made.get(j["url"])
        if j["url"] in WORKING:
            j["resume"] = {"status": "working"}
        elif r and r["status"] == "ready" and r["pdf"] and os.path.exists(r["pdf"]):
            j["resume"] = {"status": "ready", "name": os.path.basename(r["pdf"]), "docx": bool(r["docx"] and os.path.exists(r["docx"])),
                           "made": r["made"], "error": r["error"] or "", "notes": r["notes"]}
        elif r and r["status"] == "failed":
            j["resume"] = {"status": "failed", "error": r["error"] or "It could not be written"}
    stale = {c["name"] for c in stale_companies(cfg["companies"], state)}
    companies = []
    for c in cfg["companies"]:
        urls = company_urls(c)
        try:
            label = detect_source(urls[0])["label"] if urls else ""
        except ValueError:
            label = ""
        companies.append({"name": c["name"], "source": label, "url": c.get("careers") or (urls[0] if urls else ""),
                          "state": "stale" if c["name"] in stale else "ok" if label else "links"})
    p = cfg.get("profile") or {}
    names = {c["name"] for c in companies} | {x["company"] for x in data["jobs"] + data["apps"] + data["contacts"]}
    data.update(company_types=company_types(cfg, names), all_types=COMPANY_TYPES)
    data.update(companies=companies, resumes_on=_resumes_on(cfg), last_check=state.get("last_fetch"),
                check_minutes=cfg.get("check_every_minutes", 30), folder=DATA_DIR,
                profile={"roles": ", ".join(p.get("roles") or []), "level": p.get("level") or "any",
                         "locations": ", ".join(p.get("locations") or []) or "anywhere", "college": p.get("college") or "",
                         "desktop": bool((cfg.get("notify") or {}).get("desktop", True))},
                levels=[[k, LEVELS[k]["label"]] for k in LEVEL_ORDER])
    return data


def set_profile(p):
    cfg = load_config()
    old = cfg.get("profile") or {}
    roles, level = tracker._text(p.get("roles"), 2000), parse_level(tracker._text(p.get("level")))
    if not roles.strip(" ,"):
        raise tracker.Problem("Add at least one role or keyword.")
    if not level:
        raise tracker.Problem("Choose your experience.")
    new = dict(old, level=level, locations=parse_locations(tracker._text(p.get("locations"), 1000)),
               college=tracker._text(p.get("college")))
    if roles != ", ".join(old.get("roles") or []):
        new["roles"], new["role_label"] = parse_roles(roles)
    cfg["profile"] = new
    cfg.setdefault("notify", {})["desktop"] = bool(p.get("desktop"))
    save_json(CONFIG_PATH, cfg)


def add_company(p):
    name, link = tracker._required("company")(p.get("name")), tracker._link(p.get("url"))
    kind = tracker._pick(["", *COMPANY_TYPES])(p.get("type") or "")
    cfg = load_config()
    if any(norm_name(c["name"]) == norm_name(name) for c in cfg["companies"]):
        raise tracker.Problem(f"You're already watching {name}.", 409)
    if link:
        try:
            detect_source(link)
        except ValueError as e:
            raise tracker.Problem(str(e)) from None
        company = {"name": name, "url": link}
    else:
        company = resolve_company(name, load_directory(), ask_user=False)
        if not company:
            raise tracker.Problem(f"{name} isn't built in. Paste a link to any job on its careers site.", needs_link=True)
        if any(norm_name(c["name"]) == norm_name(company["name"]) for c in cfg["companies"]):
            raise tracker.Problem(f"You're already watching {company['name']}.", 409)
    if kind:
        company["types"] = [kind]
    cfg["companies"].append(company)
    save_json(CONFIG_PATH, cfg)
    return {"name": company["name"], "readable": bool(company_urls(company))}


def remove_company(p):
    cfg = load_config()
    keep = [c for c in cfg["companies"] if c["name"] != p.get("name")]
    if len(keep) == len(cfg["companies"]):
        raise tracker.Problem("You're not watching that company.", 404)
    cfg["companies"] = keep
    save_json(CONFIG_PATH, cfg)


def make_resume(p):
    company, job = find_alert(tracker._text(p.get("job")))
    if not job:
        raise tracker.Problem("This job isn't here any more. Refresh the page.", 404)
    if not _resumes_on(load_config()):
        raise tracker.Problem("Add your background first: python3 job_alert.py resume setup")
    if not job.get("desc"):
        raise tracker.Problem("This job's description wasn't saved, so a resume can't be matched to it.")
    start_resume(company, job, p.get("replace"))


def change_resume(change):
    def run(p):
        _, job = find_alert(tracker._text(p.get("job")))
        if not job:
            raise tracker.Problem("This job isn't here any more. Refresh the page.", 404)
        try:
            change(job["url"])
        except resume.ResumeError as e:
            raise tracker.Problem(f"{str(e)[:1].upper()}{str(e)[1:]}.")
    return run


def restore_resume(url):
    resume.restore(url)
    _redraw_alerts()


DASHBOARD_ACTIONS = dict(tracker.ACTIONS, set_profile=set_profile, add_company=add_company,
                         remove_company=remove_company, make_resume=make_resume,
                         delete_resume=change_resume(delete_resume), restore_resume=change_resume(restore_resume))
DASHBOARD_FILES = {"": ("index.html", "text/html; charset=utf-8"), "app.css": ("app.css", "text/css; charset=utf-8"),
                   **{js: (js, "text/javascript; charset=utf-8") for js in ("app.js", "pages.js", "ui.js")}}
DASHBOARD_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data:; "
                 "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def _helper_handler(info):
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args):
            pass

        def reply(self, code, body=b"", kind="text/html; charset=utf-8", **headers):
            self.send_response(code)
            for k, v in dict({"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                              "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
                              "X-Content-Type-Options": "nosniff"},
                             **{k.replace("_", "-"): v for k, v in headers.items()}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, code, data):
            self.reply(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def target(self):
            """The address after the key, in parts, if the request is one of ours. Else replies 404."""
            parts = self.path.split("?")[0].split("/")[1:]
            own = f"127.0.0.1:{info['port']}"
            # The Host check stops a website that points its own name at this computer.
            if (self.headers.get("Host") == own and self.headers.get("Origin", "null") in ("null", f"http://{own}")
                    and 2 <= len(parts) <= 4 and secrets.compare_digest(parts[0].encode(), info["key"].encode())):
                return parts[1:]
            self.reply(404, b"Not found")
            return None

        def do_POST(self):
            parts = self.target()
            if parts is None:
                return
            what, name, extra = (parts + ["", ""])[:3]
            if len(parts) < 2 or (extra and (what != "job" or not re.fullmatch(r"delete|again-\d+", extra))):
                return self.reply(404, b"Not found")
            if what == "api":
                return self.act(name)
            company, job = find_alert(name) if what == "job" else (None, None)
            if not job:
                return self.reply(404, b"This job is no longer in your alerts.")
            if extra == "delete":
                try:
                    delete_resume(job["url"])
                except (resume.ResumeError, OSError) as e:
                    log(f"(resumes: {e})")
            else:
                start_resume(company, job, extra[6:] or None)
            self.reply(303, Location=f"/{info['key']}/job/{name}")

        def act(self, name):
            """A change from the dashboard. Replies with the result and the fresh data."""
            # Another website can't send JSON here without asking first, and we never say yes.
            if self.headers.get("Origin") != f"http://127.0.0.1:{info['port']}" or \
                    not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return self.send_json(403, {"error": "Not allowed."})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not 0 < size <= 200000:
                    raise tracker.Problem("That's too much text to save.", 413)
                payload = json.loads(self.rfile.read(size))
                if name not in DASHBOARD_ACTIONS or not isinstance(payload, dict):
                    raise tracker.Problem("Not found.", 404)
                with CHANGE_LOCK:
                    result = DASHBOARD_ACTIONS[name](payload)
                self.send_json(200, {"result": result or {}, "data": dashboard_data()})
            except tracker.Problem as e:
                self.send_json(e.code, dict(e.extra, error=str(e)))
            except (ValueError, UnicodeDecodeError):
                self.send_json(400, {"error": "That couldn't be read."})
            except Exception as e:
                log(f"(dashboard: {name}: {type(e).__name__}: {e})")
                self.send_json(500, {"error": "That couldn't be saved. Details are in log.txt."})

        def read_api(self, parts):
            try:
                if parts == ["skills"]:
                    self.send_json(200, skills_data())
                elif parts == ["data"]:
                    self.send_json(200, dashboard_data())
                elif parts == ["applications.csv"]:
                    self.reply(200, tracker.export_csv().encode(), "text/csv; charset=utf-8",
                               Content_Disposition=f'attachment; filename="applications-{_today()}.csv"')
                elif len(parts) == 2 and parts[0] in ("job", "app"):
                    x = (tracker.get_job if parts[0] == "job" else tracker.get_app)(parts[1])
                    x["people"] = people_links(x["company"], load_config().get("profile") or {}, x["location"])
                    self.send_json(200, x)
                else:
                    self.send_json(404, {"error": "Not found."})
            except tracker.Problem as e:
                self.send_json(e.code, {"error": str(e)})
            except Exception as e:
                log(f"(dashboard: {type(e).__name__}: {e})")
                self.send_json(500, {"error": "Your data couldn't be read. Details are in log.txt."})

        def do_GET(self):
            parts = self.target()
            if parts is None:
                return
            if parts[0] == "api":
                return self.read_api(parts[1:])
            if len(parts) == 1 and parts[0] in DASHBOARD_FILES:
                name, kind = DASHBOARD_FILES[parts[0]]
                try:
                    with open(os.path.join(DASHBOARD_DIR, name), "rb") as f:
                        return self.reply(200, f.read(), kind, Content_Security_Policy=DASHBOARD_CSP)
                except OSError:
                    return self.reply(404, b"The dashboard's files are missing. Run install again.")
            if len(parts) != 2:
                return self.reply(404, b"Not found")
            what, name = parts
            key, ext = os.path.splitext(name)
            company, job = find_alert(key)
            if not job:
                return self.reply(404, b"This job is no longer in your alerts.")
            if what == "job" and not ext:
                return self.reply(200, _progress_page(key, company, job).encode(),
                                  Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            path = (resume.by_url().get(job["url"]) or {}).get(ext[1:]) if what == "file" and ext in (".pdf", ".docx") else None
            if not path or not os.path.exists(path):
                return self.reply(404, b"Not found")
            with open(path, "rb") as f:
                data = f.read()
            how = "inline" if ext == ".pdf" else "attachment"
            self.reply(200, data, "application/pdf" if ext == ".pdf" else "application/octet-stream",
                       Content_Disposition=f'{how}; filename="{os.path.basename(path)}"')

    return Handler


def cmd_serve(args, cfg):
    """The helper. Started by the background setup, not by hand."""
    from http.server import ThreadingHTTPServer
    info = helper_info()
    files = [os.path.abspath(__file__), os.path.abspath(resume.__file__), os.path.abspath(tracker.__file__)]
    version = lambda: [os.path.getmtime(f) for f in files]
    started = version()
    resume.recover()

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def service_actions(self):
            # Stop after an update (the new version gets started) or an uninstall.
            if not WORKING and (not os.path.exists(HELPER_PATH) or version() != started):
                threading.Thread(target=self.shutdown, daemon=True).start()

    try:
        server = Server(("127.0.0.1", info["port"]), _helper_handler(info))
    except OSError as e:
        log(f"(dashboard: {e})")
        return
    if not resume_settings(cfg)["auto"] and os.path.exists(resume.DB_PATH):
        # Left over from a restart. The student can click again; don't spend money unasked.
        resume.give_up("it was interrupted")
    sync_tracker(cfg, load_state())
    server.serve_forever(poll_interval=5)


def cmd_dashboard(args, cfg):
    url = helper_url("")
    if helper_running():
        open_file(url)
        print(f"Your dashboard: {url}\nIt only works on this computer. Don't share this link.")
        return
    print(f"Your dashboard: {url}\nKeep this window open while you use it. To have it always ready, run install.\nPress Ctrl+C to stop.")
    threading.Timer(1, open_file, [url]).start()
    cmd_serve(args, cfg)


def _ask_list(prompt):
    print(f"   {prompt} One per line; press Enter on an empty line when done.")
    out = []
    while True:
        line = ask("   -")
        if not line:
            return out
        out.append(line)


def _ask_work(what):
    return {"name": ask(f"   {what} name"), "about": ask("   What is it, in one sentence"),
            "tech": [t.strip() for t in ask("   Technologies you used, comma separated").split(",") if t.strip()],
            "facts": _ask_list("What did you do yourself, how, and what was the result? Use real numbers."),
            "metrics": _ask_list("Numbers about the whole product, not your own work, e.g. 5,000 users (optional).")}


def resume_questions(only=None):
    """Asks about the parts that aren't saved yet (or the one named), and saves each as it's answered."""
    have = resume.load_answers()
    for section in ([only] if only else [s for s in resume.SECTIONS if s not in have]):
        print(f"\n{section.upper()}")
        if section == "contact":
            a = {"name": ask("   Full name"), "location": ask("   City, country"), "phone": ask("   Phone"),
                 "email": ask("   Email"), "links": _ask_list("Links: LinkedIn, GitHub, portfolio.")}
            a = a if a["name"] else None
        elif section == "experience":
            a = []
            while ask_yes("   Add a job or internship, newest first?", not a):
                role = {"title": ask("   Job title"), "company": ask("   Company"), "location": ask("   Location"),
                        "start": ask("   Start, e.g. January 2023"), "end": ask("   End", "Present"), "projects": []}
                while ask_yes("   Add a project you worked on there?", not role["projects"]):
                    role["projects"].append(_ask_work("Project"))
                a.append(role)
        elif section == "projects":
            a = []
            while ask_yes("   Add a personal project?", not a):
                a.append(_ask_work("Project"))
        elif section == "skills":
            print("   List only skills you can discuss in an interview. Example: Languages: Java, Python")
            a = []
            for line in _ask_list("Write them as  Group: skill, skill."):
                group, _, items = line.partition(":")
                items = [i.strip() for i in (items or group).split(",") if i.strip()]
                a.append({"group": group.strip() if ":" in line else "Skills", "items": items})
        elif section == "education":
            a = []
            while ask_yes("   Add a degree?", not a):
                a.append({"degree": ask("   Degree, e.g. B.Tech in Computer Science"), "college": ask("   College"),
                          "dates": ask("   Years, e.g. 2019 - 2023"), "score": ask("   CGPA or percentage (optional)")})
        elif section == "extras":
            a = _ask_list("Certifications, awards, coding profiles (optional).")
        else:
            a = _ask_list("Anything resumes must always or never say (optional).")
        if a or section not in resume.REQUIRED:
            resume.save_answers({section: a})


def cmd_resume(args, cfg):
    what, rest = args.what, " ".join(args.rest)
    resume.sync_env()
    if what == "setup":
        if rest and rest not in resume.SECTIONS:
            print(f"Parts you can answer again: {', '.join(resume.SECTIONS)}")
            return
        resume_questions(rest or None)
        what = "status"
    elif what == "import":
        with open(rest, encoding="utf-8") as f:
            resume.save_answers(json.load(f))
        what = "status"
    elif what == "export":
        print(json.dumps(resume.load_answers(), indent=2, ensure_ascii=False))
        return
    elif what == "list":
        for url, r in resume.by_url().items():
            print(f"{r['status']:8} {r['pdf'] or r['error'] or ''}\n         {url}")
        return
    elif what == "make":
        con = skills_db()
        rows = con.execute("SELECT url, company, title, location, description FROM jobs WHERE profile=? "
                           "ORDER BY posted DESC", (profile_key(cfg["profile"]),)).fetchall()
        con.close()
        find = rest.lower()
        hits = [r for r in rows if find and (find == r[0].lower() or find in f"{r[1]} {r[2]}".lower())]
        if len(hits) != 1:
            print(f"{len(hits)} saved jobs match. Use more of the title, or the link, of one of these:")
            for r in (hits or rows)[:20]:
                print(f"  {r[1]}: {r[2]}\n     {r[0]}")
            return
        url, company, title, location, description = hits[0]
        resume.queue(company, [{"url": url, "title": title, "location": location, "desc": description}], again=True)
        print(f"Writing a resume for {title} at {company}. This takes about a minute...")
        done, failed, problem = resume.work(find_skills, args.model or resume_settings(cfg)["model"], urls=[url],
                                            soft=SOFT_SKILLS, top=top_skills(cfg))
        for r in done:
            print(f"  {r['pdf']}\n  {r['docx']}\n  Cost: ${r['cost']:.3f}")
            print(f"  Skills match: {len(r['matched'])} of {len(r['matched']) + len(r['missing'])} the job names")
            if r["missing"]:
                print(f"  Not on it: {', '.join(r['missing'])}")
            if not args.no_open:
                open_file(r["pdf"])
        if not done:
            print(f"  Not written: {problem or resume.by_url()[url]['error']}")
        return
    answers = resume.load_answers()
    for s in resume.SECTIONS:
        print(f"  {s:12} {'saved' if answers.get(s) else 'MISSING' if s in resume.REQUIRED else 'none (optional)'}")
    for gap in [m for m in resume.missing_sections(answers) if m not in resume.REQUIRED]:
        print(f"  {'':12} MISSING: {gap}")
    weak = resume.unproven_skills(answers, find_skills) if not resume.missing_sections(answers) else []
    if weak:
        print(f"  {'':12} Left off resumes, as no job or project mentions them: {', '.join(weak)}")
    print(f"  {'API key':12} {'found' if resume.api_key() else 'MISSING: put OPENROUTER_API_KEY=... in the .env file'}")
    print(f"  {'model':12} {resume_settings(cfg)['model']}\n  {'saved in':12} {resume.OUT_DIR}")


def cmd_skills(args, cfg):
    """Rank again now, and open the page."""
    if not rank_skills(cfg["profile"]):
        print("No matching jobs saved yet. Run  today  first; it saves the jobs it finds.")
        return
    with skills_db() as con:
        top = con.execute("SELECT rank, skill, jobs, companies FROM rankings WHERE profile=? AND day=? "
                          "ORDER BY rank LIMIT 15", (profile_key(cfg["profile"]), _today())).fetchall()
    con.close()
    for rank, skill, jobs, companies in top:
        print(f"{rank:3}. {skill:32} {jobs} job(s), {companies} compan{'y' if companies == 1 else 'ies'}")
    print(f"\nAll skills, and the jobs that ask for them: {SKILLS_HTML}")
    if not args.no_open:
        open_file(SKILLS_HTML)


def cmd_watch(args, cfg):
    mins = max(10, int(cfg.get("check_every_minutes", 30)))
    print(f"Checking every {mins} minutes. Keep this window open (Ctrl+C to stop).")
    while True:
        cmd_run(args, load_config())
        time.sleep(mins * 60)


def parse_level(s):
    s = (s or "").strip().lower()
    if s.isdigit() and 1 <= int(s) <= len(LEVEL_ORDER):
        return LEVEL_ORDER[int(s) - 1]
    aliases = {"internship": "intern", "fresh": "fresher", "0": "fresher", "0-1": "fresher",
               "new grad": "fresher", "1": "1-3", "2": "1-3", "3": "3-6", "6": "6+", "senior": "6+"}
    return s if s in LEVELS else aliases.get(s)


def parse_locations(s):
    locs = [l.strip() for l in (s or "").split(",") if l.strip()]
    return [] if any(l.lower() in ("any", "anywhere", "all", "worldwide") for l in locs) else locs


def parse_roles(ans):
    picks = [x.strip() for x in ans.split(",") if x.strip()]
    if picks and all(x.isdigit() and 1 <= int(x) <= len(ROLE_PRESETS) for x in picks):
        roles, label = [], ROLE_PRESETS[int(picks[0]) - 1][2]
        for x in picks:
            roles += ROLE_PRESETS[int(x) - 1][1]
        return list(dict.fromkeys(roles)), label
    return picks, (picks[0] if picks else "software engineer")


def add_companies(names, cfg):
    directory = load_directory()
    have = {norm_name(c["name"]) for c in cfg["companies"]}
    for name in names:
        if norm_name(name) in have:
            print(f"  {name}: already watching")
            continue
        c = resolve_company(name, directory, ask_user=interactive())
        if not c:
            print(f"  {name}: not in the built-in list. Run  find \"{name}\"  to look for its job board.")
            continue
        cfg["companies"].append(c)
        have.add(norm_name(c["name"]))
        status = (f"OK ({detect_source(company_urls(c)[0])['label']})" if company_urls(c)
                  else "LinkedIn links only (its careers site isn't supported)")
        print(f"  {c['name']}: {status}")
    save_json(CONFIG_PATH, cfg)


def cmd_add(args, cfg):
    if not args.url:
        add_companies(split_names(args.company), cfg)
        return
    # One company with a link the student gave (any job page from its careers site).
    name = " ".join(args.company).strip(" ,")
    try:
        src = detect_source(args.url)
        c = {"name": name, "url": args.url.strip()}
    except ValueError as e:
        print(f"  {e}")
        print(f"  Saved {name} with LinkedIn links only; the script can't read that careers site.")
        c = {"name": name, "url": None, "careers": args.url.strip()}
        src = None
    if src:
        try:
            jobs = FETCHERS[src["ats"]](src, {"days": 1, "country": country_hint(cfg.get("profile") or {}),
                                             "places": (cfg.get("profile") or {}).get("locations") or []})
            print(f"  {name}: OK ({src['label']}), the link works ({len(jobs)} jobs read).")
        except FetchError as e:
            print(f"  {name}: saved, but checking the link failed right now ({e}).")
    cfg["companies"] = [x for x in cfg["companies"] if norm_name(x["name"]) != norm_name(name)] + [c]
    save_json(CONFIG_PATH, cfg)


def cmd_find(args, cfg):
    """Look a company up without changing anything; prints what to run next."""
    directory = load_directory()
    for name in split_names(args.company):
        e = directory.get(norm_name(name))
        if e:
            if company_urls(e):
                print(f"{name}: built in as {e['name']} ({detect_source(company_urls(e)[0])['label']}). "
                      f"Add it with:  add \"{e['name']}\"")
            else:
                print(f"{name}: built in as {e['name']}, but its careers site can't be read "
                      f"({e.get('careers') or 'no link'}). Adding it still gives LinkedIn links:  add \"{e['name']}\"")
            continue
        close = difflib.get_close_matches(norm_name(name), list(directory), n=3, cutoff=0.75)
        if close:
            print(f"{name}: not built in. Did you mean: {', '.join(directory[c]['name'] for c in close)}?")
        hits = guess_boards(name)
        if not hits:
            print(f"{name}: no job board found automatically. Get one job link from {name}'s careers "
                  f"site (click a job, then Apply), then run:  add \"{name}\" --url \"<link>\"")
        for h in hits[:3]:
            print(f"{name}: possible match on {h['ats'].title()} with {h['count']} open jobs, for example:")
            for t, l in h["sample"]:
                print(f"    - {t}" + (f" ({l})" if l else ""))
            print(f"  It may be a different company with the same name. If it's right:  "
                  f"add \"{name}\" --url {h['url']}")


def cmd_remove(args, cfg):
    gone = {norm_name(n) for n in split_names(args.company)}
    before = len(cfg["companies"])
    cfg["companies"] = [c for c in cfg["companies"] if norm_name(c["name"]) not in gone]
    save_json(CONFIG_PATH, cfg)
    print(f"Removed {before - len(cfg['companies'])} compan{'y' if before - len(cfg['companies']) == 1 else 'ies'}.")


def cmd_companies(args, cfg):
    if not cfg["companies"]:
        print("No companies yet. Add some with:  add Google, Amazon, Stripe")
    for c in cfg["companies"]:
        how = detect_source(company_urls(c)[0])["label"] if company_urls(c) else "LinkedIn links only"
        print(f"  {c['name']:30} {how}")


SETUP_FLAGS = ("role", "exp", "loc", "college", "companies", "background")


def setup_from_flags(args, cfg):
    """Setup in one line (for scripts and AI assistants), e.g.
    setup --role 1 --exp fresher --loc india --college "NIT Trichy" --companies "Google, Amazon" --background yes"""
    p = dict(cfg.get("profile") or {})
    if args.role:
        p["roles"], p["role_label"] = parse_roles(args.role)
    if args.exp:
        level = parse_level(args.exp)
        if not level:
            print(f"Unknown --exp '{args.exp}'. Use one of: {', '.join(LEVEL_ORDER)}")
            return False
        p["level"] = level
    if args.loc is not None:
        p["locations"] = parse_locations(args.loc)
    if args.college is not None:
        p["college"] = args.college.strip()
    p.setdefault("roles", ROLE_PRESETS[0][1])
    p.setdefault("role_label", ROLE_PRESETS[0][2])
    p.setdefault("level", "fresher")
    p.setdefault("locations", ["india"])
    p.setdefault("college", "")
    cfg["profile"] = p
    save_json(CONFIG_PATH, cfg)
    level = LEVELS.get(p["level"], LEVELS["any"])["label"]
    print(f"Saved: {p['role_label']} roles, {level}, in {', '.join(p['locations']) or 'anywhere'}"
          + (f", college {p['college']}." if p["college"] else "."))
    if args.companies:
        add_companies(split_names([args.companies]), cfg)
    if args.background == "yes":
        if cfg["companies"]:
            cmd_install(args, cfg)
        else:
            print("Background checks not set up: add companies first.")
    return True


def cmd_setup(args, cfg):
    if any(getattr(args, k, None) is not None for k in SETUP_FLAGS):
        if setup_from_flags(args, cfg) and cfg["companies"]:
            print("\nHere's what was posted recently:\n")
            args.days = 1
            args.no_open = getattr(args, "no_open", False)
            cmd_today(args, cfg)
        return
    p = cfg.get("profile") or {}
    print("\nJob Alert setup. Press Enter to accept the answer in [brackets].\n")
    print("1) What kind of role do you want?")
    for i, (label, _, _) in enumerate(ROLE_PRESETS, 1):
        print(f"   {i}. {label}")
    roles, label = parse_roles(ask("   Pick numbers (e.g. 1 or 1,2) or type your own keywords", "1"))
    print("\n2) How much work experience do you have?")
    for i, key in enumerate(LEVEL_ORDER, 1):
        print(f"   {i}. {LEVELS[key]['label']}")
    default_level = str(LEVEL_ORDER.index(p["level"]) + 1) if p.get("level") in LEVEL_ORDER else "2"
    level = None
    while not level:
        level = parse_level(ask("   Pick a number", default_level))
    print("\n3) Where? Type cities separated by commas, e.g. bangalore, hyderabad, remote.")
    print("   'india' means anywhere in India.")
    locs = ask("   Locations", ", ".join(p.get("locations") or ["india"]))
    locations = parse_locations(locs)
    print("\n4) Your college name, to find alumni who work there (optional).")
    college = ask("   College", p.get("college", ""))
    cfg["profile"] = {"roles": roles, "role_label": label, "level": level,
                      "locations": locations, "college": college}
    save_json(CONFIG_PATH, cfg)

    print("\n5) Which companies? Separate with commas, e.g. Google, Amazon, NVIDIA, Stripe")
    have = ", ".join(c["name"] for c in cfg["companies"])
    if have:
        print(f"   You already watch: {have}")
    names = ask("   Companies to add")
    if names:
        add_companies(split_names([names]), cfg)

    n = cfg["notify"]
    if not n.get("ntfy_topic") and ask_yes("\n6) Also get alerts on your phone? (uses the free ntfy app)", False):
        n["ntfy_topic"] = "jobs-" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(12))
        save_json(CONFIG_PATH, cfg)
        print("   Install 'ntfy' from the App Store or Play Store, tap +, and subscribe to:")
        print(f"      {n['ntfy_topic']}")
        input("   Press Enter once you've subscribed, and I'll send a test alert...")
        try:
            notify_ntfy(n["ntfy_topic"], "Job Alert is set up", "You'll get new jobs here.", "https://ntfy.sh")
        except Exception as e:
            print(f"   (couldn't send the test: {e})")

    if cfg["companies"] and ask_yes("\n7) Check every 30 minutes in the background and alert you about new jobs?", True):
        cmd_install(args, cfg)

    print("\nAll set. Here's what was posted recently:\n")
    args.days = getattr(args, "days", 1) or 1
    args.no_open = getattr(args, "no_open", False)
    cmd_today(args, cfg)
    print("\nNext time, just run the script again to see today's jobs.")


# --------------------------------------------------------------------------- #
# Background checks (launchd on Mac, Task Scheduler on Windows, cron on Linux).
# The script is copied to the data folder so it keeps working if the
# downloaded folder is moved, and so macOS lets the background job read it.
# --------------------------------------------------------------------------- #
PLIST = os.path.expanduser("~/Library/LaunchAgents/com.jobalert.check.plist")
HELPER_PLIST = os.path.expanduser("~/Library/LaunchAgents/com.jobalert.helper.plist")
TASK = "JobAlert"


def wait_for_resumes(cfg, limit=420):
    """Installing restarts the helper, which would cut off a resume that's already being paid for."""
    def writing():
        return os.path.exists(resume.DB_PATH) and any(r["status"] == "waiting" for r in resume.by_url().values())

    # With "auto" on, waiting ones can be there for days, and the checks write them.
    if resume_settings(cfg)["auto"] or not (helper_running() and writing()):
        return
    print("   A resume is being written. Waiting for it to finish (a minute or two)...")
    end = time.time() + limit
    while time.time() < end and helper_running() and writing():
        time.sleep(2)


def cmd_install(args, cfg):
    wait_for_resumes(cfg)
    app = os.path.join(DATA_DIR, "app")
    os.makedirs(app, exist_ok=True)
    script = os.path.join(app, "job_alert.py")
    if os.path.abspath(__file__) != script:
        for name in ("resume.py", "tracker.py"):   # first: the script needs them
            shutil.copy2(os.path.join(HERE, name), os.path.join(app, name))
        shutil.copytree(DASHBOARD_DIR, os.path.join(app, "dashboard"), dirs_exist_ok=True)
        shutil.copy2(os.path.abspath(__file__), script)
        resume.sync_env()
        if os.path.exists(os.path.join(HERE, "companies.json")):
            shutil.copy2(os.path.join(HERE, "companies.json"), os.path.join(app, "companies.json"))
    helper_info()
    mins = min(59, max(10, int(cfg.get("check_every_minutes", 30))))
    system = platform.system()
    # A stable path (e.g. /opt/homebrew/bin/python3) survives Python upgrades better.
    py = sys.executable if system == "Windows" else (shutil.which("python3") or sys.executable)
    if system == "Darwin":
        ok, r = True, None
        for path, label, what, when in (
                (PLIST, "com.jobalert.check", "run",
                 f"<key>StartInterval</key><integer>{mins * 60}</integer>\n  <key>RunAtLoad</key><false/>"),
                (HELPER_PLIST, "com.jobalert.helper", "serve", "<key>KeepAlive</key><true/>\n  <key>RunAtLoad</key><true/>")):
            plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{label}</string>
  <key>ProgramArguments</key><array>
    <string>{html.escape(py)}</string><string>{html.escape(script)}</string><string>{what}</string>
  </array>
  {when}
  <key>WorkingDirectory</key><string>{html.escape(app)}</string>
  <key>StandardOutPath</key><string>{html.escape(os.path.join(DATA_DIR, 'background.txt'))}</string>
  <key>StandardErrorPath</key><string>{html.escape(os.path.join(DATA_DIR, 'background.txt'))}</string>
</dict></plist>
"""
            os.makedirs(os.path.dirname(path), exist_ok=True)
            subprocess.run(["launchctl", "unload", path], capture_output=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(plist)
            r = subprocess.run(["launchctl", "load", "-w", path], capture_output=True, text=True)
            ok = ok and r.returncode == 0
    elif system == "Windows":
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
        exe = pyw if os.path.exists(pyw) else py
        r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", str(mins), "/TN", TASK,
                            "/TR", f'"{exe}" "{script}" run'], capture_output=True, text=True)
        ok = r.returncode == 0
    else:
        line = f"*/{mins} * * * * \"{py}\" \"{script}\" run >> \"{os.path.join(DATA_DIR, 'background.txt')}\" 2>&1 # job-alert"
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        lines = [l for l in (cur.stdout if cur.returncode == 0 else "").splitlines() if "# job-alert" not in l]
        r = subprocess.run(["crontab", "-"], input="\n".join(lines + [line]) + "\n", capture_output=True, text=True)
        ok = r.returncode == 0
    if ok:
        start_helper()
        if cfg.get("profile"):   # so the page has the resume buttons straight away
            state = load_state()
            write_alerts_html(state, cfg["profile"], stale_companies(cfg.get("companies") or [], state))
        print(f"   Done. Your computer will check every {mins} minutes while it's on, "
              f"and pop up an alert for new jobs.")
        print("   Open your dashboard with:  python3 job_alert.py dashboard")
        print(f"   Every alert is also saved in {ALERTS_HTML}")
    else:
        print(f"   Couldn't set up background checks ({(r.stderr or '').strip()}).")
        print("   Instead, keep a window open running:  python3 job_alert.py watch")


def cmd_uninstall(args, cfg):
    system = platform.system()
    if system == "Darwin":
        for path in (PLIST, HELPER_PLIST):
            subprocess.run(["launchctl", "unload", path], capture_output=True)
            if os.path.exists(path):
                os.remove(path)
    elif system == "Windows":
        subprocess.run(["schtasks", "/Delete", "/F", "/TN", TASK], capture_output=True)
    else:
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        if cur.returncode == 0:
            lines = [l for l in cur.stdout.splitlines() if "# job-alert" not in l]
            subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n", capture_output=True, text=True)
    if os.path.exists(HELPER_PATH):
        os.remove(HELPER_PATH)   # the helper stops when this is gone
    print("Background checks stopped.")


def cmd_test_notify(args, cfg):
    job = mkjob("test", "Software Engineer (test alert)", "Bengaluru", "https://example.com", age_days=0)
    send_alerts(cfg, "Test Company", [job], people_links("Test Company", cfg.get("profile") or {}))
    print("Sent. If nothing popped up: on a Mac, allow notifications for 'Script Editor' in "
          "System Settings > Notifications; on Windows, check that Focus / Do Not Disturb is off.")


def main():
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="See jobs posted today, with apply and referral links.")
    sub = parser.add_subparsers(dest="cmd")
    s = sub.add_parser("search", help="one-off search, e.g. search Akamai --exp fresher")
    s.add_argument("company", nargs="+")
    s.add_argument("--role", help="keywords, comma separated (default: your setup, or software engineer)")
    s.add_argument("--exp", help="intern, fresher, 1-3, 3-6, 6+ or any")
    s.add_argument("--loc", help="cities, comma separated (default india = anywhere in India; 'anywhere' = no filter)")
    for p in (s, sub.add_parser("today", help="jobs posted recently at the companies you watch")):
        p.add_argument("--days", type=int, default=1, help="how many days back to look (default 1)")
        p.add_argument("--no-open", action="store_true", help="don't open the results in the browser")
    st = sub.add_parser("setup", help="answer the setup questions, or give the answers as options")
    st.add_argument("--role", help="menu numbers (e.g. 1 or 1,2) or your own keywords, comma separated")
    st.add_argument("--exp", help="intern, fresher, 1-3, 3-6, 6+ or any")
    st.add_argument("--loc", help="cities, comma separated (india = anywhere in India; 'anywhere' = no filter)")
    st.add_argument("--college", help="for LinkedIn alumni searches")
    st.add_argument("--companies", help="comma separated, e.g. \"Google, Amazon, NVIDIA\"")
    st.add_argument("--background", choices=["yes", "no"], help="check every 30 min and pop up alerts")
    st.add_argument("--no-open", action="store_true", help="don't open the results in the browser")
    sub.add_parser("skills", help="skills your matching jobs ask for, most wanted first").add_argument(
        "--no-open", action="store_true", help="don't open the page in the browser")
    rs = sub.add_parser("resume", help="your background for resumes, and the resumes written")
    rs.add_argument("what", nargs="?", default="status",
                    choices=["status", "setup", "make", "list", "import", "export"],
                    help="setup [part]: answer questions about your background; make <job>: write one now")
    rs.add_argument("rest", nargs="*")
    rs.add_argument("--model", help="with make: try another OpenRouter model")
    rs.add_argument("--no-open", action="store_true")
    a = sub.add_parser("add", help="start watching companies")
    a.add_argument("company", nargs="+")
    a.add_argument("--url", help="a job link from the company's careers site (for one company)")
    sub.add_parser("find", help="look a company up without changing anything").add_argument("company", nargs="+")
    sub.add_parser("remove").add_argument("company", nargs="+")
    for name in ("companies", "install", "uninstall", "run", "watch", "serve", "dashboard", "test-notify"):
        sub.add_parser(name)
    args = parser.parse_args()
    cfg = load_config()

    cmd = args.cmd
    if cmd is None:
        cmd = "today" if cfg.get("profile") and cfg.get("companies") else "setup"
        args.days, args.no_open = 1, False
    if cmd in ("today", "run", "watch", "skills") and not cfg.get("profile"):
        if not interactive():
            log("Not set up yet. Run the script in a terminal first.")
            return
        cmd = "setup"
        args.days, args.no_open = 1, False
    commands = {"search": cmd_search, "today": cmd_today, "add": cmd_add, "find": cmd_find, "remove": cmd_remove,
                "companies": cmd_companies, "skills": cmd_skills, "resume": cmd_resume, "setup": cmd_setup, "install": cmd_install,
                "uninstall": cmd_uninstall, "run": cmd_run, "watch": cmd_watch, "serve": cmd_serve, "dashboard": cmd_dashboard,
                "test-notify": cmd_test_notify}
    try:
        commands[cmd](args, cfg)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
