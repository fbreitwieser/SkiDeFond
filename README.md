# Ski de fond

Open cross-country ski areas in western Switzerland: trail status, drive time from a place you choose, and weather.

    python3 server.py        # then open http://localhost:8765

Python standard library only.

- The GitHub Pages site (branch `gh-pages`) is built and pushed by a timer on a server, because the Romandie bulletin refuses connections from GitHub's own runners: `python3 build_site.py OUTDIR [URL of the previous build]`. A `file://` URL works too.
- `places.json`: coordinates, and drive times from the default home. To change it, edit `HOME` in `build_places.py` and run it.
- `phones.json`: the office to call for each place, collected by hand on 1 January 2027 from the places' own sites and MySwitzerland.
- `webcams.json`: webcams near each place, shown after the ones the bulletin links. Refresh with `python3 build_webcams.py`.
- `python3 test_server.py`: checks the scrapers against the live sites.

Unofficial. Data: Romandie ski de fond, Vallée de Joux Tourisme, MySwitzerland, Open-Meteo, OSRM, swisstopo.
