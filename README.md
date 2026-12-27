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

## Set up Codex

Open this checkout as a Codex project. Sign in to Naukri and any supported employer sites in your own browser. Verify that Codex can use the signed-in browser. Run the first cycle manually in review mode. Use the following prompts in two local automations. Choose the intervals in the scheduler and use the same checkout for both.

**Every 15 minutes**

> Read WORKFLOW.md and follow the fast run using this project's virtual environment. Scan and screen the queue in this run. Respect private/profile.json and the workbook Filters. Process eligible leads under my authorized mode, then send optional private alerts. Report blockers and confirmed results.

**Daily at 9 AM local time**

> Read WORKFLOW.md and follow the daily run using this project's virtual environment. Search Naukri and catch up on pending leads. Use the same queue, reservation and tracker as the fast run. Respect private/profile.json and the workbook Filters. Report confirmed results, review items and blockers.

The Python commands do not install a scheduler or submit browser forms. Local automations depend on the computer, Codex and browser being available. Poll intervals are targets. A source may publish a job late or report an approximate timestamp.

## Enable applications and alerts

- **Automatic applications** — after checking review results, set `mode` to `apply` in your local profile and explicitly authorize Codex to submit eligible applications on your behalf. Read [the workflow](WORKFLOW.md) first. To pause submissions, switch back to `review` or set Filters cell B2 to `Yes`. Pause both automations to stop all activity.
- **Discord** — set `discord_channel` to the URL of your own private channel and sign in to Discord in the browser. Authorize Codex to post public job links there. An empty value disables delivery. The workflow uses the browser and needs no Discord token.
- **Interrupted application** — check `python jobs.py status` for a reservation. Verify the actual application history before resolving it. An outstanding reservation blocks further submissions. See [submission recovery](WORKFLOW.md#submission).

## Contributing

Fork the repository, make a branch and open a pull request. Use synthetic examples. Keep credentials, personal profiles, application history and screenshots in local storage. Check `git diff --cached` before committing. Run `python -m unittest discover -s tests` for the offline checks. Each person should keep a separate checkout and use one local queue per applicant.
