# Beyond Bangla: a free news aggregator website

This project collects headlines from Bangladeshi news outlets. It groups reports about the same event. It ranks events by how many outlets covered them. It publishes a fast static website twice an hour.

It costs nothing to run. It needs no server, no database and no paid AI.

## What the site shows

- **Lead story**: one big banner at the top for the story the most outlets reported this hour (or today, if the hour is quiet). It has a photo, the headline, a short summary and, in small type, how many outlets reported it.
- **Trending now**: a leaderboard of the stories the most outlets are reporting. One tab for the last hour, one for today. The number on the right of each row is how many outlets reported the story. Beside it sits **today's poll** (see below). The "New" tag marks a story that started inside the window.
- **In the news** (আলোচনায়): a leaderboard of the people and subjects named in the most headlines in the last 24 hours. One tab for people, one for subjects. Each row links to `topic/<id>.html`, which lists that day's stories about it. It counts headlines that carry the name. It does not say anything for or against anyone.
- **Top stories**: events covered by 2 or more outlets in the last 24 hours. The most widely reported come first.
- **Latest stories**, with one tab per section: All, National, Politics, Economy, World, Sports, Entertainment. Each tab lists up to `category_count` stories (30), newest first.
- Story page: click any row to open that story's own page on this site (story/<id>.html). It has a short summary on top and, below it, a link to every outlet's report. Those links open the outlet's own page in a new tab. The summary is the publisher's own line from its feed or share tag, with credit. When no outlet gives one, the page says how many outlets reported it. Links to outlets read through Google News go through news.google.com, which forwards to the outlet. Story pages exist for the stories on the home page and in the archive.
- Each list shows 8 rows at first. "Show more" opens the rest and the same button becomes "Show less" to close the list again (`initial_rows` in `config.json`). Rows show the headline, the time and the number. They do not list outlet names.
- **Archive**: one page per day with that day's most widely reported events. It grows by itself.
- **BN / EN** chips in the top bar show only Bangla or only English headlines. Press the lit chip again to see everything. The choice is remembered in the reader's browser. There is no search box.
- **About** page, `rss.xml`, `sitemap.xml` and `robots.txt`.

It shows headlines and links to the original reports. For the lead story only, it also shows one photo and a short summary taken from the publisher (their feed, or the share tags on their story page), with a photo credit. The photo is linked from the publisher's site, not stored here. It does not copy article text.

## Sections, names and the poll

**Sections.** A headline goes to a section by the words in it. The word lists are in `lexicon.json` (`categories`). A "strong" word counts 2 and a "weak" word counts 1. A headline needs one strong word, or 3 weak points, to leave National. A story with Bangladesh markers is never counted as World news. A story takes the section most of its headlines point to. This is a machine count and it gets some wrong. Open `lexicon.json` in GitHub, edit the lists and commit. The next build uses them.

**People and subjects.** `lexicon.json` (`people` and `topics`) holds the names and their spellings in Bangla and English. Matching ignores word endings. Names carry no titles, so nothing goes out of date when someone changes office. Each build prints, in the run summary, word pairs that appear often and are in none of the lists. Add the useful ones.

**Today's poll.** One question a day, rotating politics, economy, world. On some days it asks how important the day's biggest story of that section is. On other days it asks a balanced question from `polls.json` (`bank`). To write your own question for a date, add it under `overrides` in `polls.json`, with the date as the key. The day's poll is saved in `data/poll.json`, so it does not change while the day goes on.

Votes are kept in the reader's own browser, one vote per browser. **Totals show only when a database address is set** in `config.json` as `poll_firebase_url` (a Firebase Realtime Database, free Spark plan). Until then, the reader sees their own answer and a note that totals are not shown. No numbers are ever made up. This site's database is the Firebase project `beyond-bangla-poll` (Singapore, free Spark plan). Its rules are below. A visitor can read poll counts, and can only add exactly one to a count. Nobody can set, reset or delete a number, or write anywhere else:

```json
{
  "rules": {
    ".read": false,
    ".write": false,
    "polls": {
      "$poll": {
        ".read": true,
        "$opt": {
          ".write": "$poll.matches(/^[0-9a-z-]{8,50}$/) && $opt.matches(/^[0-9]$/) && newData.isNumber() && ((!data.exists() && newData.val() === 1) || (data.exists() && newData.val() === data.val() + 1))"
        }
      }
    }
  }
}
```

The poll is informal. Anyone can answer more than once by clearing their browser data, so it is not a scientific sample. The page says so.

## Facebook posting

Each run, the build picks the biggest fresh story that many outlets reported and makes one picture card. The card shows the publisher's photo with a credit, the headline, the date, and the "Beyond Bangla" name with its logo (the same "B" as the browser tab icon) and the site address. It does not show how many outlets reported the story.

**A story with no sharp, real photo is never posted.** The build tries the next story instead. There is no text-only card and no stand-in picture.

After the site is live, a second job (`post`) sends the card to your Facebook Page with the Graph API.

- The **caption** is the headline only.
- The **link** to the story page on this site goes in the **first comment**, posted by the Page right after the post. If the comment fails, the next run tries again for up to a day.

Nothing is posted until you add two secrets. Without them the job only says what it would post (see the run summary, section "Facebook"). The card images of each run are also kept for 2 days as a downloadable file named `social` on the run page (Actions, open a run, Artifacts).

**Rules, all in `config.json`**

- `site_url`: the address of the site. The card footer and the link in the comment both come from this one setting. When you get a domain, change it here (see "Changing the address" below).
- `social_min_outlets` 4: a story needs at least this many outlets.
- `social_max_age_hours` 3 and `social_max_story_hours` 12: the story must be fresh.
- `social_min_gap_minutes` 50 and `social_max_per_day` 10: at most one post about every hour, and a daily cap. Days follow Dhaka time.
- `social_candidates` 8: how many top stories the build may try before it gives up for this run.
- `social_langs` `["bn"]`: add `"en"` to post English stories too.
- `social_categories` `[]`: empty means all sections. Use `["politics", "economy"]` to limit them.
- `social_skip_words`: stories with these words in the headline are never posted.
- A story that was posted is never posted again, even when more outlets join it. What was posted is kept in `data/social.json` on the `data` branch.

**Photos.** The photo comes from the publisher's feed or from the share tag of the outlet's own story page, with the outlet named on the card. The build reads the outlet's robots.txt first. It refuses a photo that would have to be enlarged more than 1.4 times to fill the card (it would look blurry), logos, and any picture that many different stories share (a stand-in). The photo is drawn into the card that is sent to Facebook. The card is not published on this website. If an outlet objects, switch its feed off in `feeds.json`.

**Setting it up once (about 15 minutes)**

1. Make a Meta developer app (developers.facebook.com, type "Other" or "Business", use case "Manage everything on your Page"). Add yourself as admin. Keep it in development mode: a Page you manage yourself needs no app review.
2. In the Graph API Explorer pick your app and your Page. Ask for the permissions `pages_show_list`, `pages_manage_posts`, `pages_read_engagement` and `pages_manage_engagement` (the last one lets the Page write the link comment).
3. Make a long-lived Page access token. Get a long-lived user token with the "Access Token Debugger" (Extend), then call `/me/accounts` with it. The `access_token` shown next to your Page is the Page token. It does not expire while you stay an admin and the app stays active. The same call shows the Page `id`.
4. In GitHub: Settings, Secrets and variables, Actions, New repository secret. Add `FB_PAGE_ID` (the Page id) and `FB_PAGE_TOKEN` (the Page token). Never put the token in a file in the repository.
5. Run the workflow once by hand (Actions, build-and-deploy, Run workflow). The "Facebook" part of the summary says `live` and shows the post.

If Facebook refuses (for example the token expired), the run shows a yellow warning with the reason. The site keeps building. Make a new token and replace the secret.

**Changing the address (when you get a domain)**

1. In the repository, open `config.json` and change `site_url` to the new address, for example `https://example.com`. No slash at the end.
2. In Settings, Pages, enter the domain under "Custom domain" and follow GitHub's DNS hints.
3. Run the workflow once. Cards and comment links use the new address from then on.

Instagram is not wired in. It needs a Business or Creator account linked to the Page and a JPEG at a public address.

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
- Photos appear in the lead banner (linked from the publisher, never stored) and inside the Facebook cards (see "Facebook posting"). Both carry a credit. Story pages show a short summary, with credit, and no photo. At most 8 outlet pages are read per run for summaries (story_fetch_per_run in config.json). Do not add more photos or any full text. Link to the original instead. Before it opens a story page for a photo, the bot reads that site's robots.txt and skips the page if it is not allowed.
- Hot-linking a publisher's photo is a gray area. If an outlet objects, switch its feed off in `feeds.json` or remove `img` handling in `aggregator/lead.py`.
- Grouping is automatic and can be wrong. The About page says so.

## Making it earn money

Ad networks such as AdSense can refuse sites that only repeat other people's content. Add something original: your own daily summary, explainers, a poll. Do that before you apply.
