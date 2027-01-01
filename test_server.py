"""Live check of the scrapers, run when something looks off: python3 test_server.py"""
import re
import sys

sys.argv = ["server.py"]
import server

page = server.fetch(server.BULLETIN)
centres = server.parse_bulletin(page)
blocks = len(re.findall(r'<th[^>]*a-IRR-header--group', page))
green = sum(t["open"] for c in centres for t in c["trails"])
print(f"Bulletin: {len(centres)} of {blocks} centres, {sum(len(c['trails']) for c in centres)} trails, {green} open")
assert len(centres) == blocks
print("  without coordinates:", [c["name"] for c in centres if c["key"] not in server.PLACES])

page = server.fetch(server.JOUX)
joux = server.parse_joux(page)
print("Joux:", [(c["key"], c["status"], len(c["trails"]), c["measured"]) for c in joux])
# The same page with one trail opened must read as open
fake = page.replace("Skating :</span> fermé", "Skating :</span> ouvert").replace("(0/49 km", "(1/49 km")
at = fake.index("Piste débutant")
fake = fake[:at] + re.sub(r">Fermé<", ">Ouvert<", fake[at:], count=1)
m = next(c for c in server.parse_joux(fake) if c["key"] == "rsf:mollendruz")
if "(0/49 km" in page and "Skating :</span> fermé" in page:
    assert (m["status"], m["skating"], m["classic"], m["trails"][0]["open"]) == ("open", 1.0, 0.0, True), m

swiss = server.load_swiss()
print(f"MySwitzerland: {len(swiss)} resorts, missing:", {k for k in server.PLACES if k[:3] == "ch:"} - {r["key"] for r in swiss})
data = server.payload()
print("Status:", {s: sum(c["status"] == s for c in data["centres"]) for s in ("open", "closed", "unknown")})
print("Announced:", [(c["name"], c["announced"][:90]) for c in data["centres"] if c["announced"]])
assert not [s for s in data["sources"] if s["error"]], data["sources"]
print("OK")
