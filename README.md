# Job search automation

Get new job listings in a private Discord channel, let Codex check them against your résumé, and keep a record of each decision in Excel. You can also use the scanner on its own.

**Start in review mode.** Automatic applications require your explicit authorization, a signed-in browser and an opt-in setting. A Discord alert means a listing matched your search. Codex still checks the full requirements and pay before applying.

[Quick start](#install) · [Search settings](#personalize-your-search) · [Discord](#run-the-discord-bot) · [Codex](#set-up-codex) · [Troubleshooting](#troubleshooting) · [Contributing](#contributing)

## Origin and credits

The idea came from [u/triggered-detonator’s post on r/LeetcodeDesi](https://www.reddit.com/r/LeetcodeDesi/comments/1yf1zjw/got_laid_off_learned_that_applying_fast_matters/) about finding openings early. The author linked the original [trunks699/discord-job-alert-bot](https://github.com/trunks699/discord-job-alert-bot). We use it directly as the `upstream/` Git submodule, pinned to [f8b1ce2](https://github.com/trunks699/discord-job-alert-bot/commit/f8b1ce2724a5d1316d6bfd1a9314850cdde439e0).

The original project provides the public source adapters, matching rules, experience extraction, HTTP retry behavior and job-card formatting. It also offers its own Discord slash commands, email delivery and Postgres-backed watches. For those features, see the [original setup guide](https://github.com/trunks699/discord-job-alert-bot#setup).

## What this project adds

| Component | What it does |
| --- | --- |
| [Discovery](discover.py) | Searches local and remote roles, rotates search terms across provider request limits and uses up to 25 LinkedIn detail lookups per scan. Senior roles can appear in discovery. |
| [Discord bot](bot.py) | Runs one pass per invocation. Posts title, employer, location, available experience, posting time, source and link. Checks delivery by reading the message back. |
| [Shared queue](jobs.py) | Stores leads and their original alert payloads together in SQLite. Checks for repeats across sources, the queue and the workbook. Keeps delivery separate from application decisions. |
| [Codex workflow](WORKFLOW.md) | Screens the queue, checks compensation and eligibility, and handles direct Naukri or verified employer applications when authorized. A daily search catches additional Naukri listings. |
| [Local profile and tracker](profile_config.py) | Creates a private workbook, stores review decisions and confirmed submissions, and keeps research and receipts alongside the résumé. |

**One applicant, one checkout.** The bot writes leads first. Codex can screen them even if Discord is unavailable. A reservation blocks overlapping submissions until the result is confirmed or reconciled.

## Install

Use Git and Python 3.11 or newer. The example uses macOS or Linux. On Windows, activate the environment with `.venv\Scripts\Activate.ps1`.

```sh
git clone --recurse-submodules https://github.com/Chinmayadas2003/job-search-automation.git
cd job-search-automation
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python jobs.py init
python jobs.py doctor
```

If you already cloned the project, run `git submodule update --init`. The first `doctor` report should show review mode, an empty tracker and no scans yet. A résumé and Discord token are optional for discovery.

## Personalize your search

1. Edit `private/profile.json`. The example covers backend jobs in Bengaluru and remote roles open to India. Set your own titles, locations, experience range, exclusions, compensation target and timezone. Discovery uses broad title matches. Codex checks actual responsibilities and eligibility.
2. Edit `private/companies.json` to choose which employers to follow directly.
3. For screening, put your résumé at `private/02_Resume/resume.pdf`. Add stricter rules to the Filters sheet of `private/01_Tracker/Applications.xlsx`. Close the workbook before a scheduled run.
4. Choose one discovery method. For a search without Discord, run `python jobs.py scan`. For job alerts, start with `python bot.py` as described below. Both use the same queue. Run `python jobs.py status` to inspect it.

### Search settings

The [example profile](profile.example.json) is copied once. Edit your own `private/profile.json` after initialization.

| Setting | How to use it |
| --- | --- |
| `roles`, `locations`, `remote_country` | Use up to five titles and four locations. Remote eligibility is checked against the country where you can work. |
| `experience_min`, `experience_max` | Discovery range in years. Use your actual experience for screening and forms. |
| `excluded_employers`, `excluded_titles` | Exclude company names or title phrases. Examples include a current employer or “intern”. |
| `priority_employers` | Bring selected companies to the front of the queue. Other matching companies still generate alerts. |
| `employment`, `target_compensation`, `daily_target` | Screening preferences for Codex. The daily count is a planning target, and the compensation field is free text. |
| `timezone`, `mode`, `discord_channel` | Set an IANA timezone, choose `review` or `apply`, and optionally supply a private Discord channel URL. |

The default scanner covers LinkedIn, Himalayas, Remote OK, Jobicy and We Work Remotely. Add employer boards in `private/companies.json` using Ashby, Greenhouse, Lever or SmartRecruiters identifiers, or Workday career URLs. See the [upstream examples](https://github.com/trunks699/discord-job-alert-bot/blob/main/companies.json). Naukri is searched separately by Codex.

## Run the Discord bot

Use your own bot from the [Discord developer portal](https://discord.com/developers/applications). Install it in your server with the bot scope. Add only that bot to the private channel and grant View Channel, Send Messages and Read Message History there. No gateway or privileged intents are needed. In `private/profile.json`, set `discord_channel` to the channel URL.

Provide `DISCORD_BOT_TOKEN` from a local secret store to the bot process. For a one-time test in Bash, enter the token without echoing it or recording it in shell history. The subshell limits the token to this run.

```bash
(
  read -rs -p 'Discord bot token: ' DISCORD_BOT_TOKEN
  export DISCORD_BOT_TOKEN
  python bot.py
)
```

Schedule the virtual environment's Python with the absolute path to `bot.py` every 15 minutes using a local service manager. Have the service inject the secret at runtime. Keep tokens out of command arguments, tracked files, schedules and logs. Use the same checkout as Codex. For a delivery retry without another scan, run `python bot.py --deliver-only` with the same secret environment.

Expect a connection message and a count of verified alerts. Zero can mean the scan found no new matches. A standalone `jobs.py scan` queues leads for screening only. Start with the bot if you want alerts for your first scan.

## Set up Codex

Open this checkout as a Codex project. Sign in to Naukri and any supported employer sites in your own browser. Verify that Codex can use the signed-in browser. Run the first cycle manually in review mode. Use the following prompts in two local automations. Choose the intervals in the scheduler and use the same checkout for both.

**Every 15 minutes**

> Read WORKFLOW.md and follow the fast run using this project's virtual environment. Run python jobs.py status and screen the shared queue. The bot handles discovery and Discord delivery. Respect private/profile.json and the workbook Filters. Process eligible leads under my authorized mode. Report blockers and confirmed results.

**Daily at 9 AM local time**

> Read WORKFLOW.md and follow the daily run using this project's virtual environment. Search Naukri and catch up on pending leads. Use the same queue, reservation and tracker as the fast run. Respect private/profile.json and the workbook Filters. Report confirmed results, review items and blockers.

The Python commands do not install a scheduler or submit browser forms. Local automations depend on the computer, Codex and browser being available. Poll intervals are targets. A source may publish a job late or report an approximate timestamp.

## Control applications and alerts

- **Automatic applications** — after checking review results, set `mode` to `apply` in your local profile and explicitly authorize Codex to submit eligible applications on your behalf. Read [the workflow](WORKFLOW.md) first. To pause submissions, switch back to `review` or set the generated workbook’s Filters cell B2 to `Yes`. To stop all activity, pause both Codex automations and the bot’s local scheduler.
- **Without Discord** — leave `discord_channel` blank and use `python jobs.py scan` as the first step of the fast Codex run instead of scheduling the bot.
- **Interrupted application** — check `python jobs.py status` for a reservation. Verify the actual application history before resolving it. An outstanding reservation blocks further submissions. See [submission recovery](WORKFLOW.md#submission).

For example, a senior backend opening can match a discovery range of 1–6 years and appear in Discord. If the employer requires five years and you have two, Codex records the mismatch and skips the application. If the job fits but pay is unclear, Codex records the evidence and reason in Review. A confirmed application gets an Applied row, research brief and receipt.

## Troubleshooting

Start with `python jobs.py doctor` for the active settings, last scan time, source errors, tracker counts and outstanding reservations. Use `python jobs.py status` for the detailed queue and the next 15 leads.

| Symptom | What to check |
| --- | --- |
| No new alerts | Compare scan counts with the queue. A recent scan may be reused for 13 minutes. Check the title range, employer exclusions and source errors. |
| Discord returns 401 or 403 | Check the token environment variable, server membership and the bot’s permissions in the selected channel. |
| Delivery interrupted | Run `python bot.py --deliver-only`. With a saved message ID the bot verifies that message. Otherwise it searches the 100 most recent messages. An unresolved send stays marked `sending` for manual reconciliation. |
| No applications | Confirm the résumé exists, Codex can access the browser and the profile permits submissions. Review mode records candidates for your decision. |
| Tracker write failed | Close Excel, check the workbook path and table structure, then reconcile any outstanding application before continuing. |
| Scan is stale | Check the local scheduler, computer sleep and network access. The bot runs once per invocation. |

### Local files and recovery

The default `private/` folder is ignored by Git. Repeating `init` preserves existing files. Back up the queue and workbook together before moving a setup.

| File | Contents |
| --- | --- |
| `jobs.sqlite` | Scan summaries, lead decisions, submission reservations and Discord delivery IDs. |
| `01_Tracker/Applications.xlsx` | Applied, Review and Filters sheets. |
| `02_Resume/resume.pdf` | Your current résumé. |
| `03_Research/` and `04_Receipts/` | Role research and confirmation evidence. |

For an existing setup, `JOB_SEARCH_HOME` selects the directory containing the profile, company list and queue. `JOB_SEARCH_WORKSPACE` can point to a separate directory containing the numbered folders. `JOB_SEARCH_RESUME` selects the filename under `02_Resume/`. Use the same paths for both processes.

## Contributing

Fork the repository, make a branch and open a pull request. Use synthetic examples. Keep credentials, personal profiles, application history and screenshots in local storage. Check `git diff --cached` before committing. Run `python -m unittest discover -s tests` for the offline checks. Each person should keep a separate checkout and use one local queue per applicant.
