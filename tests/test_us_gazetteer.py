"""US birth places for the /us/ pages: gazetteer.suggest(..., market="us") and /api/city-suggest?market=us.

India search must not change (no US places on India pages); the US page lists US and Indian places.
"""
from datetime import datetime

from fastapi.testclient import TestClient

import api
import gazetteer

_client = TestClient(api.app)            # /api/city-suggest needs no database


def _us(q, limit=8):
    return gazetteer.suggest(q, limit, market="us")


def test_big_cities_come_first_with_their_state():
    top = _us("new")[0]
    assert top["name"] == "New York City" and top["label"] == "New York City, New York"
    assert top["cc"] == "US" and top["country"] == "United States" and top["tz"] == "America/New_York"
    assert _us("hous")[0]["label"] == "Houston, Texas"
    assert _us("chic")[0]["label"] == "Chicago, Illinois"


def test_small_towns_are_listed():
    # population ~1-5k places, well below the big-city list
    assert any(r["label"] == "Marfa, Texas" for r in _us("marfa"))
    assert any(r["label"] == "Sitka, Alaska" for r in _us("sitka"))


def test_nicknames():
    assert _us("NYC")[0]["name"] == "New York City"
    assert _us("LA")[0]["name"] == "Los Angeles"
    assert _us("sf")[0]["name"] == "San Francisco"
    assert _us("dc")[0]["label"] == "Washington, D.C."


def test_city_comma_state_narrows_to_that_state():
    for q in ("Springfield, IL", "springfield, ill", "Springfield, Illinois"):
        res = _us(q)
        assert res and all(r["region"] == "Illinois" for r in res), q
    assert any(r["region"] == "Missouri" for r in _us("Springfield"))
    assert _us("Austin, Nowhere") == []


def test_each_place_carries_its_own_timezone_and_dst():
    phoenix = _us("phoenix")[0]
    honolulu = _us("honolulu")[0]
    nyc = _us("nyc")[0]
    july, jan = datetime(1990, 7, 1, 12), datetime(1990, 1, 1, 12)
    assert gazetteer.tz_offset_hours(nyc["tz"], july) == -4.0          # EDT
    assert gazetteer.tz_offset_hours(nyc["tz"], jan) == -5.0           # EST
    assert gazetteer.tz_offset_hours(phoenix["tz"], july) == -7.0      # Arizona: no DST
    assert gazetteer.tz_offset_hours(honolulu["tz"], july) == -10.0


def test_resolve_finds_us_places_too():
    nyc = _us("nyc")[0]
    assert gazetteer.resolve(nyc["id"])["label"] == "New York City, New York"


def test_india_pages_still_show_only_india():
    assert all(r["cc"] == "IN" for r in gazetteer.suggest("new", 8))
    assert gazetteer.suggest("mumbai", 1)[0]["label"] == "Mumbai, Maharashtra"     # label unchanged
    assert _us("a") == [] and _us("") == []


def test_us_page_also_lists_indian_places():
    m = _us("mumbai")[0]
    assert m["cc"] == "IN" and m["label"] == "Mumbai, Maharashtra, India" and m["region"] == "Maharashtra, India"
    assert m["tz"] == "Asia/Kolkata" and "name_hi" not in m
    assert gazetteer.tz_offset_hours(m["tz"], datetime(1990, 7, 1, 12)) == 5.5
    assert _us("jaipur, india")[0]["name"] == "Jaipur"
    assert _us("Pune, Maharashtra, India")[0]["label"] == "Pune, Maharashtra, India"   # the label round-trips
    assert _us("hyderabad, tel")[0]["region"] == "Telangana, India"
    assert all(r["cc"] == "US" for r in _us("Springfield, IL"))


def test_us_page_mixes_by_match_then_population():
    names = [r["name"] for r in _us("new")]
    assert names[0] == "New York City" and "New Delhi" in names
    assert _us("pune")[0]["name"] == "Pune"
    assert _us("dc")[0]["label"] == "Washington, D.C."        # nickname still first
    assert len(_us("san")) == 8


def test_city_suggest_route():
    us = _client.get("/api/city-suggest", params={"q": "seattle", "market": "us"}).json()["results"]
    assert us[0]["label"] == "Seattle, Washington" and us[0]["tz"] == "America/Los_Angeles"
    india = _client.get("/api/city-suggest", params={"q": "seattle"}).json()["results"]
    assert all(r["cc"] == "IN" for r in india)
    both = _client.get("/api/city-suggest", params={"q": "delhi", "market": "us"}).json()["results"]
    assert both[0]["cc"] == "IN" and both[0]["label"].endswith(", India")
    odd = _client.get("/api/city-suggest", params={"q": "jaipur", "market": "xx"}).json()["results"]
    assert odd[0]["name"] == "Jaipur"                                     # unknown market = India


def test_us_page_asks_for_us_places():
    html = open("pages/us-life-blueprint.html", encoding="utf-8").read()
    assert "/api/city-suggest?market=us&q=" in html
    assert 'placeholder="City (US or India)"' in html
