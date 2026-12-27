# Job search automation

A local job queue for Codex. It polls public job sources, deduplicates leads and tracks decisions in Excel. Codex handles eligibility checks and browser actions. Each applicant uses their own browser session, profile, résumé and tracker.

**Default mode is review.** You can run the scanner by itself. Automatic applications and Discord delivery require separate setup.

## Install

Use Git and Python 3.11 or newer. The example uses macOS or Linux. On Windows, activate the environment with `.venv\Scripts\Activate.ps1`.

```sh
git clone --recurse-submodules https://github.com/Chinmayadas2003/job-search-automation.git
cd job-search-automation
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python jobs.py init
```

If you already cloned the project without its dependency, run `git submodule update --init`. The scanner imports adapters from [discord-job-alert-bot](https://github.com/trunks699/discord-job-alert-bot) at the pinned commit. The upstream code stays in its own repository.

## Personalize your search

1. Edit `private/profile.json`. The example covers backend jobs in Bengaluru and remote roles open to India. Set your own titles, locations, experience range, exclusions, compensation target and timezone. Discovery uses broad title matches. Codex checks actual responsibilities and eligibility.
2. Edit `private/companies.json` to select employer boards. See the upstream [company board examples](https://github.com/trunks699/discord-job-alert-bot/blob/main/companies.json). The scanner also queries LinkedIn, Himalayas, Remote OK, Jobicy and We Work Remotely. Sources can return incomplete data or rate limits. A scan reports counts and errors.
3. For screening, put your résumé at `private/02_Resume/resume.pdf`. Add stricter rules to the Filters sheet of `private/01_Tracker/Applications.xlsx`. Close the workbook before a scheduled run.
4. Run `python jobs.py scan`, then `python jobs.py status`. Repeating `init` preserves the existing files. The SQLite queue, research, receipts and tracker stay in the ignored `private/` directory.

## Run the Discord bot

Use your own bot from the [Discord developer portal](https://discord.com/developers/applications). Install it in your server with the bot scope. Add only that bot to the private channel and grant View Channel, Send Messages and Read Message History there. No gateway or privileged intents are needed. In `private/profile.json`, set `discord_channel` to the channel URL.

Provide `DISCORD_BOT_TOKEN` from a local secret store to the bot process. For a one-time test in Bash, enter the token without echoing it or recording it in shell history.

```bash
read -rs -p 'Discord bot token: ' DISCORD_BOT_TOKEN
export DISCORD_BOT_TOKEN
python bot.py
unset DISCORD_BOT_TOKEN
```

Schedule the virtual environment's Python with the absolute path to `bot.py` every 15 minutes using a local service manager. Have the service inject the secret at runtime. Keep tokens out of command arguments, tracked files, schedules and logs. Use the same checkout as Codex. For a delivery retry without another scan, run `python bot.py --deliver-only` with the same secret environment.

The bot queues each new match and its original public card in one SQLite transaction. It posts all matching employers. Priority employers affect ordering only. Senior roles are discovery candidates, subject to the same résumé and eligibility checks. Discord failures leave the screening queue available. A successful delivery is verified by reading the message back. If a send was interrupted, the bot checks recent messages before recording delivery. An ambiguous send stays pending reconciliation. Inspect `alerts` in `private/jobs.sqlite` and check the private channel before retrying any ambiguous send.

## Set up Codex

Open this checkout as a Codex project. Sign in to Naukri and any supported employer sites in your own browser. Verify that Codex can use the signed-in browser. Run the first cycle manually in review mode. Use the following prompts in two local automations. Choose the intervals in the scheduler and use the same checkout for both.

**Every 15 minutes**

> Read WORKFLOW.md and follow the fast run using this project's virtual environment. Run python jobs.py status and screen the shared queue. The bot handles discovery and Discord delivery. Respect private/profile.json and the workbook Filters. Process eligible leads under my authorized mode. Report blockers and confirmed results.

**Daily at 9 AM local time**

> Read WORKFLOW.md and follow the daily run using this project's virtual environment. Search Naukri and catch up on pending leads. Use the same queue, reservation and tracker as the fast run. Respect private/profile.json and the workbook Filters. Report confirmed results, review items and blockers.

The Python commands do not install a scheduler or submit browser forms. Local automations depend on the computer, Codex and browser being available. Poll intervals are targets. A source may publish a job late or report an approximate timestamp.

## Enable applications and alerts

- **Automatic applications** — after checking review results, set `mode` to `apply` in your local profile and explicitly authorize Codex to submit eligible applications on your behalf. Read [the workflow](WORKFLOW.md) first. To pause submissions, switch back to `review` or set Filters cell B2 to `Yes`. Pause both automations to stop all activity.
- **Without Discord** — leave `discord_channel` blank and use `python jobs.py scan` as the first step of the fast Codex run instead of scheduling the bot.
- **Interrupted application** — check `python jobs.py status` for a reservation. Verify the actual application history before resolving it. An outstanding reservation blocks further submissions. See [submission recovery](WORKFLOW.md#submission).

## Contributing

Fork the repository, make a branch and open a pull request. Use synthetic examples. Keep credentials, personal profiles, application history and screenshots in local storage. Check `git diff --cached` before committing. Run `python -m unittest discover -s tests` for the offline checks. Each person should keep a separate checkout and use one local queue per applicant.
