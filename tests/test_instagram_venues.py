"""The weekly scrape reads these venue accounts, and a dated one-off in a caption becomes an event with its post
as the source. Captions are shortened from the accounts' own posts of late December 2026."""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.instagram_orgs import ORGS, InstagramOrgScraper  # noqa: E402

POSTS = [{"caption": "January 9th, two shows, featuring five incredible drag queens. Get those tickets.",
          "url": "https://www.instagram.com/p/A/", "posted_on": "2026-12-28"},
         {"caption": "Chimichanga special at Elote right now.", "url": "https://www.instagram.com/p/B/", "posted_on": "2026-12-19"}]


def org(name):
    return next(o for o in ORGS if o["username"] == name)


def test_the_five_venue_accounts_are_read():
    have = {o["username"] for o in ORGS}
    assert {"oklahomansforequality", "elotetulsa", "theatretulsa", "hotmesssportstulsa", "clubmajestictulsa"} <= have


def test_dated_one_off_becomes_an_event_with_its_post(monkeypatch):
    s = InstagramOrgScraper(org("elotetulsa"))
    monkeypatch.setattr(s, "_fetch_via_graph", lambda: list(POSTS))
    monkeypatch.setattr(s, "_extract_with_llm", lambda posts: None)
    monkeypatch.setattr(InstagramOrgScraper, "_week_range", staticmethod(lambda: (datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))))
    events = s.scrape()
    assert [(e["date"], e["url"], e["source"]) for e in events] == [("2027-01-09", "https://www.instagram.com/p/A/", "elote_ig")]


def test_lesbian_social_group_is_read_and_trusted():
    import config
    assert org("lsg_tulsa")["source_name"] in config.LGBTQ_SOURCES
    assert "lesbian social group" in [k.lower() for k in config.COMMUNITY_PARTNER_KEYWORDS]
