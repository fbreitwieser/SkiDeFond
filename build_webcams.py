#!/usr/bin/env python3
"""Regenerate webcams.json: up to six webcams near each place, from Swiss Tourism's map.

Usage: python3 build_webcams.py   (after adding a place, or once a season)
Each link is the camera's latest picture. The bulletin's own webcam links come first
on the page, followed by these.
"""
import json
import math
import pathlib
import urllib.request

LIST = "https://www.guidle.com/m_ekUNmn/Schweiz-Tourismus/Webcams/?language=en"
MAX_KM, MAX_CAMS = 4, 6
# Good cameras a bit further from the place's own coordinates
ALSO = {"rsf:le-cret-les-paccots": [889384810], "rsf:verbier-val-de-bagnes": [982134967, 853220547],
        "rsf:lauberson": [354906025], "ch:395": [839350035]}
# Harder Kulm above Interlaken, Gstaad airport, lakes at Faulensee and Brienz
SKIP = {853219689, 853219070, 1090488231, 695966479}
# Second listing of a camera that is already there
SKIP_NAMES = {"Bougnonne"}
ROOT = pathlib.Path(__file__).resolve().parent


def km(a, b):
    r = math.pi / 180
    return 6371 * math.hypot((b[0] - a[0]) * r, (b[1] - a[1]) * r * math.cos(a[0] * r))


def main():
    req = urllib.request.Request(LIST, headers={"User-Agent": "Mozilla/5.0 (personal ski page)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        offers = [o for o in json.load(r)["offers"] if o.get("latitude") and o.get("url")]
    places = json.loads((ROOT / "places.json").read_text())["places"]
    out = {}
    for key, p in places.items():
        here = p.get("wx") or (p["lat"], p["lng"])
        near = sorted((km(here, (float(o["latitude"]), float(o["longitude"]))), o["id"], o) for o in offers)
        cams, seen = [], set()
        for dist, cid, o in near:
            name = " ".join(o["title"].split())
            if cid in SKIP or name in SKIP_NAMES or name in seen or not (dist <= MAX_KM or cid in ALSO.get(key, [])):
                continue
            seen.add(name)
            cams.append({"name": name, "km": round(dist, 1), "url": o["url"].replace("/tr:n-small/", "/")})
        if cams:
            out[key] = cams[:MAX_CAMS]
    (ROOT / "webcams.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(len(out), "places with webcams; none near:", sorted(set(places) - set(out)))


if __name__ == "__main__":
    main()
