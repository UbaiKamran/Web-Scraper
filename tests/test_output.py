import csv
import io
import json
import sqlite3
import zipfile

import pandas as pd

from scraper import export
from scraper.__main__ import main
from scraper.config import Settings
from scraper.compare import compare
from scraper.crawl import Scrape
from scraper.fetch import Page
from scraper.numbers import convert, to_number
from scraper.store import History

FRAME = pd.DataFrame({"name": ["=HYPERLINK(\"http://x\")", "Café, “a”\nb", "+44 20 7946"], "n": ["-5", "@cmd", ""]}, dtype=object)


def test_csv_opens_in_excel_and_cannot_run_formulas():
    data = export.to_csv(FRAME)
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    assert rows[1] == ["'=HYPERLINK(\"http://x\")", "-5"]
    assert rows[2] == ["Café, “a”\nb", "'@cmd"] and rows[3][0] == "+44 20 7946"


def test_excel_stores_formulas_as_text_and_names_sheets():
    data = export.to_excel({"a/b" * 20: FRAME, "A/b" * 20: FRAME, "ctrl": pd.DataFrame({"x": ["\x00bad"]})})
    book = zipfile.ZipFile(io.BytesIO(data))
    sheets = [n for n in book.namelist() if n.startswith("xl/worksheets/sheet")]
    assert len(sheets) == 3 and all(b"<f>" not in book.read(n) for n in sheets)


def test_json_markdown_and_zip():
    assert json.loads(export.to_json(FRAME))[1]["name"].startswith("Café")
    assert export.to_markdown(pd.DataFrame({"a": ["x|y\nz"]})).decode().splitlines()[2] == "| x\\|y z |"
    names = zipfile.ZipFile(io.BytesIO(export.to_zip({"Items": FRAME, "items": FRAME}, "text"))).namelist()
    assert names == ["items.csv", "items-2.csv", "all-tables.xlsx", "page-text.txt"]


def test_compare_reports_new_gone_and_changed():
    old = pd.DataFrame({"title": ["a", "b"], "price": ["1", "2"]}, dtype=object)
    new = pd.DataFrame({"title": ["b", "c"], "price": ["3", "4"]}, dtype=object)
    result = compare(old, new).set_index("title")
    assert result["change"].to_dict() == {"b": "Changed", "c": "New", "a": "Gone"}
    assert result.loc["b", "what changed"] == "price: 2 → 3"
    assert compare(new, new).empty


def test_history_round_trip(tmp_path):
    history = History(tmp_path, limit=2)
    scrapes = [Scrape(["https://a.test/"], [Page("https://a.test/", f"<title>T{n}</title>", "fast")]) for n in range(3)]
    for scrape in scrapes:
        history.save(scrape)
    assert [r["title"] for r in history.recent()] == ["T2", "T1"]  # the oldest is trimmed
    assert history.load(scrapes[2].id).pages == scrapes[2].pages
    assert history.previous(scrapes[2]).title == "T1" and history.previous(scrapes[1]) is None
    history.save_recipe("a.test", {"row": "li"})
    assert history.recipe("a.test") == {"row": "li"} and history.recipe("b.test") is None
    history.delete(scrapes[2].id)
    assert history.load(scrapes[2].id) is None


def test_history_is_private_to_each_owner(tmp_path):
    ann, bob = (History(tmp_path, owner=name) for name in ("ann", "bob"))
    first, second = (Scrape(["https://a.test/"], [Page("https://a.test/", "<title>A</title>", "fast")]) for _ in "12")
    ann.save(first)
    ann.save_recipe("a.test", {"row": "li"})
    assert bob.recent() == [] and bob.load(first.id) is None and bob.recipe("a.test") is None
    bob.save(second)
    assert bob.previous(second) is None
    bob.delete(first.id)
    assert ann.load(first.id) is not None


def test_old_history_file_is_upgraded_and_old_scrapes_expire(tmp_path):
    with sqlite3.connect(tmp_path / "history.db") as db:
        db.execute("""CREATE TABLE scrapes (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
            title TEXT NOT NULL, host TEXT NOT NULL, urls TEXT NOT NULL, page_count INTEGER NOT NULL, body BLOB NOT NULL)""")
        db.execute("INSERT INTO scrapes VALUES (1, '2020-01-01T00:00:00', 't', 'h', '[]', 1, x'00')")
    db.close()
    assert len(History(tmp_path).recent()) == 1
    History(tmp_path, owner="x", keep_days=30).save(Scrape(["https://a.test/"], [Page("https://a.test/", "", "fast")]))
    assert History(tmp_path).recent() == []


def test_public_mode(monkeypatch):
    for name, value in {"PUBLIC_MODE": "true", "ALLOW_PRIVATE_HOSTS": "true", "GROQ_API_KEY": "mine"}.items():
        monkeypatch.setenv(name, value)
    settings = Settings()
    assert not settings.allow_private_hosts and settings.ai_key("GROQ") == "" and settings.max_pages == 20
    monkeypatch.setenv("PUBLIC_MODE", "false")
    assert Settings().ai_key("GROQ") == "mine" and Settings().keep_days == 0


def test_command_line(site, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ALLOW_PRIVATE_HOSTS", "true")
    target = tmp_path / "items.csv"
    assert main([site + "/shop?page={1-2}", "--engine", "fast", "--delay", "0", "-o", str(target)]) == 0
    assert "Saved 10 rows" in capsys.readouterr().out and "Lamp number 24" in target.read_text("utf-8-sig")


def test_numbers():
    cases = {"£1,234.50": 1234.5, "1.234,50 €": 1234.5, "12,5": 12.5, "-3%": -3, "Rs. 1,000": 1000, "007": None,
             "+44 20 7946": None, "2 for £5": None, "": None}
    assert {k: to_number(k) for k in cases} == cases
    frame = convert(pd.DataFrame({"price": ["£5.50", ""], "stock": ["3", "4"], "name": ["5", "five"]}, dtype=object))
    assert frame["price"].iloc[0] == 5.5 and frame["stock"].sum() == 7 and frame["name"].tolist() == ["5", "five"]
    assert json.loads(export.to_json(frame))[1]["price"] is None
    assert export.to_csv(frame).decode("utf-8-sig").splitlines()[2] == ",4,five"
    assert "| 4 |" in export.to_markdown(frame).decode() and export.to_excel({"n": frame})
