# News Desk: a free news aggregator website

This project collects headlines from Bangladeshi news outlets. It groups reports about the same event. It ranks events by how many outlets covered them. It publishes a fast static website every hour.

It costs nothing to run. It needs no server, no database and no paid AI.

## What the site shows

- **Top stories**: events covered by 2 or more outlets in the last 24 hours. The most widely reported come first.
- **Latest**: every headline group, newest first.
- **Archive**: one page per day with that day's most widely reported events. It grows by itself.
- **About** page, `rss.xml`, `sitemap.xml`, `robots.txt` and search/language filters.

It shows headlines and links to the original reports only. It does not copy article text or photos.

## How it works

1. A GitHub Action wakes up every hour.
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

After that, the site updates by itself every hour.

## Fix the feeds (important, do this first)

The feed addresses in `feeds.json` were **not tested** when this project was written. Some will be wrong. Some outlets have no RSS feed at all.

1. Read the Feed health table from step 7.
2. For each feed marked ERROR, open the outlet's website and look for an RSS link. Paste the working address into `feeds.json`.
3. If an outlet has no RSS, look for a Google News sitemap and set `"type": "news_sitemap"`.
4. Set `"enabled": false` for any feed you cannot fix.
5. Add more outlets by copying a line. Each needs a unique `id`, a `name`, a `home` address, a `url` and a `lang` (`bn` or `en`).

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
- GitHub may switch off scheduled workflows in a public repository after 60 days with no activity. This project pushes to the `data` branch every hour, which should count. Check the Actions tab once a month. If the schedule stopped, click **Run workflow** once.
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
- The bot sends a clear name in its requests. It reads each feed once an hour.
- Never add outlet photos or full text. Link to the original instead.
- Grouping is automatic and can be wrong. The About page says so.

## Making it earn money

Ad networks such as AdSense can refuse sites that only repeat other people's content. Add something original: your own daily summary, explainers, a poll. Do that before you apply.

## Next step: post to Facebook

The file `site/data.json` lists the top stories. A second script can read it, draw a picture card and post it to a Facebook Page through the Graph API. That script is not included yet.
