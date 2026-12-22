"""Build gazetteer_us.json.gz: the US birth-place list for the /us/ pages' city search.

Source: the GeoNames "cities1000" set bundled in the geonamescache package (already a production dependency,
requirements.txt). Every US place with population >= 1 000 in the 50 states + DC, each with real lat/lon and its own
IANA timezone (America/Phoenix, America/Indiana/..., Pacific/Honolulu...), so gazetteer.tz_offset_hours() gives the
right UTC offset for the birth date, daylight saving and its history included.

Run once (no network), from the repo root:
    python tools/build_gazetteer_us.py
Output rows are compact lists:
    [geonameid, name, lat, lon, population, state_code, tz]
GeoNames' alternate names are left out: for US places they are mostly foreign spellings that would only add noise to
the dropdown. Common nicknames (NYC, LA, SF, DC...) are a short curated list in gazetteer.py instead.
"""
import gzip
import json
import os
import sys

from geonamescache import GeonamesCache

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gazetteer_us.json.gz")
MIN_POP = 1000


def build():
    gc = GeonamesCache(min_city_population=MIN_POP)
    states = gc.get_us_states()
    rows = []
    for c in gc.get_cities().values():
        if c.get("countrycode") != "US" or c.get("admin1code") not in states or not c.get("timezone"):
            continue
        rows.append([c["geonameid"], c["name"], round(float(c["latitude"]), 4), round(float(c["longitude"]), 4),
                     int(c.get("population") or 0), c["admin1code"], c["timezone"]])
    rows.sort(key=lambda r: (-r[4], r[0]))
    data = json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    with open(OUT, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:   # mtime=0: same input, same bytes
        f.write(data)
    return len(rows)


if __name__ == "__main__":
    n = build()
    print(f"wrote {n} US places to {OUT}", file=sys.stderr)
