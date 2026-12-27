"""Local settings and workbook creation for one applicant per checkout."""
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment
from openpyxl.worksheet.table import Table

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "private"
PROFILE = BASE / "profile.json"
TRACKER = BASE / "01_Tracker/Applications.xlsx"
RESUME = BASE / "02_Resume/resume.pdf"
HEADERS = {
    "Applied": ["Applied on", "Company", "Role", "Pay", "Location", "Job URL",
                "Confirmation", "Research focus", "My notes", "Job ID"],
    "Review": ["Found on", "Company", "Role", "Min pay", "Max pay", "Location",
               "Decision / reason", "Job URL", "Job ID", "Research focus"],
}


def settings():
    if not PROFILE.is_file():
        raise SystemExit("Run python jobs.py init first.")
    config = json.loads(PROFILE.read_text(encoding="utf-8"))
    if config["mode"] not in ("review", "apply"):
        raise SystemExit("Choose review or apply in private/profile.json.")
    if not (1 <= len(config["roles"]) <= 5 and 1 <= len(config["locations"]) <= 4):
        raise SystemExit("Set 1–5 roles and 1–4 locations.")
    if not 0 <= config["experience_min"] <= config["experience_max"]:
        raise SystemExit("Check the experience range.")
    if config["discord_channel"] and not re.fullmatch(
            r"https://discord\.com/channels/\d+/\d+", config["discord_channel"]):
        raise SystemExit("Use a private Discord channel URL or leave it blank.")
    ZoneInfo(config["timezone"])
    return config


def initialize():
    for folder in (TRACKER.parent, RESUME.parent, BASE / "03_Research", BASE / "04_Receipts"):
        folder.mkdir(parents=True, exist_ok=True)
    for name in ("profile.json", "companies.json"):
        destination = BASE / name
        if not destination.exists():
            template = ROOT / ("profile.example.json" if name == "profile.json" else name)
            destination.write_bytes(template.read_bytes())
    if not TRACKER.exists():
        book = Workbook()
        book.remove(book.active)
        for name, headers in HEADERS.items():
            sheet = book.create_sheet(name)
            sheet.append([name])
            sheet.append(["Count", "=COUNTA(B4:B10000)"])
            sheet.append(headers)
            sheet.add_table(Table(displayName=name + "Jobs", ref="A3:J3"))
            sheet.freeze_panes = "B4"
            for column in "ABCDEFGHIJ":
                sheet.column_dimensions[column].width = 26
            for cell in sheet[3]:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        filters = book.create_sheet("Filters")
        filters.append(["Additional restrictions", "Value"])
        filters.append(["Pause submissions", "No"])
        filters.append(["Additional rules", ""])
        book.save(TRACKER)
    print("Prepared private/. Edit profile.json and companies.json. Save your CV as 02_Resume/resume.pdf.")
