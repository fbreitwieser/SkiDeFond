#!/usr/bin/env python3
"""Write the static site: python3 build_site.py OUTDIR [URL of the previous build]

With a URL (file:// works), a source that fails this time keeps the data from there,
and the page says how old it is.
"""
import json
import pathlib
import shutil
import sys

out, live = pathlib.Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None
sys.argv = sys.argv[:1]
import server  # noqa: E402  (reads sys.argv)

if live:
    try:
        last = json.loads(server.fetch(live.rstrip("/") + "/state.json"))
        for s in server.SOURCES:
            if s.name in last:
                s.data, s.fetched = last[s.name]["data"], last[s.name]["fetched"]
    except (OSError, ValueError) as e:
        print("No previous data:", e)

data = server.payload()
for s in server.SOURCES:
    print(f"{s.name}: {s.error or 'ok'}")
if not data["centres"]:
    sys.exit("No trail data at all: leaving the published site as it is")

out.mkdir(parents=True, exist_ok=True)
# Without the source's mode: in the Nix store it is read-only, which would block the next build
(out / "index.html").unlink(missing_ok=True)
shutil.copyfile(server.ROOT / "index.html", out / "index.html")
(out / "data.json").write_text(json.dumps(data, ensure_ascii=False))
(out / "state.json").write_text(json.dumps(
    {s.name: {"data": s.data, "fetched": s.fetched} for s in server.SOURCES if s.data}, ensure_ascii=False))
