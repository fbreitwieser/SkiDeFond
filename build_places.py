#!/usr/bin/env python3
"""Regenerate places.json: coordinates of every centre + drive time from HOME.

Only needed if you move house or a new centre appears. Usage: python3 build_places.py
"""
import html
import json
import pathlib
import re
import urllib.parse
import urllib.request

HOME = {"name": "Vevey", "lat": 46.4628, "lng": 6.8432}

# Left out on purpose: Andermatt, Langis, Melchsee-Frutt (over 3h in winter; the router would use closed passes).
# MySwitzerland stations outside the Romandie bulletin: id -> (swisstopo search, access note)
SWISS = {
    "227": ("Gstaad", ""), "395": ("Rougemont", ""), "384": ("Sparenmoos Zweisimmen", ""),
    "226": ("Jaunpass", ""), "94": ("Lenk im Simmental", ""), "96": ("Kandersteg", ""),
    "102": ("Adelboden", ""), "336": ("Unter dem Birg", "Last stretch by cable car"),
    "101": ("Aeschiried", ""), "98": ("Elsigbach", "Last stretch by cable car"),
    "97": ("Habkern", ""), "275": ("Gadmen", ""), "225": ("Hohfluh Hasliberg", ""),
    "228": ("Grindelwald", ""), "93": ("Stechelberg", "Car-free resort: last stretch by cable car"),
    "100": ("Axalp", ""), "188": ("Col du Pillon", "Last stretch by cable car"),
    "272": ("Münster VS", ""), "83": ("Leukerbad", ""), "143": ("Les Collons", ""),
    "139": ("Haute-Nendaz", ""), "140": ("Grimentz", ""), "175": ("Saas-Grund", ""),
    "176": ("Saas-Fee", "Car-free village: park at the entrance"), "270": ("Saas-Almagell", ""),
    "178": ("Wiler (Lötschen) VS", ""), "88": ("Bürchen", ""), "145": ("Anzère", ""),
    "257": ("Vichères", ""), "367": ("Simplon Dorf", ""),
    "183": ("Mörel VS", "Car-free resort: last stretch by cable car"),
    "107": ("Sörenberg", ""), "73": ("Engelberg", ""), 
    
}

# Names the search gets wrong
PINNED = {"Rougemont": (46.4885, 7.2050), "Grindelwald": (46.6243, 8.0360),
          "Engelberg": (46.8210, 8.4013), "Sparenmoos Zweisimmen": (46.5509, 7.3390)}
# Where the skiing is, when that isn't where you park: used for the weather only
ON_SNOW = {"336": (46.4483, 7.5658), "98": (46.5223, 7.6343), "93": (46.5590, 7.8930),
           "188": (46.3270, 7.2050), "183": (46.3780, 8.0270)}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal ski page)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def main():
    places = {}
    page = html.unescape(get("https://www.skidefond.ch/centres/"))
    for m in re.finditer(r'\{"ID":\d+', page):
        o = json.JSONDecoder().raw_decode(page[m.start():])[0]
        slug = o["permalink"].rstrip("/").rsplit("/", 1)[1]
        places["rsf:" + slug] = {"lat": round(o["lat"], 5), "lng": round(o["lng"], 5), "label": o["name"]}
    # Missing from skidefond.ch's centre list
    places["rsf:macolin"] = {"search": "Magglingen/Macolin"}
    places["rsf:tavannes"] = {"search": "Tavannes"}
    for sid, (query, note) in SWISS.items():
        p = places["ch:" + sid] = {"note": note}
        if query in PINNED:
            p["lat"], p["lng"] = PINNED[query]
            p["label"] = query
        else:
            p["search"] = query
        if sid in ON_SNOW:
            p["wx"] = ON_SNOW[sid]

    for key, p in places.items():
        if "search" in p:
            q = urllib.parse.urlencode({"searchText": p.pop("search"), "type": "locations",
                                        "origins": "gazetteer", "sr": 4326, "limit": 20})
            hits = [r["attrs"] for r in json.loads(get("https://api3.geo.admin.ch/rest/services/api/SearchServer?" + q))["results"]]
            # Prefer an actual settlement ("Ort") over a mountain hut, ski lift, etc.
            a = next((h for h in hits if "Ort</i>" in h["label"]), hits[0] if hits else None)
            if not a:
                print("NOT FOUND", key)
                continue
            p.update(lat=round(a["lat"], 5), lng=round(a["lon"], 5), label=re.sub(r"<[^>]+>", "", a["label"]))

    keys = [k for k in places if "lat" in places[k]]
    places = {k: places[k] for k in keys}
    pts = [HOME] + [places[k] for k in keys]
    coords = ";".join(f"{p['lng']},{p['lat']}" for p in pts)
    t = json.loads(get(f"https://router.project-osrm.org/table/v1/driving/{coords}?sources=0&annotations=duration,distance"))
    for i, k in enumerate(keys, 1):
        places[k]["min"] = round(t["durations"][0][i] / 60)
        places[k]["km"] = round(t["distances"][0][i] / 1000)
        places[k]["snap_m"] = round(t["destinations"][i]["distance"])
    for k in keys:
        p = places[k]
        print(f"{k:55} {p['label'][:45]:45} {p['lat']},{p['lng']} {p['min']}min {p['km']}km snap {p.pop('snap_m')}m")
    out = pathlib.Path(__file__).with_name("places.json")
    out.write_text(json.dumps({"home": HOME, "places": places}, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
