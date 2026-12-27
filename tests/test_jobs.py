import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jobs
import profile_config


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.profile = base / "profile.json"
        for module in (jobs, profile_config):
            overrides = dict(BASE=base, WORKSPACE=base, TRACKER=base / "01_Tracker/Applications.xlsx",
                             RESUME=base / "02_Resume/resume.pdf")
            if module is profile_config:
                overrides["PROFILE"] = self.profile
            else:
                overrides["QUEUE"] = base / "jobs.sqlite"
            change = patch.multiple(module, **overrides)
            change.start()
            self.addCleanup(change.stop)
        jobs.initialize()
        self.db = sqlite3.connect(base / "jobs.sqlite")
        self.addCleanup(self.db.close)
        self.run_command("status")
        self.job = dict(id="example", source="linkedin", company="Example",
                        title="Backend Engineer", location="Bangalore",
                        url="https://example.org/jobs/1")
        self.run_command("add", "--job", json.dumps(self.job))

    def run_command(self, *args):
        with patch("sys.argv", ["jobs.py", *args]), patch("builtins.print"):
            jobs.main()

    def test_review_default_and_deduplication(self):
        self.run_command("add", "--job", json.dumps(self.job))
        with self.assertRaisesRegex(SystemExit, "disabled"):
            self.run_command("reserve", "1", "--destination", "1", self.job["url"], "--reason", "example")
        self.run_command("review", "1", "--reason", "Unverified pay", "--research", "Example")
        self.assertEqual(jobs.workbook()["Review"]["I4"].value, "example")
        self.assertEqual(self.db.execute("SELECT count(*) FROM leads").fetchone()[0], 1)

    def test_pause_and_diagnostics(self):
        config = profile_config.settings()
        config["mode"] = "apply"
        self.profile.write_text(json.dumps(config))
        jobs.RESUME.write_bytes(b"fixture")
        book = jobs.workbook()
        book["Filters"]["B2"] = "Yes"
        book.save(jobs.TRACKER)
        with self.assertRaisesRegex(SystemExit, "disabled"):
            self.run_command("reserve", "1", "--destination", "1", self.job["url"], "--reason", "example")
        self.run_command("doctor")
        self.assertEqual(self.db.execute("SELECT state FROM leads").fetchone()[0], "pending")

    def test_reservation_and_receipt(self):
        config = profile_config.settings()
        config["mode"] = "apply"
        self.profile.write_text(json.dumps(config))
        jobs.RESUME.write_bytes(b"fixture")
        self.run_command("add", "--job", json.dumps(dict(self.job, id="two", company="Other",
                                                         url="https://example.org/jobs/2")))
        self.run_command("reserve", "1", "--destination", "official", self.job["url"], "--reason", "test")
        with self.assertRaisesRegex(SystemExit, "outstanding"):
            self.run_command("reserve", "2", "--destination", "two", "https://example.org/jobs/2", "--reason", "test")
        self.run_command("applied", "1", "--confirmation", "Test confirmation", "--pay", "Test pay",
                         "--research", "Test", "--reason", "Confirmed")
        self.assertEqual(jobs.workbook()["Applied"]["J4"].value, "official")
        self.assertEqual(len(list((jobs.BASE / "04_Receipts").glob("*.txt"))), 1)
