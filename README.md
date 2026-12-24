# Beyond Bangla: a free news aggregator website

This project collects headlines from Bangladeshi news outlets. It groups reports about the same event. It ranks events by how many outlets covered them. It publishes a fast static website twice an hour.

It costs nothing to run. It needs no server, no database and no paid AI.

## What the site shows

- **Lead story**: one big banner at the top for the story the most outlets reported this hour (or today, if the hour is quiet). It has a photo, the headline, a short summary and, in small type, how many outlets reported it.
- **Trending now**: a leaderboard of the stories the most outlets are reporting. One tab for the last hour, one for today. The number on the right of each row is how many outlets reported the story. A second box lists the outlets that published the most headlines today. The "New" tag marks a story that started inside the window.
- **Top stories**: events covered by 2 or more outlets in the last 24 hours. The most widely reported come first.
- **Latest**: every headline group, newest first.
- Story page: click any row to open that story's own page on this site (story/<id>.html). It has a short summary on top and, below it, a link to every outlet's report. Those links open the outlet's own page in a new tab. The summary is the publisher's own line from its feed or share tag, with credit. When no outlet gives one, the page says how many outlets reported it. Links to outlets read through Google News go through news.google.com, which forwards to the outlet. Story pages exist for the stories on the home page and in the archive.
Each list shows 8 rows at first. A "Show more" button opens the rest (`initial_rows` in `config.json`). Rows show the headline, the time and the number. They do not list outlet names.
- **Archive**: one page per day with that day's most widely reported events. It grows by itself.
- **About** page, `rss.xml`, `sitemap.xml`, `robots.txt` and search/language filters.

It shows headlines and links to the original reports. For the lead story only, it also shows one photo and a short summary taken from the publisher (their feed, or the share tags on their story page), with a photo credit. The photo is linked from the publisher's site, not stored here. It does not copy article text.

## How it works

1. A GitHub Action wakes up twice an hour.
2. It reads the RSS feeds listed in `feeds.json`.
3. It groups similar headlines (plain word matching, no AI).
4. It builds the HTML pages and publishes them on GitHub Pages.
5. It saves its memory on a branch called `data`. That branch is replaced by one fresh commit each time, so the repository never grows.

## Put it online (about 20 minutes)

You do these steps. I cannot log in to your accounts.

1. Make a free account at github.com. Turn on two-step login.
2. Click **New repository**. Name it, for example, `news-desk`. Choose **Public**. (GitHub Pages is free for public repositories. Public also means free Actions minutes.)
3. Upload every file and folder from this project into the new repository. The easiest way is **Add file > Upload files**. Drag in the contents of the folder. Include the hidden `.github` folder. If your computer hides it, use GitHub Desktop or the command line instead.
4. Go to **Settings > Pages**. Under **Source**, choose **GitHub Actions**.
5. Go to the **Actions** tab. If it asks, enable workflows.
6. Open the workflow named **build-and-deploy**. Click **Run workflow**.
7. Wait 2 to 3 minutes. Open the finished run. The summary shows a **Feed health** table.
8. Your site is now live at `https://YOUR-USERNAME.github.io/news-desk/`.
9. Open `config.json`. Put that address in `site_url`. Save. This fixes the sitemap and the canonical links.

After that, the site updates by itself twice an hour.

## The feeds: what works and what does not

Many Bangladeshi outlets sit behind **Cloudflare**. It shows GitHub's servers a "prove you are human" page (HTTP 403). A feed address can be perfect and still fail. Changing headers does not help, and we do not try to get around the check.

So `feeds.json` has two kinds of entries:

- **Direct feeds.** The outlet's own RSS. Used wherever GitHub's servers can read it.
- **Google News feeds** (`"gnews": true`). A Google News search for one outlet's site, such as `site:jugantor.com`. Google can be read from GitHub. The link goes through Google and lands on the outlet's own page. The build reads about half of them in each run, one at a time, 3 seconds apart. The other half is read in the next run, so every outlet is refreshed about once an hour. If Google asks it to slow down, it waits, tries once more, then stops for that run. Settings: `google_per_run`, `google_delay_seconds`, `google_slot_minutes` in `config.json`.
- Titles that are page names, not headlines ("e-paper", "Page 3", a date bulletin), are dropped.
- Sixteen outlets are switched off because Google News returned nothing for them in the last test: Janakantha, Amar Desh, Bhorer Kagoj, Somoy TV, Maasranga, Gazi TV, Boishakhi, BanglaVision, Jaijaidin, Daily Sangram, TBS Bangla, VOA Bangla, The Independent, The Business Post, Daily Bangladesh English, Dhaka Courier. Their own sites block GitHub or have no feed. Set `"enabled": true` in `feeds.json` to try one again.

Other feed options:

- `"shift_hours": -6` fixes a feed that labels Dhaka time as UTC.
- E-paper index pages are dropped automatically.
- Set `"enabled": false` to skip a feed.

### Check feeds from GitHub's own servers

The workflow **probe-feeds** tests many outlets and writes a report to its run summary. It shows, for each outlet, the status, why it failed, how fresh the newest item is, and a sample title. It also reads robots.txt. It runs when `scripts/probe_feeds.py` changes, or by hand: Actions, probe-feeds, Run workflow. Edit the `OUTLETS` list in that file to test new outlets.

## Change the name and look

- Name, tagline, time zone, thresholds: `config.json`.
- Colours and layout: `static/style.css`.
- Wording of the menus: `aggregator/render.py`, near the top.
- Set `"ui_lang": "en"` for English menus.

## Add your own domain later

A domain name is the one thing that is **not free**. A `.com` costs a few dollars a year. A `.bd` domain has its own price and rules. Until you buy one, use the free `github.io` address above.

When you have a domain:

1. In your repository go to **Settings > Pages > Custom domain**. Type the domain. Save.
2. At your domain seller, add DNS records.
   - For `www.yourdomain.com`: a CNAME record pointing to `YOUR-USERNAME.github.io`.
   - For `yourdomain.com` (no www): four A records pointing to `185.199.108.153`, `185.199.109.153`, `185.199.110.153` and `185.199.111.153`.
3. Wait for the green check in Settings > Pages. Then tick **Enforce HTTPS**. The HTTPS certificate is free.
4. Change `site_url` in `config.json` to the new address.

You do not need a CNAME file when you publish with a GitHub Actions workflow, as this project does.

## Keep it free

- Keep the repository **public**.
- Do not add paid services.
- GitHub may switch off scheduled workflows in a public repository after 60 days with no activity. This project pushes to the `data` branch twice an hour, which should count. Check the Actions tab once a month. If the schedule stopped, click **Run workflow** once.
- If the site ever shows no stories, open the latest Actions run and read the Feed health table.

## Test it on your own computer

You need Python 3.9 or newer. Nothing else to install.

```
python -m unittest discover -s tests -t . -p "test_*.py"
python -m aggregator.build --fixtures tests/fixtures --feeds tests/feeds.test.json --now 2026-12-24T09:00:00Z
```

Then open `site/index.html` in a browser.

To run against the real feeds, use `python -m aggregator.build`.

## Be fair to the outlets

- Each outlet's website has terms of use. Read them. Some forbid automated reading or reuse of headlines.
- The bot sends a clear name in its requests. It reads each feed about once an hour.
- Photos appear only in the lead banner, are linked from the publisher (never stored), and carry a credit. Story pages show a short summary, with credit, and no photo. At most 8 outlet pages are read per run for summaries (story_fetch_per_run in config.json). Do not add more photos or any full text. Link to the original instead. Before it opens a story page for a photo, the bot reads that site's robots.txt and skips the page if it is not allowed.
- Hot-linking a publisher's photo is a gray area. If an outlet objects, switch its feed off in `feeds.json` or remove `img` handling in `aggregator/lead.py`.
- Grouping is automatic and can be wrong. The About page says so.

## Making it earn money

Ad networks such as AdSense can refuse sites that only repeat other people's content. Add something original: your own daily summary, explainers, a poll. Do that before you apply.

## Next step: post to Facebook

The file `site/data.json` lists the top stories. A second script can read it, draw a picture card and post it to a Facebook Page through the Graph API. That script is not included yet.
