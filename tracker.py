"""The job application tracker: what's saved, and the rules for changing it.

Everything is in ~/.job-alert/tracker.db (SQLite). Jobs found by the checks are in
`jobs`. What the student adds is in the other tables, and a check never writes to those.
"""
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import time
import urllib.parse
from contextlib import contextmanager
from datetime import date, datetime, timedelta

DATA_DIR = os.environ.get("JOB_ALERT_HOME") or os.path.join(os.path.expanduser("~"), ".job-alert")
DB_PATH = os.path.join(DATA_DIR, "tracker.db")
BACKUP_PATH = os.path.join(DATA_DIR, "tracker.backup.db")

STATUSES = ["Saved", "Applied", "Assessment", "Interview", "Offer", "Rejected", "Withdrawn"]
CLOSED = ("Rejected", "Withdrawn")
KINDS = ["HR", "Technical", "System design", "Managerial", "Assignment review", "Other"]
MODES = ["Online", "Phone", "In person"]
STAGES = ["To connect", "Request sent", "Connected", "Asked", "Referred", "No luck"]   # a person who could refer the student
OUTCOMES = ["", "Waiting to hear", "Passed", "Not selected", "Cancelled"]
SETTINGS = {"follow_up_days": 7, "theme": "auto"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, company TEXT NOT NULL, title TEXT NOT NULL, location TEXT, url TEXT,
    source TEXT, min_years INTEGER, posted INTEGER, found INTEGER NOT NULL, description TEXT, people TEXT);
CREATE TABLE IF NOT EXISTS job_marks (
    job_id TEXT PRIMARY KEY, hidden INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT UNIQUE, link TEXT UNIQUE,
    company TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL DEFAULT '', website TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '', employment TEXT NOT NULL DEFAULT '', experience TEXT NOT NULL DEFAULT '',
    salary TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, applied TEXT, deadline TEXT,
    recruiter TEXT NOT NULL DEFAULT '', recruiter_email TEXT NOT NULL DEFAULT '',
    recruiter_linkedin TEXT NOT NULL DEFAULT '', referral TEXT NOT NULL DEFAULT '',
    resume TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
    saved INTEGER NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    at INTEGER NOT NULL, kind TEXT NOT NULL, status TEXT, text TEXT NOT NULL, undo TEXT);
CREATE TABLE IF NOT EXISTS interviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    round TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL, mode TEXT NOT NULL, starts TEXT NOT NULL,
    minutes INTEGER NOT NULL, link TEXT NOT NULL DEFAULT '', interviewer TEXT NOT NULL DEFAULT '',
    prep TEXT NOT NULL DEFAULT '', outcome TEXT NOT NULL DEFAULT '', feedback TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    due TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', done INTEGER, auto INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_app ON events(app_id);
"""

CONTACTS = """
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, company TEXT NOT NULL,
    profile TEXT NOT NULL DEFAULT '', link TEXT UNIQUE, role TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
    job_id TEXT, stage TEXT NOT NULL, due TEXT, notes TEXT NOT NULL DEFAULT '',
    added INTEGER NOT NULL, moved INTEGER NOT NULL);
"""

# Companies typed in for a person, offered again later. This is not the list of companies being watched.
SAVED_COMPANIES = """
CREATE TABLE IF NOT EXISTS saved_companies (name TEXT PRIMARY KEY COLLATE NOCASE);
INSERT OR IGNORE INTO saved_companies SELECT company FROM contacts;
"""


class Problem(Exception):
    """Something the student can fix. The message is shown to them."""

    def __init__(self, message, code=400, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


@contextmanager
def db():
    """One transaction: all of it is saved, or none of it."""
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(DB_PATH):
        os.close(os.open(DB_PATH, os.O_CREAT | os.O_WRONLY, 0o600))   # personal: only this user can read it
    con = sqlite3.connect(DB_PATH, timeout=15)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version < 3:
            con.executescript(("" if version else SCHEMA) + CONTACTS + SAVED_COMPANIES + "PRAGMA user_version=3;")
        with con:
            yield con
    finally:
        con.close()


def backup():
    """One copy a day, in case the file is ever damaged or deleted."""
    if not os.path.exists(DB_PATH):
        return
    if os.path.exists(BACKUP_PATH) and time.time() - os.path.getmtime(BACKUP_PATH) < 86400:
        return
    tmp = BACKUP_PATH + ".tmp"
    os.close(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600))
    src, dst = sqlite3.connect(DB_PATH, timeout=15), sqlite3.connect(tmp)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    os.replace(tmp, BACKUP_PATH)


# --------------------------------------------------------------------------- #
# Checking what comes in
# --------------------------------------------------------------------------- #
def job_key(url):
    return hashlib.sha256(url.encode()).hexdigest()[:20]


def clean_url(url):
    """The same link without tracking extras, to spot the same job added twice."""
    u = urllib.parse.urlsplit((url or "").strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True)
             if not re.match(r"utm_|gh_src$|ref$|source$|src$|trk$", k, re.I)]
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path.rstrip("/"),
                                    urllib.parse.urlencode(query), ""))


def _text(v, limit=300):
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)):
        raise Problem("That isn't text.")
    v = str(v).replace("\x00", "").strip()
    if len(v) > limit:
        raise Problem(f"That's too long. Keep it under {limit} characters.")
    return v


def _link(v):
    v = _text(v, 2000)
    if v and not re.match(r"https?://[^\s/]+", v, re.I):
        if re.match(r"[a-z][a-z0-9+.-]*:", v, re.I) or " " in v or "." not in v:
            raise Problem("Links need to start with https://")
        v = "https://" + v
    return v


def _email(v):
    v = _text(v, 200)
    if v and not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+$", v):
        raise Problem("That email address doesn't look right.")
    return v


def _day(v, empty=True):
    v = _text(v, 10)
    if not v and empty:
        return None
    try:
        return datetime.strptime(v, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise Problem("Choose a date.") from None


def _moment(v, empty=True):
    v = _text(v, 16)
    if not v and empty:
        return None
    try:
        return datetime.strptime(v, "%Y-%m-%dT%H:%M").strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        raise Problem("Choose a date and time.") from None


def _pick(options):
    def check(v):
        if v not in options:
            raise Problem(f"Choose one of: {', '.join(o for o in options if o)}.")
        return v
    return check


def _required(name):
    def check(v):
        v = _text(v)
        if not v:
            raise Problem(f"Add the {name}.")
        return v
    return check


def _minutes(v):
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise Problem("Add how many minutes it lasts.") from None
    if not 5 <= v <= 1440:
        raise Problem("An interview can last from 5 minutes to 24 hours.")
    return v


def _long(v):
    return _text(v, 20000)


# What can be edited on an application, and how each field is checked. Status has its own rules (set_status).
FIELDS = {"company": _required("company"), "title": _required("position"), "url": _link, "website": _link,
          "location": _text, "employment": _text, "experience": _text, "salary": _text, "applied": _day,
          "deadline": _moment, "recruiter": _text, "recruiter_email": _email, "recruiter_linkedin": _link,
          "referral": _text, "resume": _text, "description": _long, "notes": _long}
INTERVIEW = {"round": _text, "kind": _pick(KINDS), "mode": _pick(MODES), "starts": lambda v: _moment(v, False),
             "minutes": _minutes, "link": _link, "interviewer": _text, "prep": _long,
             "outcome": _pick(OUTCOMES), "feedback": _long}


def _row(con, table, row_id, what):
    try:
        row = con.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
    except (sqlite3.Error, OverflowError):
        row = None
    if not row:
        raise Problem(f"This {what} isn't here any more. Refresh the page.", 404)
    return row


# --------------------------------------------------------------------------- #
# Jobs found by the checks
# --------------------------------------------------------------------------- #
def record_jobs(jobs):
    """jobs: dicts with company, title, url and found. A job already here keeps everything it has;
    only a missing description is filled in."""
    new = 0
    with db() as con:
        for j in jobs:
            if not (j.get("url") and j.get("title") and j.get("company")):
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (job_key(j["url"]), j["company"], j["title"], j.get("location") or "", j["url"], j.get("source") or "",
                 j.get("min_years"), j.get("posted"), int(j.get("found") or time.time()), j.get("description") or "",
                 json.dumps(j.get("people") or [])))
            new += cur.rowcount
            if not cur.rowcount and j.get("description"):
                con.execute("UPDATE jobs SET description=? WHERE id=? AND description=''",
                            (j["description"], job_key(j["url"])))
    return new


def known_jobs():
    """{job id: whether its description is saved}"""
    with db() as con:
        return {r["id"]: bool(r["d"]) for r in con.execute("SELECT id, description<>'' d FROM jobs")}


def get_job(job_id):
    with db() as con:
        j = dict(_row(con, "jobs", job_id, "job"))
        notes = (con.execute("SELECT notes FROM applications WHERE job_id=?", (job_id,)).fetchone()
                 or con.execute("SELECT notes FROM job_marks WHERE job_id=?", (job_id,)).fetchone())
        j["notes"] = notes["notes"] if notes else ""
    try:
        j["people"] = json.loads(j["people"] or "[]")
    except ValueError:
        j["people"] = []
    return j


def hide_job(p):
    with db() as con:
        _row(con, "jobs", p.get("job"), "job")
        con.execute("INSERT INTO job_marks (job_id, hidden) VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET hidden=excluded.hidden",
                    (p["job"], 1 if p.get("hidden") else 0))


def note_job(p):
    notes = _long(p.get("notes"))
    with db() as con:
        _row(con, "jobs", p.get("job"), "job")
        app = con.execute("SELECT id FROM applications WHERE job_id=?", (p["job"],)).fetchone()
        if not app:   # kept with the job, and moved to the application if it's saved later
            con.execute("INSERT INTO job_marks (job_id, notes) VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET notes=excluded.notes",
                        (p["job"], notes))
    if app:
        edit_app({"id": app["id"], "fields": {"notes": notes}})


# --------------------------------------------------------------------------- #
# Applications
# --------------------------------------------------------------------------- #
def _event(con, app_id, kind, text, status=None, undo=None):
    now = int(time.time())
    con.execute("UPDATE applications SET updated=? WHERE id=?", (now, app_id))
    if kind in ("note", "details"):   # typing in several goes is one entry, not twenty
        last = con.execute("SELECT id, kind, at FROM events WHERE app_id=? ORDER BY id DESC LIMIT 1", (app_id,)).fetchone()
        if last and last["kind"] == kind and now - last["at"] < 1800:
            con.execute("UPDATE events SET at=? WHERE id=?", (now, last["id"]))
            return last["id"]
    return con.execute("INSERT INTO events (app_id, at, kind, status, text, undo) VALUES (?,?,?,?,?,?)",
                       (app_id, now, kind, status, text, json.dumps(undo) if undo else None)).lastrowid


def _change_status(con, app, status, resume=""):
    """Returns the event id, for undo."""
    before = {"status": app["status"], "applied": app["applied"], "resume": app["resume"], "followup": None, "dropped": []}
    applied = app["applied"]
    if status == "Saved":
        applied = None
    elif not applied and status != "Withdrawn":
        applied = date.today().isoformat()
    con.execute("UPDATE applications SET status=?, applied=?, resume=CASE WHEN resume='' THEN ? ELSE resume END WHERE id=?",
                (status, applied, resume if applied else "", app["id"]))
    days = _setting(con, "follow_up_days")
    if status == "Applied" and days and not con.execute(
            "SELECT 1 FROM followups WHERE app_id=? AND done IS NULL", (app["id"],)).fetchone():
        before["followup"] = con.execute("INSERT INTO followups (app_id, due, auto) VALUES (?,?,1)", (
            app["id"], (date.today() + timedelta(days=days)).isoformat())).lastrowid
    if status not in ("Applied", "Withdrawn", "Rejected"):
        # They replied, so there's nothing to chase. Follow-ups the student added or changed stay.
        before["dropped"] = [r["due"] for r in con.execute(
            "SELECT due FROM followups WHERE app_id=? AND auto=1 AND done IS NULL", (app["id"],))]
        con.execute("DELETE FROM followups WHERE app_id=? AND auto=1 AND done IS NULL", (app["id"],))
    return _event(con, app["id"], "status", "Applied" if status == "Applied" else f"Moved to {status}", status, before)


def save_job(p):
    """Adds a found job to the tracker, or moves it if it's there already. Never makes a second one."""
    status = _pick(STATUSES)(p.get("status") or "Saved")
    with db() as con:
        j = _row(con, "jobs", p.get("job"), "job")
        link = clean_url(j["url"])
        app = con.execute("SELECT * FROM applications WHERE job_id=? OR link=?", (j["id"], link)).fetchone()
        created = not app
        if created:
            now = int(time.time())
            mark = con.execute("SELECT notes FROM job_marks WHERE job_id=?", (j["id"],)).fetchone()
            app_id = con.execute(
                "INSERT INTO applications (job_id, link, company, title, url, location, experience, status, notes, saved, updated) "
                "VALUES (?,?,?,?,?,?,?,'Saved',?,?,?)",
                (j["id"], link, j["company"], j["title"], j["url"], j["location"],
                 f"{j['min_years']}+ years" if j["min_years"] is not None else "", mark["notes"] if mark else "", now, now)).lastrowid
            _event(con, app_id, "saved", "Saved", "Saved")
            app = _row(con, "applications", app_id, "application")
        elif not app["job_id"]:   # added by hand before the checks found it
            con.execute("UPDATE applications SET job_id=? WHERE id=?", (j["id"], app["id"]))
        con.execute("UPDATE job_marks SET hidden=0 WHERE job_id=?", (j["id"],))
        event = _change_status(con, app, status, _text(p.get("resume"))) if status not in ("Saved", app["status"]) else None
        return {"id": app["id"], "created": created, "event": event}


def add_app(p):
    """Adds an application by hand."""
    fields = {k: check(p.get(k)) for k, check in FIELDS.items() if p.get(k) or k in ("company", "title")}
    status = _pick(STATUSES)(p.get("status") or "Applied")
    link = clean_url(fields["url"]) if fields.get("url") else None
    with db() as con:
        same = (con.execute("SELECT id FROM applications WHERE link=?", (link,)).fetchone() if link else
                con.execute("SELECT id FROM applications WHERE lower(company)=lower(?) AND lower(title)=lower(?)",
                            (fields["company"], fields["title"])).fetchone())
        if same:
            raise Problem("This job is already in your tracker.", 409, existing=same["id"])
        job = next((r["id"] for r in con.execute("SELECT id, url FROM jobs") if link and clean_url(r["url"]) == link), None)
        if status == "Saved":
            fields.pop("applied", None)
        now = int(time.time())
        fields.update(status="Saved", job_id=job, link=link, saved=now, updated=now)
        app_id = con.execute(f"INSERT INTO applications ({','.join(fields)}) VALUES ({','.join('?' * len(fields))})",
                             list(fields.values())).lastrowid
        _event(con, app_id, "saved", "Added to the tracker", "Saved")
        if status != "Saved":
            # "added": this is where it already stood, so it says nothing about how fast they replied.
            event = _change_status(con, _row(con, "applications", app_id, "application"), status)
            con.execute("UPDATE events SET kind='added', undo=NULL WHERE id=?", (event,))
        return {"id": app_id}


def edit_app(p):
    fields = p.get("fields")
    if not isinstance(fields, dict) or not fields or set(fields) - set(FIELDS):
        raise Problem("Nothing to save.")
    values = {k: FIELDS[k](v) for k, v in fields.items()}
    with db() as con:
        app = _row(con, "applications", p.get("id"), "application")
        values = {k: v for k, v in values.items() if v != app[k]}
        if not values:
            return
        if "applied" in values and values["applied"] is None and app["status"] not in ("Saved", "Withdrawn"):
            raise Problem(f"This application is at {app['status']}, so it needs the date you applied.")
        if values.get("applied") and app["status"] == "Saved":
            raise Problem("Change the status to Applied first.")
        if "url" in values:
            values["link"] = clean_url(values["url"]) if values["url"] else None
            if values["link"] and con.execute("SELECT 1 FROM applications WHERE link=? AND id<>?", (values["link"], app["id"])).fetchone():
                raise Problem("Another application already has this link.", 409)
        con.execute(f"UPDATE applications SET {','.join(k + '=?' for k in values)} WHERE id=?", [*values.values(), app["id"]])
        _event(con, app["id"], *(("note", "Notes updated") if set(values) == {"notes"} else ("details", "Details updated")))


def set_status(p):
    status = _pick(STATUSES)(p.get("status"))
    with db() as con:
        app = _row(con, "applications", p.get("id"), "application")
        if app["status"] == status:
            return {"id": app["id"], "event": None}
        return {"id": app["id"], "event": _change_status(con, app, status, _text(p.get("resume")))}


def undo_status(p):
    with db() as con:
        e = _row(con, "events", p.get("event"), "change")
        later = con.execute("SELECT 1 FROM events WHERE app_id=? AND id>? AND kind='status'", (e["app_id"], e["id"])).fetchone()
        if not e["undo"] or later:
            raise Problem("This can't be undone any more. Change the status instead.", 409)
        b = json.loads(e["undo"])
        con.execute("UPDATE applications SET status=?, applied=?, resume=?, updated=? WHERE id=?",
                    (b["status"], b["applied"], b["resume"], int(time.time()), e["app_id"]))
        con.execute("DELETE FROM followups WHERE id=? AND done IS NULL", (b["followup"],))
        con.executemany("INSERT INTO followups (app_id, due, auto) VALUES (?,?,1)", [(e["app_id"], due) for due in b["dropped"]])
        con.execute("DELETE FROM events WHERE id=?", (e["id"],))


def delete_app(p):
    """The job itself stays in the alerts. Its history, interviews and follow-ups go with it."""
    with db() as con:
        app = _row(con, "applications", p.get("id"), "application")
        if app["job_id"] and app["notes"]:
            con.execute("INSERT INTO job_marks (job_id, notes) VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET notes=excluded.notes",
                        (app["job_id"], app["notes"]))
        con.execute("DELETE FROM applications WHERE id=?", (app["id"],))


# --------------------------------------------------------------------------- #
# Interviews and follow-ups
# --------------------------------------------------------------------------- #
def _nice(iso):
    d = datetime.fromisoformat(iso)
    return f"{d.day} {d:%b}" + (f", {d:%H:%M}" if "T" in iso else "")


def save_interview(p):
    """Adds one, or changes it if there's an id. Adding one moves the application to Interview."""
    with db() as con:
        if p.get("id"):
            old = _row(con, "interviews", p["id"], "interview")
            values = {k: check(p[k]) for k, check in INTERVIEW.items() if k in p}
            if values:
                con.execute(f"UPDATE interviews SET {','.join(k + '=?' for k in values)} WHERE id=?", [*values.values(), old["id"]])
                moved = values.get("starts", old["starts"]) != old["starts"]
                _event(con, old["app_id"], "interview" if moved else "details",
                       f"Interview moved to {_nice(values['starts'])}" if moved else "Interview updated")
            return {"id": old["id"]}
        app = _row(con, "applications", p.get("app"), "application")
        values = {k: check(p.get(k) if p.get(k) is not None else {"kind": "Technical", "mode": "Online", "minutes": 60}.get(k, ""))
                  for k, check in INTERVIEW.items()}
        new = con.execute(f"INSERT INTO interviews (app_id,{','.join(values)}) VALUES (?{',?' * len(values)})",
                          [app["id"], *values.values()]).lastrowid
        moved = STATUSES.index(app["status"]) < STATUSES.index("Interview")
        if moved:
            _change_status(con, app, "Interview")
        _event(con, app["id"], "interview", f"Interview scheduled for {_nice(values['starts'])}")
        return {"id": new, "moved": moved}


def delete_interview(p):
    with db() as con:
        i = _row(con, "interviews", p.get("id"), "interview")
        con.execute("DELETE FROM interviews WHERE id=?", (i["id"],))
        _event(con, i["app_id"], "interview", f"Interview on {_nice(i['starts'])} deleted")


def save_followup(p):
    with db() as con:
        if p.get("id"):
            f = _row(con, "followups", p["id"], "follow-up")
            con.execute("UPDATE followups SET due=?, note=?, auto=0 WHERE id=?",
                        (_day(p.get("due", f["due"]), False), _text(p.get("note", f["note"]), 2000), f["id"]))
            return {"id": f["id"]}
        app = _row(con, "applications", p.get("app"), "application")
        due = _day(p.get("due"), False)
        new = con.execute("INSERT INTO followups (app_id, due, note) VALUES (?,?,?)",
                          (app["id"], due, _text(p.get("note"), 2000))).lastrowid
        _event(con, app["id"], "followup", f"Follow-up set for {_nice(due)}")
        return {"id": new}


def finish_followup(p):
    """Marks one as done, or as not done again."""
    with db() as con:
        f = _row(con, "followups", p.get("id"), "follow-up")
        done = bool(p.get("done", True))
        if done == bool(f["done"]):
            return
        con.execute("UPDATE followups SET done=? WHERE id=?", (int(time.time()) if done else None, f["id"]))
        if done:
            _event(con, f["app_id"], "followup_done", "Followed up")
        else:
            con.execute("DELETE FROM events WHERE id=(SELECT MAX(id) FROM events WHERE app_id=? AND kind='followup_done')", (f["app_id"],))


def delete_followup(p):
    with db() as con:
        f = _row(con, "followups", p.get("id"), "follow-up")
        con.execute("DELETE FROM followups WHERE id=?", (f["id"],))


# --------------------------------------------------------------------------- #
# People to connect with and ask for a referral. The student adds every one of them, by hand.
# --------------------------------------------------------------------------- #
def _profile_key(url):
    """One key for a LinkedIn profile, however its link was copied."""
    u = urllib.parse.urlsplit(url)
    m = re.match(r"/in/([^/]+)", u.path)
    if m and re.search(r"(^|\.)linkedin\.com$", u.hostname or "", re.I):
        return "linkedin:" + urllib.parse.unquote(m[1]).lower()
    return clean_url(url)


def _name_in(url):
    """linkedin.com/in/asha-rao-1a2b3c is Asha Rao. "" if the link doesn't say."""
    words = _profile_key(url)[9:].split("-") if _profile_key(url).startswith("linkedin:") else []
    while words and re.search(r"\d", words[-1]):
        words.pop()
    return " ".join(w.capitalize() for w in words) if 2 <= len(words) <= 4 and all(w.isalpha() for w in words) else ""


PERSON = {"name": _text, "company": _required("company"), "profile": _link, "role": _text, "city": _text,
          "job_id": _text, "due": _day, "notes": _long}


def _due_for(con, stage):
    """When to look again: they may not have accepted yet, or not have answered."""
    days = _setting(con, "follow_up_days")
    return (date.today() + timedelta(days=days)).isoformat() if days and stage in ("Request sent", "Asked") else None


def save_person(p):
    """Adds someone, or changes them if there's an id."""
    with db() as con:
        old = _row(con, "contacts", p["id"], "person") if p.get("id") else None
        values = {k: check(p.get(k)) for k, check in PERSON.items() if k in p or (not old and k != "due")}
        profile = values.get("profile", old["profile"] if old else "")
        if "name" in values:
            values["name"] = values["name"] or _name_in(profile)
            if not values["name"]:
                raise Problem("Add their name.")
        if "company" in values:   # written the way the job alerts write it, so they're found together
            same = con.execute("SELECT company FROM jobs WHERE lower(company)=lower(?) UNION ALL "
                               "SELECT name FROM saved_companies WHERE name=?", (values["company"],) * 2).fetchone()
            values["company"] = same["company"] if same else values["company"]
        if values.get("job_id"):
            _row(con, "jobs", values["job_id"], "job")
        elif "job_id" in values:
            values["job_id"] = None
        if "profile" in values:
            values["link"] = _profile_key(profile) if profile else None
        name, company = (values.get(k) or old[k] for k in ("name", "company"))
        twin = con.execute("SELECT name, stage FROM contacts WHERE id IS NOT ? AND (link=? OR (lower(name)=lower(?) AND "
                           "lower(company)=lower(?) AND (link IS NULL OR ? IS NULL)))",
                           (old["id"] if old else None, values.get("link", old["link"] if old else None), name, company,
                            values.get("link", old["link"] if old else None))).fetchone()
        if twin:
            raise Problem(f"{twin['name']} is already on your list, at \"{twin['stage']}\".", 409)
        con.execute("INSERT OR IGNORE INTO saved_companies VALUES (?)", (company,))
        if old:
            if values:
                con.execute(f"UPDATE contacts SET {','.join(k + '=?' for k in values)} WHERE id=?", [*values.values(), old["id"]])
            if p.get("stage") and p["stage"] != old["stage"]:
                # A date typed in the same form wins over the usual one.
                _move_person(con, old, _pick(STAGES)(p["stage"]), values["due"] if values.get("due") != old["due"] and "due" in values else "auto")
            return {"id": old["id"]}
        stage, now = _pick(STAGES)(p.get("stage") or STAGES[0]), int(time.time())
        values.update(stage=stage, due=_day(p.get("due")) or _due_for(con, stage), added=now, moved=now)
        return {"id": con.execute(f"INSERT INTO contacts ({','.join(values)}) VALUES ({','.join('?' * len(values))})",
                                  list(values.values())).lastrowid, "name": values["name"]}


def _move_person(con, person, stage, due="auto", moved=None):
    con.execute("UPDATE contacts SET stage=?, due=?, moved=? WHERE id=?",
                (stage, _due_for(con, stage) if due == "auto" else due, moved or int(time.time()), person["id"]))


def move_person(p):
    """To another stage. Returns how it was, which "undo" takes back."""
    with db() as con:
        c, stage, back = _row(con, "contacts", p.get("id"), "person"), _pick(STAGES)(p.get("stage")), p.get("undo")
        if isinstance(back, dict):
            moved = back.get("moved")
            if isinstance(moved, bool) or not isinstance(moved, int) or not c["added"] <= moved <= time.time() + 60:
                raise Problem("This can't be undone any more. Change the stage instead.", 409)
            _move_person(con, c, stage, _day(back.get("due")), moved)
        elif stage != c["stage"]:
            _move_person(con, c, stage)
        return {"was": {"stage": c["stage"], "due": c["due"], "moved": c["moved"]},
                "due": _row(con, "contacts", c["id"], "person")["due"]}


def forget_company(p):
    """Takes a company typed in earlier off the suggestions. One that's in use stays."""
    name = _text(p.get("name"))
    with db() as con:
        if con.execute("SELECT 1 FROM contacts WHERE lower(company)=lower(?)", (name,)).fetchone():
            raise Problem(f"Someone on your list is at {name}. Change their company first.", 409)
        con.execute("DELETE FROM saved_companies WHERE name=?", (name,))


def delete_person(p):
    with db() as con:
        con.execute("DELETE FROM contacts WHERE id=?", (_row(con, "contacts", p.get("id"), "person")["id"],))


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def _setting(con, name):
    row = con.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
    try:
        return json.loads(row["value"]) if row else SETTINGS[name]
    except ValueError:
        return SETTINGS[name]


def set_setting(p):
    name, value = p.get("name"), p.get("value")
    if name == "follow_up_days":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 90:
            raise Problem("Choose from 0 to 90 days. 0 turns it off.")
    elif name == "theme":
        _pick(["auto", "light", "dark"])(value)
    else:
        raise Problem("There's no such setting.")
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (name, json.dumps(value)))


# --------------------------------------------------------------------------- #
# Reading it back
# --------------------------------------------------------------------------- #
def _reached(events, status):
    """The stages an application really got to. Moving it back to Saved or Applied means the later ones were a mistake."""
    got = set()
    for s in [*events, status]:
        if s in ("Saved", "Applied"):
            got = set()
        elif s not in CLOSED:
            got.discard("Rejected")
        if s:
            got.add(s)
    return got


def analytics(con):
    """Every number comes from the saved records. Rates are left to the page, which knows how few is too few."""
    apps = [dict(r) for r in con.execute("SELECT * FROM applications")]
    history = {}
    for r in con.execute("SELECT app_id, at, kind, status FROM events WHERE kind IN ('status','added') ORDER BY id"):
        history.setdefault(r["app_id"], []).append(r)
    interviewed = {r["app_id"] for r in con.execute(
        "SELECT app_id FROM interviews WHERE outcome<>'Cancelled' AND starts<?", (datetime.now().strftime("%Y-%m-%dT%H:%M"),))}
    sent = [a for a in apps if a["applied"]]
    replied, interviews, offers, rejected, days = 0, 0, 0, 0, []
    for a in sent:
        events = history.get(a["id"], [])
        got = _reached([e["status"] for e in events], a["status"])
        if a["id"] in interviewed or "Offer" in got:
            got.add("Interview")
        interviews += "Interview" in got
        offers += "Offer" in got
        rejected += a["status"] == "Rejected"
        if got & {"Assessment", "Interview", "Offer", "Rejected"}:
            replied += 1
            start = next((i for i in range(len(events), 0, -1) if events[i - 1]["status"] in ("Saved", "Applied")), 0)
            first = next((e for e in events[start:] if e["status"] in ("Assessment", "Interview", "Offer", "Rejected")), None)
            if first and first["kind"] == "status":   # an application added late has no real reply date
                gap = (date.fromtimestamp(first["at"]) - date.fromisoformat(a["applied"])).days
                if gap >= 0:
                    days.append(gap)
    monday = date.today() - timedelta(days=date.today().weekday())
    oldest = min([date.fromisoformat(a["applied"]) for a in sent], default=monday)
    count = min(12, max(6, (monday - oldest).days // 7 + 2))
    weeks = [{"start": (monday - timedelta(weeks=i)).isoformat(), "sent": 0} for i in range(count - 1, -1, -1)]
    for a in sent:
        d = date.fromisoformat(a["applied"])
        i = count - 1 - (monday - (d - timedelta(days=d.weekday()))).days // 7
        if 0 <= i < count:
            weeks[i]["sent"] += 1
    companies = {}
    for a in sent:
        companies[a["company"]] = companies.get(a["company"], 0) + 1
    days.sort()
    return {"sent": len(sent), "replied": replied, "interviews": interviews, "offers": offers, "rejected": rejected,
            "reply_days": (days[len(days) // 2] + days[(len(days) - 1) // 2]) / 2 if days else None, "reply_count": len(days),
            "weeks": weeks, "companies": sorted(companies.items(), key=lambda c: (-c[1], c[0].lower()))}


def snapshot():
    """Everything the dashboard lists. Long texts are fetched one at a time (get_job, get_app)."""
    with db() as con:
        rows = lambda sql: [dict(r) for r in con.execute(sql)]
        return {
            "jobs": rows("SELECT j.id, company, title, location, url, source, min_years, posted, found, "
                         "COALESCE(hidden, 0) hidden, description<>'' has_description "
                         "FROM jobs j LEFT JOIN job_marks m ON m.job_id=j.id ORDER BY found DESC"),
            "apps": rows("SELECT id, job_id, company, title, url, location, status, applied, deadline, resume, saved, updated, "
                         "recruiter, referral, (SELECT MIN(due) FROM followups f WHERE f.app_id=a.id AND done IS NULL "
                         "AND a.status NOT IN ('Rejected','Withdrawn')) next_followup FROM applications a ORDER BY updated DESC"),
            "interviews": rows("SELECT * FROM interviews ORDER BY starts"),
            "followups": rows("SELECT * FROM followups ORDER BY due"),
            "contacts": rows("SELECT id, name, company, profile, role, city, job_id, stage, due, notes, added, moved FROM contacts "
                             "ORDER BY moved DESC, id DESC"),
            "saved_companies": [r["name"] for r in con.execute("SELECT name FROM saved_companies")],
            "events": rows("SELECT id, app_id, at, kind, status, text FROM events WHERE kind NOT IN ('details','added') ORDER BY at DESC, id DESC LIMIT 12"),
            "analytics": analytics(con),
            "settings": {name: _setting(con, name) for name in SETTINGS},
            "choices": {"statuses": STATUSES, "kinds": KINDS, "modes": MODES, "stages": STAGES, "outcomes": OUTCOMES},
        }


def get_app(app_id):
    with db() as con:
        a = dict(_row(con, "applications", app_id, "application"))
        a["events"] = [dict(r) for r in con.execute(
            "SELECT id, at, kind, status, text FROM events WHERE app_id=? ORDER BY at DESC, id DESC", (a["id"],))]
        job = con.execute("SELECT found, source, description FROM jobs WHERE id=?", (a["job_id"],)).fetchone()
    a["found"], a["source"] = (job["found"], job["source"]) if job else (None, "")
    a["description"] = a["description"] or (job["description"] if job else "")
    return a


def export_csv():
    names = ["company", "title", "status", "applied", "location", "url", "employment", "experience", "salary", "recruiter",
             "recruiter_email", "recruiter_linkedin", "referral", "resume", "deadline", "website", "notes"]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([n.replace("_", " ").capitalize() for n in names])
    with db() as con:
        for r in con.execute("SELECT * FROM applications ORDER BY saved"):
            # A leading = + - @ would run as a formula in Excel.
            w.writerow(["'" + v if v[:1] in "=+-@\t\r" and v else v for v in (str(r[n] or "") for n in names)])
    return "﻿" + out.getvalue()


# What the dashboard may do: POST /api/<name>
ACTIONS = {f.__name__: f for f in (
    hide_job, note_job, save_job, add_app, edit_app, set_status, undo_status, delete_app, save_interview, delete_interview,
    save_followup, finish_followup, delete_followup, save_person, move_person, delete_person, forget_company, set_setting)}
