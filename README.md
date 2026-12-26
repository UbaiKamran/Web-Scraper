# Web Scraper 2.0

**Try it live: https://web-scraper-two-theta.vercel.app**

Paste a web address and get a clean table you can save as CSV, Excel, JSON or Markdown. Repeating
items such as products, posts and listings are found automatically, with no AI and no setup.

## Start it

You need Python 3.10 or newer. Google Chrome is needed only for pages built with JavaScript.

```bash
python -m venv venv
venv\Scripts\activate          # macOS or Linux: source venv/bin/activate
pip install -r requirements.txt
streamlit run main.py
```

The page opens at http://localhost:8501. Try one of the practice sites on the first screen.

## What it takes from a page

| View | What you get |
| --- | --- |
| Items | Repeating items as rows, with columns named from the page. If there are several lists, you choose. |
| Tables | HTML tables, including merged cells. The same table across several pages becomes one. |
| Changes | New, gone and changed rows since you last scraped the same address. |
| Ask AI | A table or an answer from a plain description. Needs a model, see below. |
| Custom | Your own columns from CSS selectors, remembered per website if you like. |
| Links, Images, Contacts | Every link, picture, email address, phone number and social profile. |
| Page details | Title, description, author, dates and the site's structured data. |
| Text | The readable text of the page. |

Every table can be filtered, have columns renamed or removed, and have prices turned into numbers
before you save it. **Save everything** puts all of it in one zip.

## Scraping several pages

Open **Options** and either:

- turn on **Follow "next page" links**, or
- use a range in the address: `https://example.com/page/{1-5}`, or `?start={0-100:20}` to go up in steps, or
- list addresses under **More addresses**.

One run covers up to 100 pages. A page that fails is listed and does not stop the others.

## Connecting AI (optional)

Pick a service in the sidebar, paste your own key and press Enter. The app checks the key and lists the models.

| Service | Get a key | Free option |
| --- | --- | --- |
| OpenRouter | https://openrouter.ai/keys | Models ending in `:free` |
| Google AI Studio | https://aistudio.google.com/apikey | Free tier on some Gemini models |
| Groq | https://console.groq.com/keys | Free plan. Long pages take longer because of its per-minute limit |

A pasted key is never saved and is forgotten when the tab closes. To avoid pasting it each time, copy
`.env.example` to `.env` and put it there. Page text is sent to the service you pick.

## Letting other people use it

Each browser gets its own private list of past scrapes and saved columns, recognised by a cookie. There is no
login, so clearing cookies or switching browser starts a new list. Each person pastes their own AI key.

Set `PUBLIC_MODE=true` in `.env` before you put the app online. It then:

- ignores any AI keys in `.env`, so nobody can spend yours
- always follows robots.txt and refuses private network addresses
- limits a run to 20 pages, and deletes scrapes after 30 days

Start it so that others can reach it, on a server with Chrome installed, behind HTTPS:

```bash
streamlit run main.py --server.address 0.0.0.0
```

At most three scrapes run at the same time; others wait their turn.

`Dockerfile.vercel` does all of this for you, with Chrome included and `PUBLIC_MODE` on. Import the repository in
Vercel and it is used automatically. Past scrapes on Vercel are temporary: they are lost when the app goes idle or
is updated.

## Command line

```bash
python -m scraper https://books.toscrape.com --follow 3 -o books.csv
python -m scraper "https://example.com/page/{1-5}" --what links -o links.xlsx
```

## Project layout

```
main.py               The app: address bar, options, results
scraper/              The engine. No Streamlit, so it can be used from any script
  urls.py             Checks and expands addresses
  fetch.py            Fast loader, Chrome loader, retries, robots.txt
  crawl.py            Runs many pages and follows "next" links
  detect.py           Finds repeating items and names their columns
  extract.py          Tables, links, images, contacts, details, custom fields
  ai.py               OpenRouter, Google AI Studio and Groq
  numbers.py          Turns "£1,234.50" into 1234.5
  compare.py          What changed between two scrapes
  export.py           CSV, Excel, JSON, Markdown, zip
  store.py            Past scrapes for each browser, in data/history.db
ui/                   Opening panel, table tools, views, sidebar, styles
tests/                Run against a small local website, not the internet
```

Run the tests with `pip install -r requirements-dev.txt`, then `pytest`. Add `-m "not browser"` to skip the
one that starts Chrome.

## Safety

- The app listens only on your own computer, and refuses addresses on private networks. If you host it for
  other people, turn on `PUBLIC_MODE`. The browser loader checks an
  address before opening it and again after redirects, but does not inspect every request a page makes, so
  also restrict its network access. The app itself does not limit how often someone can use it.
- Text that could run as a formula in Excel is made harmless in CSV and Excel files.
- robots.txt is followed and there is a pause between pages by default. Check a site's terms before you scrape
  it, and take care with personal data.

## Limits

- Pages behind a login or a CAPTCHA are not supported.
- Automatic item detection depends on the page's markup. When it picks the wrong thing, use Custom or Ask AI.
