import json
import sqlite3
import unittest
from unittest.mock import AsyncMock

import bot


class DiscordDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE leads(notified INTEGER DEFAULT 0)")
        self.db.execute("""CREATE TABLE alerts(lead INTEGER PRIMARY KEY, payload TEXT,
                        state TEXT DEFAULT 'pending', channel TEXT, message_id TEXT, started REAL)""")
        self.db.execute("INSERT INTO leads DEFAULT VALUES")
        self.lead = dict(source="linkedin", id="123", title="Senior Software Engineer",
                         company="Example", location="Bengaluru", yoe_min=4, yoe_max=6,
                         url="https://example.org/jobs/123?tracking=private")
        self.db.execute("INSERT INTO alerts(lead,payload) VALUES(1,?)", (json.dumps(self.lead),))
        self.db.commit()
        self.discord = AsyncMock()
        self.discord.channel = "42"
        self.discord.send.return_value = "101"

    async def test_delivery_is_verified_once(self):
        await bot.deliver(self.db, self.discord)
        await bot.deliver(self.db, self.discord)
        self.discord.send.assert_awaited_once()
        text = self.discord.send.await_args.args[0]
        self.assertIn("4-6 yrs", text)
        self.assertIn("Senior Software Engineer", text)
        self.assertNotIn("tracking", text)
        self.discord.verify.assert_awaited_once_with("101", text)
        self.assertEqual(self.db.execute("SELECT notified FROM leads").fetchone()[0], 1)

    async def test_disconnect_after_send_recovers_without_reposting(self):
        self.discord.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await bot.deliver(self.db, self.discord)
        self.discord.reconcile.return_value = "102"
        await bot.deliver(self.db, self.discord)
        self.discord.send.assert_awaited_once()
        self.assertEqual(self.db.execute("SELECT message_id FROM alerts").fetchone()[0], "102")

    async def test_readback_failure_does_not_resend(self):
        self.discord.verify.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await bot.deliver(self.db, self.discord)
        self.assertEqual(self.db.execute("SELECT notified FROM leads").fetchone()[0], 0)
        self.discord.verify.side_effect = None
        await bot.deliver(self.db, self.discord)
        self.discord.send.assert_awaited_once()
        self.assertEqual(self.db.execute("SELECT notified FROM leads").fetchone()[0], 1)
