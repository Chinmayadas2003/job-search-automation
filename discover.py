"""Headless entry point for the upstream jobbot, using its source adapters and matching rules."""
import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from profile_config import BASE, ROOT, settings

if not (ROOT / "upstream/src/jobbot").is_dir():
    raise SystemExit("Run git submodule update --init before scanning.")
sys.path.insert(0, str(ROOT / "upstream/src"))
from jobbot.filters import matches
from jobbot.http import HttpClient
from jobbot.models import SearchQuery, REMOTE
from jobbot.service import JobService
from jobbot.sources import build_sources, load_companies


def excluded(company, config):
    return any(name.casefold() in company.casefold() for name in config["excluded_employers"] if name)


def eligible_lead(job, now, window, queries, config):
    url = urlsplit(job.url)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        return False
    if excluded(job.company, config):
        return False
    return any(matches(job, q, now=now, window=window) for q in queries)


async def discover(window):
    config = settings()
    criteria = (tuple(config["roles"]), config["experience_min"], config["experience_max"])
    local = SearchQuery(*criteria, tuple(config["locations"]))
    remote = SearchQuery(*criteria, (config["remote_country"],), (REMOTE,))
    queries = (local, remote)
    boards = load_companies(BASE / "companies.json")
    http = HttpClient(timeout=12)
    now = datetime.now(timezone.utc)
    jobs, errors, counts = {}, {}, {}

    async def fetch(source, label, query):
        try:
            results = await asyncio.wait_for(source.fetch(query, window), 100)
            counts[label] = len(results)
            for job in results:
                if eligible_lead(job, now, window, queries, config):
                    jobs.setdefault(job.uid, job)
        except Exception as exc:
            errors[label] = type(exc).__name__
            logging.warning("%s failed: %s", label, exc)

    tasks = []
    for name, entries in boards.items():
        if name.startswith("_"):
            continue
        for entry in entries:
            label = entry if isinstance(entry, str) else entry["label"]
            source = build_sources(http, [name], {name: [entry]})[0]
            tasks.append(fetch(source, label, local))
    linkedin = build_sources(http, ["linkedin"], {})
    for source in linkedin:
        for query in queries:
            tasks.append(fetch(source, source.name + "-" + query.locations[0], query))
    for source in build_sources(http, ["himalayas", "remoteok", "jobicy", "weworkremotely"], {}):
        tasks.append(fetch(source, source.name, remote))
    try:
        await asyncio.gather(*tasks)
        # Same bounded detail lookup as upstream, shared across location watches.
        service = JobService(linkedin)
        memo = {}
        budget = 25
        for query in queries:
            candidates = [job for job in jobs.values() if job.needs_detail
                          and job.uid not in memo and matches(job, query, now=now, window=window)]
            if not candidates or not budget:
                continue
            try:
                result = await asyncio.wait_for(
                    service.enrich(candidates, query, budget=budget, now=now, memo=memo), 45)
            except asyncio.TimeoutError:
                errors["linkedin-details"] = "TimeoutError"
                break
            budget -= min(budget, len(candidates))
            for job in result.accepted:
                jobs[job.uid] = job
            for job in result.rejected:
                jobs.pop(job.uid, None)
    finally:
        await http.close()
    return list(jobs.values()), counts, errors


if __name__ == "__main__":
    jobs, counts, errors = asyncio.run(discover(timedelta(days=1)))
    print(counts, errors)
    for job in jobs[:12]:
        print(job.uid, job.company, job.title, job.location)
