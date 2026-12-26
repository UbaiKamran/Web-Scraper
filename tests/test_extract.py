import pytest
from conftest import shop

from scraper import extract
from scraper.detect import find_records
from scraper.extract import Field
from scraper.html import make_soup, strip_boilerplate, visible_text

URL = "https://shop.test/a/"


def pages(html, url=URL):
    return [(url, make_soup(html))]


def test_finds_products_and_names_columns():
    best = find_records(pages(shop(1)))[0].frame
    assert len(best) == 5
    row = best.iloc[1]
    assert row["title"] == "Lamp number 11"  # full title, not the shortened text
    assert row["price"] == "£11.50" and row["rating"] == "2"
    assert "In stock" in row.tolist()
    assert row["link"] == "https://shop.test/item/11" and row["image"] == "https://shop.test/img/11.jpg"
    assert not any("basket" in str(v) for v in row)


def test_menus_do_not_beat_content():
    assert "Chairs" not in find_records(pages(shop(1)))[0].frame.to_string()


@pytest.mark.parametrize("html", ["", "<p>Hello</p>", "<html></html>", "<body>" + "<div>" * 3000 + "deep"])
def test_pages_without_items(html):
    assert find_records(pages(html)) == []
    visible_text(make_soup(html))


def test_table_with_merged_cells():
    html = """<h2>Scores</h2><table><tr><th>Team</th><th colspan="2">Goals</th></tr>
      <tr><td rowspan="2">Reds</td><td>1,000</td><td>007</td></tr><tr><td>2</td><td>3</td></tr></table>"""
    [(title, frame)] = extract.tables(pages(html))
    assert title == "Scores" and list(frame.columns) == ["Team", "Goals", "Goals 2"]
    assert frame.values.tolist() == [["Reds", "1,000", "007"], ["Reds", "2", "3"]]


def test_same_table_on_two_pages_is_joined():
    html = "<table><tr><th>A</th><th>B</th></tr><tr><td>{}</td><td>x</td></tr></table>"
    [(_, frame)] = extract.tables(pages(html.format(1)) + pages(html.format(2)))
    assert frame["A"].tolist() == ["1", "2"]


def test_links_are_absolute_unique_and_safe():
    frame = extract.links(pages('<a href="b">B</a><a href="b">again</a><a href="javascript:x()">no</a><a href="//o.org">O</a>'))
    assert frame["link"].tolist() == ["https://shop.test/a/b", "https://o.org"]
    assert frame["type"].tolist() == ["Same site", "Other site"]


def test_lazy_images():
    frame = extract.images(pages('<img src="data:image/gif;base64,x" data-src="/real.jpg" alt="Real">'))
    assert frame["image"].tolist() == ["https://shop.test/real.jpg"]


def test_contacts():
    html = """<p>Write to Sales@Shop.test or call +44 20 7946 0958. Order 2024-2025, 12.50.</p>
      <a href="mailto:help@shop.test?subject=Hi">x</a><a href="https://www.instagram.com/shop">i</a>"""
    frame = extract.contacts(pages(html))
    assert set(frame["contact"]) == {"sales@shop.test", "help@shop.test", "+44 20 7946 0958", "https://www.instagram.com/shop"}


def test_structured_data_survives_broken_json():
    html = """<script type="application/ld+json">{oops</script><script type="application/ld+json">
      {"@graph": [{"@type": "Product", "name": "Lamp", "offers": {"price": 5}}]}</script>"""
    frame = extract.structured(pages(html))
    assert frame.iloc[0]["name"] == "Lamp" and frame.iloc[0]["offers price"] == "5"


def test_custom_fields():
    fields = [Field("Name", "h3 a", "title"), Field("Price", ".price_color"), Field("URL", "h3 a", "link")]
    frame = extract.custom(pages(shop(1)), "article", fields)
    assert frame.iloc[0].tolist() == ["Lamp number 10", "£10.50", "https://shop.test/item/10"]
    with pytest.raises(ValueError, match="not a valid CSS selector"):
        extract.custom(pages(shop(1)), "div[[", fields)


def test_text_keeps_links_when_asked_and_hides_scripts():
    soup = make_soup('<body><script>x()</script><!-- c --><p>See <a href="/b">this</a></p><p>End</p></body>')
    assert visible_text(soup) == "See this\nEnd"
    assert visible_text(soup, URL, links=True) == "See [this](https://shop.test/b)\nEnd"


def test_repeated_menu_lines_are_removed_across_pages():
    assert strip_boilerplate(["Menu\na", "Menu\nb", "Menu\nc"]) == ["a", "b", "c"]
