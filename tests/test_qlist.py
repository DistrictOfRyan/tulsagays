"""qlist rows keep their date, place and stated start time (2026-12-30: every row was stored with no date)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import page_text  # noqa: E402
from scraper.qlist import QListScraper  # noqa: E402

CARD = ('<a href="/events/tulsa/drag-bingo/1"><div class="cluster-event"><div><div>Drag Bingo</div><div>Five rounds</div></div>'
        '<div><img src="/assets/icons/calendar_pink.svg"/>Sun,\u00a017\u00a0Jan\u00a02027</div></div></a>')
PAGE = ('<div><div><img src="/assets/icons/location_white.svg"/></div><div><div>Bricktown Comedy Club Tulsa</div></div></div>'
        '<p>Doors open at 2 p.m. and the show starts at 3 p.m. Two-item minimum.</p>')


class Resp:
    headers = {"content-type": "text/html"}
    content = CARD.encode("utf-8")
    text = content.decode("latin-1")


def test_utf8_page_with_no_charset_keeps_the_date():
    card = BeautifulSoup(page_text(Resp()), "html.parser").select_one(".cluster-event")
    assert QListScraper()._parse_card(card)["date"] == "2027-01-17"


def test_event_page_gives_place_and_show_time():
    assert QListScraper._parse_detail(BeautifulSoup(PAGE, "html.parser")) == ("Bricktown Comedy Club Tulsa", "3:00 PM")


def test_event_page_that_says_nothing_adds_nothing():
    assert QListScraper._parse_detail(BeautifulSoup("<p>Tulsa. Bring a friend.</p>", "html.parser")) == ("", "")
