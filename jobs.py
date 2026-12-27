"""Shared queue and tracker for the 15-minute and daily Codex runs."""
import argparse
import asyncio
import json
import io
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing
from copy import copy
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from discover import discover, excluded
from profile_config import BASE, TRACKER, RESUME, WORKSPACE, initialize, settings


def local_time():
    return datetime.now(ZoneInfo(settings()["timezone"]))


def normalized(value):
    return re.sub(r"[^a-z0-9]", "", str(value).casefold().replace("bangalore", "bengaluru"))


def identity(company, title, place):
    employer = normalized(company)
    role = normalized(title).replace("developer", "engineer").replace("softwaredevelopmentengineer", "softwareengineer")
    city = normalized(place)
    for location in settings()["locations"]:
        if normalized(location) in city:
            city = normalized(location)
            break
    return employer, role, city


def records(book):
    for name in ("Applied", "Review"):
        for row in book[name].iter_rows(min_row=4, values_only=True):
            if row[1]:
                yield name, row, str(row[9 if name == "Applied" else 8]), row[5 if name == "Applied" else 7]


def duplicate(book, job):
    for sheet, row, jid, url in records(book):
        place = row[4 if sheet == "Applied" else 5]
        if (job["id"] == jid or job["url"].split("?")[0] == str(url).split("?")[0]
                or identity(row[1], row[2], place) == identity(job["company"], job["title"], job["location"])):
            return sheet
    return None


def workbook():
    if not TRACKER.is_file():
        raise SystemExit("STOP: missing tracker")
    original = TRACKER.read_bytes()
    book = load_workbook(io.BytesIO(original))
    book.tracker_bytes = original
    if not all(name in book for name in ("Filters", "Applied", "Review")):
        raise SystemExit("STOP: tracker structure changed")
    return book


def save(book, name, values):
    original = book.tracker_bytes
    sheet = book[name]
    table = next(iter(sheet.tables.values()))
    end = sheet.max_row + 1
    if table.ref != f"A3:J{end-1}":
        raise SystemExit("STOP: unexpected table bounds")
    for index, value in enumerate(values, 1):
        cell = sheet.cell(end, index, value)
        if end > 4:
            cell._style = copy(sheet.cell(end-1, index)._style)
        else:
            cell.alignment = copy(sheet.cell(3, index).alignment)
        if isinstance(value, str):
            cell.data_type = "s"
    sheet.row_dimensions[end].height = 110
    table.ref = f"A3:J{end}"
    if table.autoFilter:
        table.autoFilter.ref = table.ref
    with tempfile.NamedTemporaryFile(dir=TRACKER.parent, suffix=".xlsx", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        book.save(path)
        check = load_workbook(path)
        if [c.value for c in check[name][end]] != values or TRACKER.read_bytes() != original:
            raise SystemExit("STOP: tracker verification failed or concurrent edit")
        os.replace(path, TRACKER)
        if load_workbook(TRACKER)[name].cell(end, 2).value != values[1]:
            raise SystemExit("STOP: tracker write failed")
    finally:
        path.unlink(missing_ok=True)


def add(db, book, job):
    if duplicate(book, job) or not job["company"] or not job["id"]:
        return
    url = urlsplit(job["url"])
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        return
    config = settings()
    if excluded(job["company"], config):
        return
    for data, in db.execute("SELECT data FROM leads UNION SELECT payload FROM alerts"):
        other = json.loads(data)
        if other["id"] == job["id"] and other["source"] == job["source"]:
            return
    key = "|".join(identity(job["company"], job["title"], job["location"]))
    db.execute("INSERT OR IGNORE INTO leads(key, data, found, priority) VALUES(?,?,?,?)",
               (key, json.dumps(job), local_time().isoformat(),
                int(job["company"].casefold() in {name.casefold() for name in config["priority_employers"]})))


def scan(db, book, *, queue_alerts=False):
    last = db.execute("SELECT max(stamp) FROM scans").fetchone()[0]
    if queue_alerts and last and time.time() - last < 780:
        print("Using the recent scan in the shared queue.")
        return {}, {}
    window = min(86400, max(3900, time.time() - (last or 0) + 900))
    cycle = db.execute("SELECT count(*) FROM scans").fetchone()[0]
    jobs, counts, errors = asyncio.run(discover(timedelta(seconds=window), cycle))
    db.execute("BEGIN IMMEDIATE")
    if queue_alerts and db.execute("SELECT max(stamp) FROM scans").fetchone()[0] != last:
        print("Another process already completed discovery.")
        return {}, {}
    book = workbook()
    added = 0
    for item in jobs:
        lead = dict(id=item.job_id, source=item.source, company=item.company,
                    source_label=item.source_label, work_mode=item.work_mode, remote=item.remote,
                    title=item.title, location=item.location, url=item.url,
                    yoe_min=item.yoe_min, yoe_max=item.yoe_max,
                    posted=item.posted_at.isoformat() if item.posted_at else None)
        before = db.total_changes
        add(db, book, lead)
        if db.total_changes > before:
            added += 1
            if queue_alerts:
                db.execute("INSERT INTO alerts(lead, payload) VALUES(last_insert_rowid(), ?)", (json.dumps(lead),))
    db.execute("INSERT INTO scans VALUES(?,?,?)", (time.time(), json.dumps(counts), json.dumps(errors)))
    print(json.dumps(dict(sources=counts, errors=errors, matches=len(jobs), added=added)))
    return counts, errors


def paused(book):
    filters = book["Filters"]
    if filters["A2"].value == "Pause submissions":
        return filters["B2"].value != "No"
    # Existing trackers may hold the same rule below the title and header rows.
    return any(str(key).strip().casefold() == "pause submissions" and value != "No"
               for key, value in filters.iter_rows(min_col=1, max_col=2, values_only=True))


def doctor(db, book):
    config = settings()
    print(f"Workspace: {BASE}")
    print(f"Mode: {config['mode']} | Paused: {paused(book)} | Resume: {'present' if RESUME.is_file() else 'missing'}")
    print(f"Discord: {'configured' if discord_channel() else 'disabled'}")
    print("Roles:", ", ".join(config["roles"]))
    print("Locations:", ", ".join(config["locations"]), "| Remote:", config["remote_country"])
    print("Discovery experience:", config["experience_min"], "to", config["experience_max"], "years")
    print(f"Tracker: {TRACKER}")
    print("Tracker rows:", {name: sum(1 for sheet, *_ in records(book) if sheet == name)
                            for name in ("Applied", "Review")})
    latest = db.execute("SELECT stamp,counts,errors FROM scans ORDER BY stamp DESC LIMIT 1").fetchone()
    if latest:
        stamp, counts, errors = latest
        print("Last scan:", datetime.fromtimestamp(stamp, ZoneInfo(config["timezone"])).isoformat())
        print("Source totals:", counts)
        print("Source errors:", errors)
    else:
        print("No scans yet.")
    for table in ("leads", "alerts"):
        print(table.capitalize() + ":", dict(db.execute(f"SELECT state,count(*) FROM {table} GROUP BY state")))
    for number, state in db.execute("SELECT rowid,state FROM leads WHERE state='reserved'"):
        print(f"Application {number} is {state}. Reconcile before submitting.")
    for number, in db.execute("SELECT lead FROM alerts WHERE state='sending'"):
        print(f"Alert {number} needs delivery verification.")
    if latest and time.time() - latest[0] > 1800:
        print("Last scan is over 30 minutes old. Check the local scheduler.")


def status(db, book):
    print("Profile", json.dumps(settings()))
    print("Filters", list(book["Filters"].values)[1:])
    print("Applied today", sum(str(row[0]) == local_time().strftime("%d %b %Y")
                               for name, row, _, _ in records(book) if name == "Applied"))
    print("Existing", [(name, row[1], row[2], jid) for name, row, jid, _ in records(book)])
    print("Pending", db.execute("SELECT count(*) FROM leads WHERE state='pending'").fetchone()[0])
    for number, data, found, state, notified in db.execute(
            "SELECT rowid,data,found,state,notified FROM leads WHERE state IN ('pending','reserved') "
            "ORDER BY state DESC, priority DESC,found DESC LIMIT 15"):
        print(json.dumps(dict(number=number, found=found, state=state, notified=notified, **json.loads(data))))


def process(db, book, args):
    data, state = db.execute("SELECT data,state FROM leads WHERE rowid=?", (args.number,)).fetchone()
    job = json.loads(data)
    if args.action == "sent":
        db.execute("UPDATE leads SET notified=1 WHERE rowid=?", (args.number,))
        db.execute("UPDATE alerts SET state='sent' WHERE lead=?", (args.number,))
        return
    if args.action == "resolve":
        if state != "reserved":
            raise SystemExit("Only reserved items can be reconciled")
        db.execute("UPDATE leads SET state='pending', reason=? WHERE rowid=?", (args.reason, args.number))
        print("Reservation released after verified non-submission")
        return
    if state != ("reserved" if args.action == "applied" else "pending"):
        raise SystemExit("STOP: already handled or uncertain submission")
    if duplicate(book, job):
        if state == "pending":
            db.execute("UPDATE leads SET state='duplicate' WHERE rowid=?", (args.number,))
            print("Already tracked, removed from queue")
            return
        raise SystemExit("STOP: already tracked")
    if args.action == "reserve":
        if settings()["mode"] != "apply" or paused(book):
            raise SystemExit("STOP: submissions disabled")
        if not RESUME.is_file() or not RESUME.stat().st_size:
            raise SystemExit("STOP: missing resume")
        if excluded(job["company"], settings()):
            raise SystemExit("STOP: excluded employer")
        if db.execute("SELECT 1 FROM leads WHERE state='reserved'").fetchone():
            raise SystemExit("STOP: reconcile outstanding submission")
        if not args.destination:
            raise SystemExit("STOP: official destination required")
        job.update(id=args.destination[0], url=args.destination[1])
        url = urlsplit(job["url"])
        if duplicate(book, job) or url.scheme != "https" or not url.hostname or url.username or url.password:
            raise SystemExit("STOP: duplicate or invalid destination")
        if re.search(r"(^|\.)(linkedin\.com|himalayas\.app|instahyre\.com|remoteok\.com|jobicy\.com|weworkremotely\.com)$", url.hostname):
            raise SystemExit("STOP: third-party destination")
        db.execute("UPDATE leads SET state='reserved', reason=?, data=? WHERE rowid=?", (args.reason, json.dumps(job), args.number))
        print("Reserved for one submission only")
        return
    day = local_time().strftime("%d %b %Y")
    if args.action == "review":
        save(book, "Review", [day, job["company"], job["title"], None, None, job["location"],
                              args.reason, job["url"], job["id"], args.research])
    if args.action == "applied":
        if args.confirmation:
            args.receipt = f"{local_time():%Y-%m-%d}_{args.number}_confirmation.txt"
            receipt = WORKSPACE / "04_Receipts" / args.receipt
            receipt.write_text(f"{local_time().isoformat()}\n{job['company']}\n{job['title']}\n{job['id']}\n{job['url']}\n{args.confirmation}\n")
        receipt = WORKSPACE / "04_Receipts" / args.receipt
        if not receipt.is_file() or not receipt.stat().st_size or receipt.parent != WORKSPACE / "04_Receipts":
            raise SystemExit("STOP: missing receipt")
        brief = WORKSPACE / "03_Research" / f"{day.replace(' ', '-')}_{args.number}.md"
        brief.write_text(f"# {job['company']} — {job['title']}\n\n{job['url']}\n\n{args.research}\n\n{args.pay}\n\n{args.reason}\n")
        save(book, "Applied", [day, job["company"], job["title"], args.pay, job["location"],
                              job["url"], args.reason, args.research, None, job["id"]])
    db.execute("UPDATE leads SET state=?, reason=? WHERE rowid=?", (args.action, args.reason, args.number))
    print("Recorded", args.action, args.number)


QUEUE = BASE / "jobs.sqlite"


def discord_channel():
    return settings()["discord_channel"].rsplit("/", 1)[-1]


def open_queue():
    db = sqlite3.connect(QUEUE, timeout=15)
    db.execute("CREATE TABLE IF NOT EXISTS scans(stamp REAL, counts TEXT, errors TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS leads(key TEXT UNIQUE, data TEXT, found TEXT, priority INTEGER, state TEXT DEFAULT 'pending', reason TEXT, notified INTEGER DEFAULT 0)")
    db.execute("""CREATE TABLE IF NOT EXISTS alerts(
        lead INTEGER PRIMARY KEY, payload TEXT NOT NULL, state TEXT DEFAULT 'pending',
        channel TEXT, message_id TEXT, started REAL)""")
    return db


def main():
    parser = argparse.ArgumentParser(
        description="Manage one local job search. Start with init, then edit profile.json.",
        epilog="Use doctor for a summary, status for the screening queue, and scan for discovery without Discord. "
               "For Discord use bot.py instead of scan. See WORKFLOW.md for application and recovery commands.")
    parser.add_argument("action", choices=["init", "scan", "status", "doctor", "add", "reserve", "review", "skip", "applied", "sent", "resolve"])
    parser.add_argument("number", type=int, nargs="?", help="lead number from status")
    parser.add_argument("--reason")
    parser.add_argument("--research")
    parser.add_argument("--pay")
    parser.add_argument("--receipt")
    parser.add_argument("--confirmation")
    parser.add_argument("--destination", nargs=2, metavar=("ID", "URL"))
    parser.add_argument("--job", type=json.loads)
    args = parser.parse_args()
    if args.action == "init":
        initialize()
        return
    if args.action in ("reserve", "skip", "review", "applied", "sent", "resolve") and not args.number:
        parser.error("Provide the lead number from status.")
    settings()
    if args.action == "add" and not (isinstance(args.job, dict) and all(
            isinstance(args.job.get(key), str) and args.job[key].strip()
            for key in ("id", "source", "title", "company", "location", "url"))):
        parser.error("Provide a job with id, source, title, company, location and url.")
    if args.action in ("review", "applied", "skip", "reserve", "resolve") and not args.reason:
        parser.error("reason required")
    if args.action in ("review", "applied") and not args.research:
        parser.error("research required")
    if args.action == "applied" and not (args.pay and (args.receipt or args.confirmation)):
        parser.error("pay and receipt required")
    if args.action == "applied" and args.receipt and Path(args.receipt).name != args.receipt:
        parser.error("Use the receipt filename only.")
    book = workbook()
    with closing(open_queue()) as db, db:
        if args.action == "doctor":
            doctor(db, book)
            return
        if args.action == "scan":
            scan(db, book)
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        book = workbook()
        if args.action == "add":
            add(db, book, args.job)
        elif args.action not in ("scan", "status"):
            if not db.execute("SELECT 1 FROM leads WHERE rowid=?", (args.number,)).fetchone():
                parser.error("Unknown lead number. Check status.")
            process(db, book, args)
        if args.action in ("scan", "status", "add"):
            status(db, book)


if __name__ == "__main__":
    main()
