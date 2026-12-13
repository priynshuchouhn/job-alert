# Instructions for AI assistants

This folder is **Job Alert**, a Python script students run on their own computer. It shows jobs posted in the last 24 hours at the companies they pick, with apply links and LinkedIn searches for referrals. It needs Python 3.8+ and nothing else.

If the student asks you to set it up, install it, or "get it working", follow the steps below. Run commands from this folder. Don't change the code to do this.

## Which command to use

- Mac or Linux: `python3 job_alert.py ...`
- Windows: `py -3 job_alert.py ...`, or `python job_alert.py ...` if `py` isn't found

First check the version with `python3 --version` (Windows: `py -3 --version`). If Python is missing or older than 3.8, tell the student to install it from https://www.python.org/downloads/ and stop. On Windows, tell them to tick "Add python.exe to PATH" in the installer.

## Setup steps

1. **Ask the student these questions in one message.** Show the defaults.
   - Role: 1 Software engineering, 2 Data / ML / AI, 3 DevOps / Cloud / SRE / Security, 4 QA / Testing, 5 Product / Business / Analyst, 6 Hardware / VLSI / Embedded. They can pick several (e.g. `1,2`) or give their own keywords. Default: 1.
   - Experience: `intern`, `fresher` (0-1 year), `1-3`, `3-6`, `6+` or `any`. Default: fresher.
   - Cities, comma separated. `india` means anywhere in India; `anywhere` means no filter. Default: india.
   - College name. It's used only to build LinkedIn alumni searches. Optional.
   - Companies, comma separated.
   - Should it check every 30 minutes in the background and pop up alerts? Default: yes.

2. **Look up each company that might not be built in:**
   `python3 job_alert.py find "Company A, Company B"`
   - "built in": nothing to do.
   - "possible match": show the student the example jobs and ask whether it's the right company. Different companies often share a name. If they say yes, run the `add ... --url` command it prints.
   - "no job board found": ask the student for one job link from that company's careers site (open a job, click Apply, copy the address bar). Then run `python3 job_alert.py add "Company" --url "<link>"`. If they don't have one, skip it. They still get LinkedIn links for that company.

3. **Run setup in one line** with the built-in companies:
   ```
   python3 job_alert.py setup --role 1 --exp fresher --loc india --college "College Name" --companies "Google, Amazon, NVIDIA" --background yes
   ```
   This saves their answers and turns on the background checks if they said yes. It then prints today's jobs and opens them in the browser.

4. **Tell the student how to use it:**
   - To see today's jobs, double-click `Job Alert (Mac).command` or `Job Alert (Windows).bat`, or run `python3 job_alert.py`.
   - Every alert, with links, is saved in `~/.job-alert/alerts.html`.
   - To change their answers later, run `python3 job_alert.py setup` again.

## Useful commands

| Command | What it does |
|---|---|
| `python3 job_alert.py dashboard` | Open the dashboard: alerts, application tracker, interviews, follow-ups, analytics |
| `python3 job_alert.py today --days 7 --no-open` | Jobs from the past week, printed only |
| `python3 job_alert.py search "Company" --exp fresher --days 3` | One-off search, saves nothing |
| `python3 job_alert.py skills` | Skills the matching jobs ask for, ranked; opens `skills.html` |
| `python3 job_alert.py resume` | What's saved for resumes, and what's missing |
| `python3 job_alert.py resume setup [part]` | Ask the student about their background; answers are saved once |
| `python3 job_alert.py resume import file.json` | Save answers collected another way (same shape as `resume export`) |
| `python3 job_alert.py resume make "<title or link>"` | Write one resume now (costs money on OpenRouter) |
| `python3 job_alert.py companies` | Companies being watched |
| `python3 job_alert.py remove "Company"` | Stop watching a company |
| `python3 job_alert.py test-notify` | Send a test desktop alert |
| `python3 job_alert.py uninstall` | Turn off the background checks |

Settings and history live in `~/.job-alert/` (`config.json`, `state.json`, `log.txt`, and `skills.db`, a SQLite file with matching jobs, their skills and each day's ranking).

Resumes (`resume.py`) need `OPENROUTER_API_KEY` in a `.env` file in this folder, and at least contact, experience, skills and education. Answers are in `~/.job-alert/resume.db`. Run `install` after changing the key or the code, because the background checks use their own copy. Optional settings go under `"resume"` in `config.json`: `enabled`, `model`, `max_per_day`, and `auto` (write one for every new job; off by default, so nothing is spent until the student clicks **Generate resume** in `alerts.html`).

That button sends the click to a helper (`job_alert.py serve`) on 127.0.0.1. Its port and key are in `~/.job-alert/helper.json`. `install` starts it. If the button opens a page that can't be reached, run `install` again.

Every resume goes through `check` (claims the facts don't back up are removed) and `review` (numbers in each job, enough bullets for the current job, the job's language near the top, length, filler). Broken rules go back to the model up to `REWRITES` times, and any left are shown to the student. `tidy` first puts right what code can, for free (filler words, a lost "+" or "about", repeats, order). A repair asks only for the broken parts, with the same opening messages and the same answer format, because Claude's cache is lost if either changes. New rules belong there, not only in `RULES`: the model can ignore an instruction.

In the saved answers, a project's `facts` are what the student did and `metrics` are numbers about the whole product (users, orders). Keep them apart: resumes may use `metrics` only to describe where the work ran, and `resume.py` rejects wording that presents them as the student's result.

A project with `"hide_status": true` never has its launch status on a resume. `check` rejects wording that says it isn't launched, and wording that suggests it's live.

## The dashboard

- `tracker.py`: storage (`~/.job-alert/tracker.db`) and every rule for changing it. `jobs` is what the checks found. The other tables are the student's, and a check must never write to them.
- `dashboard/`: the pages. `ui.js` has the building blocks, `pages.js` draws each page, `app.js` handles clicks and saving. No framework or build step. Put text into pages only through the `html` template, which escapes it.
- `job_alert.py`: `sync_tracker` copies new alerts in, and the helper serves the pages and `/api/`. The dashboard's address holds the helper's key, so don't post or share it.
- The Skills page gets its data from `skills_data` (`/api/skills`): the ranking in `skills.db`, compared with the student's saved background. It only reads.
- `install` copies all of this to `~/.job-alert/app/`. Run it again after changing the code.

## Don'ts

- Don't delete or edit `tracker.db` by hand, and don't add, change or remove the student's applications without asking.

- Don't put anything in the resume answers that the student hasn't confirmed, and don't loosen the checks in `resume.py` that drop unsupported claims.
- Don't click **Generate resume** or **Regenerate**, or run `resume make` for the student without asking: each one costs them money. Don't remove the helper's key, Host or Origin checks, or let it listen on anything but 127.0.0.1.
- Don't ask for the OpenRouter key in chat, print it, or commit `.env`. This repository may be public, so never add the student's details to it either.

- Don't scrape LinkedIn or collect people's details. The script only builds LinkedIn search links that the student opens while signed in. `contacts` in `tracker.db` holds only people the student typed in. `saved_companies` there holds company names typed in for them, and isn't the watch list. Don't fill it from LinkedIn, and don't add automatic messages.
- Don't lower `WORKDAY_GAP` or set checks more often than every 30 minutes. Keep the load on careers sites low.
- Don't try to get past Darwinbox's security check (it answers scripts with "you have been blocked"), and don't read `/services/` on SuccessFactors sites: their robots.txt rules it out. That's why Wipro and HCLTech are links only.
- Don't edit `companies.json` unless the student asks. Use `add --url` for their own companies.
- If a company says "Workday's security check is refusing this script", nothing is wrong with the setup, and checking less often probably won't help. It depends on the Workday server group (`wd1`, `wd5`...). The background checks pause that group for 1 to 3 hours, then retry. Companies that couldn't be read for a day are listed at the top of `alerts.html`. Suggest job alerts on the company's own careers site.
