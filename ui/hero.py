"""The opening panel: a wall papered in raw HTML, with one strip scraped down to a clean table."""

from __future__ import annotations

from html import escape

import streamlit as st

MARKUP = (
    '<li class="col-xs-6 col-sm-4"><article class="product_pod"><div class="image_container">'
    '<a href="catalogue/a-light-in-the-attic_1000/index.html"><img src="media/cache/2c/da/2cdad67c.jpg" '
    'class="thumbnail"></a></div><p class="star-rating Three"><i class="icon-star"></i></p><h3><a href='
    '"catalogue/tipping-the-velvet_999/index.html" title="Tipping the Velvet">Tipping the ...</a></h3>'
    '<div class="product_price"><p class="price_color">£53.74</p><p class="instock availability">'
    '<i class="icon-ok"></i> In stock</p><form><button type="submit" data-loading-text="Adding...">'
)
ROWS = [("A Light in the Attic", "£51.77", "3 stars"), ("Tipping the Velvet", "£53.74", "1 star"),
        ("Soumission", "£50.10", "1 star"), ("Sharp Objects", "£47.82", "4 stars")]


def full() -> None:
    rows = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in row) + "</tr>" for row in ROWS)
    st.html(f"""
    <section class="wall">
      <div class="paper" aria-hidden="true">{escape(MARKUP * 7)}</div>
      <div class="pitch">
        <h1>Scrape a web page down to a clean table</h1>
        <p>Paste an address. Products, posts, prices, links and tables come back as rows you can save
           to CSV or Excel.</p>
      </div>
      <div class="strip" aria-hidden="true">
        <div class="bare"><table><tr><th>title</th><th>price</th><th>rating</th></tr>{rows}</table></div>
        <div class="blade"><span></span></div>
      </div>
    </section>""")


def compact() -> None:
    st.html(f"""
    <section class="wall slim">
      <div class="paper" aria-hidden="true">{escape(MARKUP * 3)}</div>
      <div class="pitch"><h1>Web Scraper 2.0</h1></div>
    </section>""")
