#!/usr/bin/env python3
"""Ski de fond dashboard. Run: python3 server.py  ->  http://localhost:8765

Standard library only. Sources, each cached and fetched independently so that one
failing never hides the others:
  - bulletin-enneigement.ne.ch  (Romandie ski de fond, per trail)
  - myvalleedejoux.ch           (Vallée de Joux, which the bulletin often lacks)
  - snow.myswitzerland.com      (Bernese Oberland, upper Valais..., per resort)
  - open-meteo.com              (weather)
"""
import html
import json
import pathlib
import re
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
CONFIG = json.loads((ROOT / "places.json").read_text())
PLACES = CONFIG["places"]
PHONES = json.loads((ROOT / "phones.json").read_text())
WEBCAMS = json.loads((ROOT / "webcams.json").read_text())
# Linked from the bulletin but gone (404 on 1 January 2027)
DEAD_WEBCAMS = {"http://webcam.lauberson.ch/webcam.jpg", "http://www.chasseral-snow.ch/photo/camera.jpg"}
MAX_WEBCAMS = 6
# Bulletin links (part of the URL) to cameras that webcams.json also has, under this name
SAME_WEBCAM = {
    "montreux.roundshot.com/pleiades": "Pléiades", "coldesmosses.roundshot": "Col des Mosses",
    "//lesmosses.roundshot": "Les Mosses", "leysin.roundshot.com/tobogganing": "Tobogganing Park",
    "gryon.roundshot": "Gryon - Frience", "tvgd.roundshot.com/bretaye": "Villars - Bretaye",
    "valleedejoux.roundshot": "Vallée de Joux", "stgeorge.ch/webcam": "St-George",
    "tete-de-ran.roundshot": "Tête de Ran", "lachauxdefonds.roundshot": "La Chaux-de-Fonds",
    "labrevine.roundshot": "La Brévine", "tailleres.roundshot": "Lac des Taillères", "alias=68873827b0823": "La Givrine",
}

BULLETIN = "https://bulletin-enneigement.ne.ch/app/eng1/f?p=103:5::::5:P5_CANTON:RSF"
JOUX = "https://www.myvalleedejoux.ch/info-neige-et-etat-des-pistes/"
SWISS = "https://snow.myswitzerland.com"

# Bulletin centres whose header has no skidefond.ch link: bulletin number -> places.json slug
SLUGS = {
    "120": "les-breuleux", "122": "les-genevez-franches-montagnes",
    "124": "saignelegier-franches-montagnes", "126": "mt-soleil-mt-crosin",
    "130": "les-pres-dorvin-chasseral", "132": "macolin", "142": "tavannes", "150": "bugnenets-savagnieres",
    "152": "la-vue-des-alpes-tete-de-ran", "154": "la-sagne",
    "156": "les-ponts-de-martel-la-tourne", "158": "les-aretes-les-foulets-la-chaux-de-fonds",
    "162": "sommartel-le-locle", "168": "la-brevine", "172": "les-cernets-les-verrieres",
    "174": "la-cote-aux-fees", "176": "creux-du-van-couvet",
}
CONDITIONS = {
    "Bonnes": "good", "Praticables": "fair", "Bonnes à praticables": "good–fair",
    "Praticables à bonnes": "fair–good", "Fermées": "closed",
    "Ouvert dès samedi": "opens Saturday", "n/c": "no report",
}
# Vallée de Joux sector -> (places.json slug, where its snow depth is measured)
JOUX_SECTORS = {
    "Amburnex": ("marchairuz", "Marchairuz"), "Grandes Roches": ("les-grandes-roches-le-brassus", "Grandes Roches"),
    "Fond de la Vallée": ("les-bioux", "Le Sentier"), "Mollendruz": ("mollendruz", None),
    "Charbonnières": ("les-charbonnieres-le-lieu", None),
}
ANNOUNCED = re.compile(r"\b(ré)?(ouverture|ouvert\w*|ouvrir\w*)\s+(\w+\s+)?(prévue?s?|dès)\b", re.I)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal ski page)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def number(s):
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return 0.0


def links(fragment):
    found = (html.unescape(u).strip() for u in re.findall(r'href="([^"]+)"', fragment))
    return [u for u in found if re.match(r"https?://", u)]


def parse_bulletin(page):
    centres = []
    blocks = re.split(r'<th[^>]*a-IRR-header--group[^>]*>', page)[1:]
    for block in blocks:
        head, _, body = block.partition("</th>")
        num = re.search(r"hidden\">(\d+)</span>", head)
        region = re.search(r'data-region="([^"]*)"', head)
        name = text(re.split(r"<a |&nbsp;", re.sub(r"^.*?</span>(<span[^>]*></span>)?", "", head, count=1))[0])
        if not num or not name:
            continue
        # Cell ids differ between the page's tables, so go by the column labels.
        # Two labels are blank: the map link (first) and the status dot (third).
        labels = [text(h) for h in re.findall(r'<th class="a-IRR-header [^>]*>(.*?)</th>', body, re.S)]
        trails = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            raw = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            if len(raw) != len(labels) or not text(raw[1]):
                continue
            cells = {label: c for label, c in zip(labels, raw) if label}
            stamp = None
            try:
                stamp = datetime.strptime(text(cells["Mise à jour"]), "%d.%m.%y %H:%M").isoformat()
            except ValueError:
                pass
            cond = text(cells["Conditions"])
            trails.append({
                "name": text(cells["Secteur"]),
                "open": "puce-verte" in raw[2],
                "known": "puce-" in raw[2],
                "condition": CONDITIONS.get(cond, cond),
                "remark": text(cells["Remarque"]),
                "classic": number(text(cells["Km Cl"])),
                "skating": number(text(cells["Km Sk"])),
                "updated": stamp,
                "lit": "lumiere.png" in cells["Secteur"],
                "map": next(iter(links(row)), None),
            })
        if not trails:
            continue
        slug = re.search(r"skidefond\.ch/centres/([^/\"]+)", head)
        slug = slug[1] if slug else SLUGS.get(num[1])
        opened = [t for t in trails if t["open"]]
        centres.append({
            "key": f"rsf:{slug or num[1]}",
            "name": name,
            "region": html.unescape(region[1]).replace("Ski de fond ", "") if region else "",
            "status": "open" if opened else "closed" if any(t["known"] for t in trails) else "unknown",
            "classic": round(sum(t["classic"] for t in opened), 1),
            "skating": round(sum(t["skating"] for t in opened), 1),
            "updated": max((t["updated"] for t in (opened or trails) if t["updated"]), default=None),
            "trails": trails,
            "webcams": [u for u, title in re.findall(r'href="\s*([^"]+?)\s*"[^>]*><img title="([^"]*)"', head, re.S)
                        if title == "webcam" and re.match(r"https?://", u)],
            "link": f"https://www.skidefond.ch/centres/{slug}/" if slug and slug not in ("macolin", "tavannes") else BULLETIN,
            "source": "Romandie ski de fond",
        })
    # Better a visible error than quietly dropping centres
    if len(centres) < max(1, 0.9 * len(blocks)):
        raise ValueError(f"bulletin page layout changed: read {len(centres)} of {len(blocks)} centres")
    return centres


def parse_joux(page):
    start = page.find('id="Bloc-ski-de-fond"')
    section = page[start:].split("</section>")[0] if start >= 0 else ""
    depths = re.findall(r'<th scope="row"[^>]*>([^<]*)</th>\s*<td[^>]*>\s*(\d+) cm', page)
    stamp = re.search(r"Mise à jour : (\d\d\.\d\d\.\d{4} \d\d:\d\d)", section)
    # Trails aren't split by style, only the network as a whole is
    style = {k: not re.search(rf"{k} :</span>\s*ferm", section, re.I) for k in ("Classique", "Skating")}
    centres = []
    for block in section.split("<h5")[1:]:
        title, _, body = block.partition("</h5>")
        title = text("<h5" + title)
        sector = next((v for k, v in JOUX_SECTORS.items() if k in title), None)
        km = re.search(r"\(([\d.,]+)/([\d.,]+) km", title)
        if not sector or not km:
            continue
        trails = []
        for card in body.split("bg-variant-1-surface-highlight")[1:]:
            spans = re.search(r'text-lg font-bold[^>]*>(.*?)<span[^>]*>\(([\d.,]+) km\)', card, re.S)
            state = re.search(r'text-xs font-semibold[^>]*>([^<]*)<', card)
            remark = re.search(r'whitespace-pre-line">(.*?)</span>', card, re.S)
            if not spans or not state:
                continue
            is_open = bool(re.match(r"(partiellement )?ouvert", text(state[1]), re.I))
            length = number(spans[2])
            trails.append({
                "name": f"{text(spans[1])} ({spans[2]} km)", "open": is_open, "known": True,
                "condition": "open" if is_open else "closed", "remark": text(remark[1]) if remark else "",
                "classic": length if is_open and style["Classique"] else 0.0,
                "skating": length if is_open and style["Skating"] else 0.0,
                "updated": None, "lit": False, "map": None,
            })
        opened = number(km[1])
        depth = next((int(cm) for place, cm in depths if sector[1] and sector[1] in place), None)
        centres.append({
            "key": "rsf:" + sector[0], "name": title.split(" (")[0], "region": "Jura vaudois",
            "status": "open" if opened > 0 or any(t["open"] for t in trails) else "closed",
            "classic": opened if style["Classique"] else 0.0, "skating": opened if style["Skating"] else 0.0,
            "updated": datetime.strptime(stamp[1], "%d.%m.%Y %H:%M").isoformat() if stamp else None,
            "trails": trails, "webcams": [], "measured": depth, "link": JOUX, "source": "Vallée de Joux",
        })
    if len(centres) < len(JOUX_SECTORS) or not all(c["trails"] for c in centres):
        raise ValueError("Vallée de Joux page layout changed")
    return centres


def parse_swiss(page):
    out = []
    for row in page.split('<tr class="FilterGridTable--row"')[1:]:
        row = row.split("</tr>")[0]
        link = re.search(r'href="(/snow_reports/[^/"]*?-(\d+)/)', row)
        name = re.search(r'role="heading">([^<]*)', row)
        if not link or not name or "ch:" + link[2] not in PLACES:
            continue
        info = re.search(r'FilterGridTable--info">([^<]*)', row)
        r = {"classic": 0.0, "skating": 0.0}
        total, states, conditions = 0.0, [], []
        facts = re.findall(r'QuickFacts--value">\s*([\d.]+)/([\d.]+) km.*?QuickStatus (\w+)"></span>\s*'
                           r"(Classic|Skating), ([^<]*)", row, re.S)
        for km, of, state, style, cond in facts:
            cond = cond.strip()
            total = max(total, float(of))
            states.append("open" if state == "open" else "unknown" if cond == "no info" else "closed")
            if state == "open":
                r[style.lower()] = float(km)
                conditions.append(cond)
        status = next((s for s in ("open", "closed") if s in states), "unknown")
        out.append({
            "key": "ch:" + link[2], "name": text(name[1]),
            "region": text(info[1]).rsplit(" – ", 1)[-1] if info else "",
            "status": status, **r, "total": total, "updated": None, "trails": [], "webcams": [],
            "condition": " / ".join(dict.fromkeys(conditions)),
            "link": SWISS + link[1], "source": "MySwitzerland",
        })
    return out


def load_swiss():
    def page(n):
        return fetch(f"{SWISS}/snow_reports/crosscountry/?p={n}&noidx=")

    first = page(1)
    last = max([int(n) for n in re.findall(r"crosscountry/\?p=(\d+)", first)] or [1])
    with ThreadPoolExecutor(4) as pool:
        pages = [first, *pool.map(page, range(2, min(last, 12) + 1))]
        found = {r["key"]: r for p in pages for r in parse_swiss(p)}
        if not found:
            raise ValueError("MySwitzerland page layout changed: no resorts found")

        # Only the resort's own page says when it last reported
        def stamp(r):
            try:
                m = re.search(r"Last update:\s*(\d\d\.\d\d\.\d{4}), (\d\d:\d\d)", fetch(r["link"]))
                if m:
                    r["updated"] = datetime.strptime(" ".join(m.groups()), "%d.%m.%Y %H:%M").isoformat()
            except OSError:
                pass

        list(pool.map(stamp, [r for r in found.values() if r["status"] == "open"]))
    return list(found.values())


def load_weather():
    keys = list(PLACES)
    spots = [PLACES[k].get("wx") or (PLACES[k]["lat"], PLACES[k]["lng"]) for k in keys]
    query = urllib.parse.urlencode({
        "latitude": ",".join(str(s[0]) for s in spots),
        "longitude": ",".join(str(s[1]) for s in spots),
        "current": "temperature_2m,weather_code,wind_speed_10m,snow_depth",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,snowfall_sum,rain_sum,wind_gusts_10m_max",
        "timezone": "Europe/Zurich", "forecast_days": 4,
    }, safe=",")
    data = json.loads(fetch("https://api.open-meteo.com/v1/forecast?" + query))
    return {k: {"elevation": d["elevation"], "current": d["current"], "daily": d["daily"]}
            for k, d in zip(keys, data, strict=True)}


class Source:
    """Cached loader that keeps serving the last good data if a refresh fails."""

    def __init__(self, name, load, ttl):
        self.name, self.load, self.ttl = name, load, ttl
        self.data, self.fetched, self.tried, self.error = None, 0, 0, None
        self.lock = threading.Lock()

    def get(self, force=False):
        with self.lock:
            # Never hit a site more than once a minute, even on forced refresh or errors
            wait = 60 if force or self.error else self.ttl
            if time.time() - self.tried >= wait:
                self.tried = time.time()
                try:
                    self.data, self.error, self.fetched = self.load(), None, time.time()
                except Exception as e:
                    traceback.print_exc()
                    self.error = f"{type(e).__name__}: {e}"
            return self.data

    def state(self):
        return {"name": self.name, "error": self.error, "fetched": self.fetched or None}


SOURCES = [
    Source("Romandie bulletin", lambda: parse_bulletin(fetch(BULLETIN)), 15 * 60),
    Source("Vallée de Joux", lambda: parse_joux(fetch(JOUX)), 15 * 60),
    Source("MySwitzerland", load_swiss, 30 * 60),
    Source("Weather", load_weather, 30 * 60),
]


def webcams(key, linked):
    """The centre's own choice of webcams, then the nearest public ones."""
    linked = [u for u in linked if u not in DEAD_WEBCAMS]
    names = [next((n for part, n in SAME_WEBCAM.items() if part in u), None) for u in linked]
    unnamed = names.count(None)
    own, i = [], 0
    for url, name in zip(linked, names):
        if not name:
            i += 1
            name = f"Webcam {i}" if unnamed > 1 else "Webcam"
        own.append({"name": name, "url": url})
    nearby = [w for w in WEBCAMS.get(key, []) if w["name"] not in names]
    return own + nearby[:max(0, MAX_WEBCAMS - len(own))]


def payload(force=False):
    with ThreadPoolExecutor(4) as pool:
        romandie, joux, swiss, weather = pool.map(lambda s: s.get(force), SOURCES)
    merged = {c["key"]: c for c in romandie or []}
    for c in joux or []:
        known = merged.get(c["key"])
        if not known or known["status"] == "unknown":
            merged[c["key"]] = {**c, "name": known["name"], "webcams": known["webcams"]} if known else c
    centres = []
    for c in [*merged.values(), *(swiss or [])]:
        soon = next((t["remark"] or t["condition"] for t in c["trails"]
                     if t["condition"].startswith("opens") or ANNOUNCED.search(t["remark"])), None)
        c = {**c, "announced": soon if c["status"] == "closed" else None}
        place = PLACES.get(c["key"], {})
        centres.append({**c, "lat": place.get("lat"), "lng": place.get("lng"), "min": place.get("min"),
                        "km": place.get("km"), "note": place.get("note", ""), "phone": PHONES.get(c["key"]),
                        "webcams": webcams(c["key"], c["webcams"]),
                        "spot": place.get("wx") or [place.get("lat"), place.get("lng")],
                        "weather": (weather or {}).get(c["key"])})
    return {"home": CONFIG["home"], "centres": centres, "sources": [s.state() for s in SOURCES]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            self.reply(200, "text/html; charset=utf-8", (ROOT / "index.html").read_bytes())
        elif url.path == "/data.json":
            body = json.dumps(payload("force" in url.query), ensure_ascii=False).encode()
            self.reply(200, "application/json; charset=utf-8", body)
        else:
            self.reply(404, "text/plain", b"Not found")

    def reply(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Ski de fond: http://localhost:{PORT}")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
