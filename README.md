# Job Alert

Type the companies you want. Each day you get:

- the jobs they **posted today** that fit your role and experience, with the **Apply** link
- LinkedIn searches for **people at that company** to ask for a referral: alumni from your college, people in your role, and recruiters

Apply on day one, not three weeks later.

It runs on your own computer. You don't need an account or to install anything except Python.

## 0. Get this folder

On the GitHub page, click the green **Code** button, then **Download ZIP**, and unzip it. If you use git, you can also run `git clone` on the repository link instead.

**Shortcut:** if you use an AI coding assistant that runs on your computer, such as Claude Code or Codex, open this folder in it and say **"set this up for me"**. It asks you the questions in chat and does the rest. A chatbot in your browser can't do this, because it can't run anything on your computer.

## 1. Install Python (skip if you have it)

- **Windows:** download it from [python.org/downloads](https://www.python.org/downloads/). In the installer, **tick "Add python.exe to PATH"**.
- **Mac:** Python is usually already there. If not, download it from [python.org/downloads](https://www.python.org/downloads/).

## 2. Start it

- **Windows:** double-click **`Job Alert (Windows).bat`**
- **Mac:** double-click **`Job Alert (Mac).command`**. If your Mac blocks it ("unidentified developer" or "can't be opened"), open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**. On older macOS, right-click the file and choose **Open** instead. Or skip the file: open Terminal in this folder and type `python3 job_alert.py`.

The first time, it asks 7 quick questions:

1. What role do you want (software, data/ML, DevOps, QA, product, hardware)?
2. Your experience (internship, fresher, 1-3 years...)
3. Cities (just press Enter for anywhere in India)
4. Your college (used to find alumni)
5. Companies, e.g. `Google, Amazon, NVIDIA, JPMorgan, Swiggy`
6. Phone alerts (optional)
7. Check automatically every 30 minutes? (say yes)

Then your browser opens a page with today's jobs, each with an **Apply** button and **referral** buttons.

**After that:** double-click the same file any time to see today's jobs. If you said yes to question 7, your computer also checks every 30 minutes while it's on and pops up an alert when a new job appears.

## The dashboard

Run `python3 job_alert.py dashboard` (Windows: `python job_alert.py dashboard`), or click **Open your dashboard** on the alerts page. It opens in your browser and you can bookmark it. It has:

- **Job alerts:** every job found so far, with filters. Save the good ones, mark the rest as not relevant, and read the description without leaving the page. Press `J`/`K` to move, `S` to save, `X` for not relevant, `O` to open.
- **Applications:** each job you save or apply to, as a table or a board you can drag cards across. You can also add jobs you found elsewhere. Click one for notes, people, salary, interviews and history.
- **Interviews, Calendar and Follow-ups:** what's coming up and what's overdue. A follow-up is set 7 days after you mark a job as applied. Change that in Settings.
- **Analytics:** how many replies and interviews you're getting, and which companies have the most openings. Rates only appear once there are at least 10 to count. Openings are the jobs that matched your search in the last 30 days.
- **Companies and Settings:** change what's checked without using the terminal.

Everything is saved in `tracker.db` in the `.job-alert` folder, with a daily copy in `tracker.backup.db`. New checks never change what you've typed. The dashboard works only on the computer it runs on, so you can't open it on your phone. Its link holds a private key, so don't share it.

## Getting a referral

Each company has buttons that open LinkedIn searches:

- **Alumni from your college** who work there. These are your best bet.
- **People in your role**, **recruiters** and **anyone** at that company, in the job's own city
- **People you know** there: your own LinkedIn connections

When you find someone, click **Add person** on the job and paste their profile link. The **Company** box searches the companies you watch, and remembers any new one you type. The dashboard's **Referrals** page then keeps track of who to connect with, who has accepted, who you've asked and when to follow up. The script never reads LinkedIn or contacts anyone: you add people and send messages yourself.

Pick 2 or 3 people. Send a short connection note: who you are, the exact job link, and one line on why you fit. Do it the same day the job is posted.

## Which skills should I put on my resume?

Run `python3 job_alert.py skills` (Windows: `python job_alert.py skills`), or click **See the skills these jobs ask for** on the jobs page. The dashboard has the same ranking on its **Skills** page, where **Missing** shows the technical skills that aren't in your saved background. It lists the skills mentioned in jobs that match your role, experience and cities, most wanted first. Click a skill to see the jobs that ask for it, or pick one company.

It covers matching jobs from the last 30 days and is ranked again on the first check of each day. If a new skill shows up, climbs into the top 10 or becomes number 1, you get one alert for the day, and the page lists the changes under **New this week**. Only list skills you can talk about in an interview.

## A resume for each job (optional)

Click **Generate resume** under a job in `alerts.html` and Job Alert writes a one-page resume for it, as a PDF to send and a Word file to edit. It takes a minute or two. Nothing is written, or paid for, until you click. It never applies for you.

Every resume is checked before you see it. Claims your saved background doesn't support are removed, and skills no job or project backs up are left off (`resume` in the terminal lists them). If a rule is broken, such as a job with no numbers, the AI is asked to fix just those parts, up to twice, which adds to the cost. Small faults, such as filler words, are put right on your computer for free. Anything still wrong is listed under the resume as **Check before you send it**.

To write one again or delete it, use **Regenerate** and **Delete** on that job in the dashboard, or **Regenerate or delete** in `alerts.html`. Regenerating costs the same as a new resume, and you keep the current one until the new one is ready. Old and deleted resumes move to the `Deleted` folder inside `Job Alert Resumes`; empty it yourself when you like.

1. Get a key from [openrouter.ai](https://openrouter.ai/keys) and add some credit. Expect roughly $0.10 to $0.20 a resume with the default model.
2. Make a file called `.env` in this folder with this line: `OPENROUTER_API_KEY=your-key-here`. Don't share this file.
3. Run `python3 job_alert.py resume setup` and answer the questions about your work, projects, skills and education. You only do this once.
4. Run `python3 job_alert.py install`. This adds the buttons and starts a small helper that receives your clicks. Only this computer can reach it.

Resumes are saved in the `Job Alert Resumes` folder in your home folder, and linked from `alerts.html`.

- **Want one for every new job instead?** Add `"resume": {"auto": true}` to `config.json` in the `.job-alert` folder.
- **What gets sent:** your work history, projects, skills and the job description go to the AI model through OpenRouter. Your name, email, phone and links don't; they're added on your computer.
- **What gets checked:** numbers, tools and product names must appear in your own answers, or the line is thrown out. Wording can still overstate things, so read each resume before you send it.
- **Skills you don't have** are never added. They're listed next to the job instead.
- **Top skills:** when several of your skills fit a job equally well, the ones most jobs ask for are chosen first. A skill is never added just to match keywords.
- **Skills match:** each job shows how many of the skills it names are on your resume, and which aren't. Every company's software ranks resumes its own way, so there's no single "ATS score".

## Which companies work?

About 300 companies are built in, including Google, Amazon, NVIDIA, Salesforce, Adobe, Intel, JPMorgan, Oracle, PayPal, Visa, Cisco, Mastercard, Target, Stripe, Databricks, Swiggy, PhonePe, Razorpay, Meesho, CRED and Paytm. The full list is in `companies.json`.

For a company that isn't built in, type its name anyway. The script looks for its job board on its own and asks you to confirm. If it still can't find it, it asks you to paste one job link from the company's careers site. You only do that once.

Some companies, like Microsoft, Meta, Apple, Flipkart and Uber, run job sites this script can't read. For those you still get the careers-page link and the LinkedIn referral buttons.

## More commands (optional)

On a Mac, type `python3`. On Windows, type `python`. Run these from this folder:

| Command | What it does |
|---|---|
| `python3 job_alert.py dashboard` | Open the dashboard |
| `python3 job_alert.py search Akamai --exp fresher` | One-off search for any company |
| `python3 job_alert.py today --days 7` | Jobs from the past week instead of today |
| `python3 job_alert.py add Rubrik, Zscaler` | Watch more companies |
| `python3 job_alert.py find Zepto` | Look up a company that isn't built in |
| `python3 job_alert.py add Zepto --url <job link>` | Watch it using a job link from its careers site |
| `python3 job_alert.py remove Rubrik` | Stop watching a company |
| `python3 job_alert.py setup` | Change your role, experience, cities or college |
| `python3 job_alert.py setup --role 1 --exp fresher --loc india --college "NIT Trichy" --companies "Google, Amazon" --background yes` | All the setup answers in one line |
| `python3 job_alert.py resume` | What's saved for your resumes and what's missing |
| `python3 job_alert.py resume setup education` | Answer one part again (contact, experience, skills, education, projects, extras, preferences) |
| `python3 job_alert.py resume make "Oracle"` | Write a resume now for a job already found |
| `python3 job_alert.py uninstall` | Stop the background checks |
| `python3 job_alert.py test-notify` | Send yourself a test alert |

Use quotes or commas for names with spaces: `search "Goldman Sachs"`.

## Good to know

- Your settings and alerts are saved in a folder called `.job-alert` in your home folder. Every alert you've received is listed, with links, in `.job-alert/alerts.html`. Click **Job description** under a job to read it there. It's saved with the alert, so you can still read it if the company takes the job down.
- "Posted today" means roughly the last 24 hours. Some sites only give the date, so you may also see jobs from yesterday.
- **Workday** (used by NVIDIA, Walmart, Adobe and others) runs on several server groups (the `wd5` in `nvidia.wd5.myworkdayjobs.com`). Some of them often show scripts a security check that only a real browser can pass, so the script can't read those companies. Others, such as Salesforce and Walmart, usually work. When a group refuses, the background checks leave that group alone for 1 to 3 hours and carry on with the rest. If a company couldn't be read for a day, you get an alert, and `alerts.html` links to its careers page. Job alerts on the company's own site are the best option for those.
- The experience filter reads job titles and lines like "3+ years of experience". It isn't perfect, so if a job looks close, open it.
- On a Mac, if alerts don't pop up, allow notifications for **Script Editor** in System Settings > Notifications.

---

### For whoever shares this with students

- To add or fix a company, edit `companies.json`. Use `url` for a job-board link, `urls` for several job sites, or `careers` alone for a site that can't be read. `types` is `Product`, `Service`, `Startup` or more than one. The dashboard shows it and can filter by it.
- Every copy of the script downloads `companies.json` from this GitHub repository once a day (`DIRECTORY_URL` near the top of `job_alert.py`). So when you push a change to `companies.json`, students get it automatically, without downloading again.
- Supported job sites: Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Oracle Recruiting, Keka, SAP SuccessFactors (most sites), Amazon and Google. Darwinbox blocks scripts, so it can't be supported.
