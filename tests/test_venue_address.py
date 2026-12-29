import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.schema_fields import add_venue_address, _load_venues


def test_room_inside_hard_rock_is_catoosa():
    a = add_venue_address({"addressLocality": "Tulsa"}, "Riffs at Hard Rock Hotel & Casino Tulsa")
    assert (a["streetAddress"], a["addressLocality"]) == ("777 W Cherokee St", "Catoosa")


def test_source_street_wins_and_unknown_or_other_city_untouched():
    assert add_venue_address({"streetAddress": "1 X St"}, "The Shrine") == {"streetAddress": "1 X St"}
    for name, city in (("The Shrine Annex", "Tulsa"), ("Tulsa", "Tulsa"), ("", "Tulsa"), ("Mercury Lounge", "Lexington")):
        assert add_venue_address({}, name, city) == {}


def test_every_row_has_a_source():
    assert _load_venues() and all(v["source"].startswith("http") and v["checked"] for v in _load_venues())
