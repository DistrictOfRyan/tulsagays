"""LGBTQ+ AA meetings in Tulsa, from the meeting guide data on aaoklahoma.org (the 12 Step Meeting List plugin).

Until 2026-12-30 this tried three pages that no longer answer and then fell back to one meeting typed in here, a Tuesday
Zoom meeting the group had ended. The plugin's own feed lists every meeting with its day (0 is Sunday), hours and place.
When it can't be read there are no rows: scraper/recurring.py has the Saturday meeting, with its proof.
"""

import html
import logging
import os
import sys
from datetime import datetime, timedelta
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper.base import BaseScraper

logger = logging.getLogger(__name__)

FEED_URL = "https://aaoklahoma.org/wp-admin/admin-ajax.php?action=meetings"


def _clock(t: str) -> str:
    """'17:00' -> '5:00 PM'"""
    return datetime.strptime(t, "%H:%M").strftime("%I:%M %p").lstrip("0") if t else ""


class AAMeetingsScraper(BaseScraper):
    source_name = "aa_meetings"

    def scrape(self) -> List[Dict]:
        feed = self.fetch_json(FEED_URL)
        if not isinstance(feed, list):
            logger.warning("[aa_meetings] the meeting guide feed did not answer; no rows from it")
            return []
        today = datetime.now()
        sunday = today - timedelta(days=today.weekday()) + timedelta(days=6)   # the last day of this Monday-to-Sunday week
        events = []
        for m in feed:
            if "LGBTQ" not in (m.get("types") or []) or "tulsa" not in (m.get("formatted_address") or "").lower():
                continue
            day = sunday - timedelta(days=(-int(m["day"])) % 7)
            hours = " - ".join(x for x in (_clock(m.get("time")), _clock(m.get("end_time"))) if x)
            online = m.get("attendance_option") == "online"
            place = "Online" if online else ", ".join(x for x in (m.get("location"), (m.get("formatted_address") or "").split(",")[0]) if x)
            events.append(self.make_event(
                name=f"{html.unescape(m['name'])} (LGBTQ+ AA Meeting)",
                date=day.strftime("%Y-%m-%d"),
                time=hours,
                venue=html.unescape(place),
                description="Open to anyone." if "O" in m["types"] else "For people who want to stop drinking.",
                url=m.get("url") or f"https://aaoklahoma.org/meetings/{m.get('slug', '')}/",
                priority=3,
            ))
        logger.info(f"[aa_meetings] {len(events)} LGBTQ+ meeting(s) in Tulsa this week")
        return events


def scrape() -> List[Dict]:
    """Module-level entry point."""
    return AAMeetingsScraper().safe_scrape()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for e in scrape():
        print(e["date"], e["time"], "|", e["name"], "|", e["venue"], "|", e["url"])
