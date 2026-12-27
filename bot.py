"""One discovery and Discord delivery pass. Run every 15 minutes with a local scheduler."""
import argparse
import asyncio
import hashlib
import json
import os
import re
import time
from contextlib import closing
from datetime import datetime
from urllib.parse import urlsplit

import aiohttp

import jobs
from jobbot.formatting import job_embed
from jobbot.models import Job

API = "https://discord.com/api/v10"


def card(lead):
    def clean(value):
        return re.sub(r"[\s\x00-\x1f]+", " ", value).strip().replace("@", "＠")[:180]

    url = urlsplit(lead["url"])
    # Preserve only public job identifiers on boards that need a query string.
    query = ""
    if url.hostname.endswith("greenhouse.io"):
        match = re.search(r"(?:^|&)gh_jid=(\d+)(?:&|$)", url.query)
        if match:
            query = "gh_jid=" + match[1]
    link = url._replace(query=query, fragment="").geturl()
    if len(link) > 900 or any(c in link for c in "<>\r\n"):
        raise ValueError("Invalid public link")
    job = Job(source=lead["source"], source_label=lead.get("source_label", lead["source"]),
              job_id=lead["id"], title=clean(lead["title"]), company=clean(lead["company"]),
              location=clean(lead["location"]), url=link,
              posted_at=datetime.fromisoformat(lead["posted"]) if lead.get("posted") else None,
              yoe_min=lead.get("yoe_min"), yoe_max=lead.get("yoe_max"),
              work_mode=lead.get("work_mode"), remote=lead.get("remote"))
    # Keep the original card layout but allow text-only channels without Embed Links.
    embed = job_embed(job)
    return f"**{embed.title}**\n{embed.description}\n<{embed.url}>\n{embed.footer.text}"


class DiscordRejected(RuntimeError):
    """Discord explicitly rejected the request before posting a message."""


class Discord:
    def __init__(self, session, channel):
        self.session = session
        self.channel = channel
        self.path = f"channels/{channel}"
        self.author = None

    async def request(self, method, path, payload=None):
        for attempt in range(3):
            async with self.session.request(method, API + "/" + path, json=payload,
                                            allow_redirects=False) as response:
                if response.status == 429 and attempt < 2:
                    delay = float((await response.json())["retry_after"])
                    if delay <= 30:
                        await asyncio.sleep(delay)
                        continue
                if response.status != 200:
                    if 400 <= response.status < 500:
                        raise DiscordRejected(f"Discord {method} returned HTTP {response.status}")
                    raise RuntimeError(f"Discord {method} returned HTTP {response.status}")
                return await response.json()

    async def check(self):
        user = await self.request("GET", "users/@me")
        channel = await self.request("GET", self.path)
        if not user.get("bot") or channel["id"] != self.channel or channel["type"] != 0:
            raise RuntimeError("Expected a bot and a server text channel")
        self.author = user["id"]
        print("Connected to", channel["name"])

    def matches(self, message, text):
        return (message.get("channel_id") == self.channel
                and message.get("author", {}).get("id") == self.author
                and message.get("content") == text)

    async def send(self, text, nonce):
        payload = {"content": text, "allowed_mentions": {"parse": []},
                   "nonce": nonce, "enforce_nonce": True}
        message = await self.request("POST", self.path + "/messages", payload)
        return message["id"]

    async def verify(self, message_id, text):
        message = await self.request("GET", self.path + "/messages/" + message_id)
        if not self.matches(message, text):
            raise RuntimeError("Discord read-back mismatch")

    async def reconcile(self, text):
        messages = await self.request("GET", self.path + "/messages?limit=100")
        return next((m["id"] for m in messages if self.matches(m, text)), None)


async def deliver(db, discord):
    await discord.check()
    rows = db.execute("""SELECT a.lead, a.payload, a.state, a.message_id, a.channel
        FROM alerts a JOIN leads l ON l.rowid=a.lead
        WHERE l.notified=0 AND a.state!='sent' ORDER BY a.lead""").fetchall()
    sent = 0
    for number, payload, state, message_id, channel in rows:
        text = card(json.loads(payload))
        if channel and channel != discord.channel:
            raise RuntimeError("Alert was started in a different channel")
        if state == "pending":
            with db:
                reserved = db.execute("""UPDATE alerts SET state='sending', channel=?, started=?
                    WHERE lead=? AND state='pending'""", (discord.channel, time.time(), number))
            if not reserved.rowcount:
                continue
            nonce = hashlib.sha256((discord.channel + text).encode()).hexdigest()[:24]
            try:
                message_id = await discord.send(text, nonce)
            except DiscordRejected:
                with db:
                    db.execute("UPDATE alerts SET state='pending', channel=NULL WHERE lead=?", (number,))
                raise
            with db:
                db.execute("UPDATE alerts SET message_id=? WHERE lead=?", (message_id, number))
        elif not message_id:
            message_id = await discord.reconcile(text)
            if not message_id:
                print(f"Alert {number} needs reconciliation. No automatic resend.")
                continue
        await discord.verify(message_id, text)
        with db:
            db.execute("UPDATE alerts SET state='sent', message_id=? WHERE lead=?", (message_id, number))
            db.execute("UPDATE leads SET notified=1 WHERE rowid=?", (number,))
        print(f"Verified alert {number}: {message_id}")
        sent += 1
    print(f"Verified {sent} new alerts")


async def publish(db, channel):
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set DISCORD_BOT_TOKEN in the local process environment.")
    headers = {"Authorization": "Bot " + token,
               "User-Agent": "DiscordBot (https://github.com/Chinmayadas2003/job-search-automation, 1.0)"}
    async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as session:
        await deliver(db, Discord(session, channel))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deliver-only", action="store_true", help="Retry pending delivery without scanning")
    args = parser.parse_args()
    channel = jobs.discord_channel()
    if not channel or not channel.isdigit():
        raise SystemExit("Configure your private Discord channel first.")
    with closing(jobs.open_queue()) as db:
        if not args.deliver_only:
            with db:
                jobs.scan(db, jobs.workbook(), queue_alerts=True)
        try:
            asyncio.run(publish(db, channel))
        except (aiohttp.ClientError, TimeoutError, RuntimeError) as exc:
            raise SystemExit(f"Delivery incomplete: {type(exc).__name__} {exc if isinstance(exc, RuntimeError) else ''}") from None


if __name__ == "__main__":
    main()
