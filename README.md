# Ski de fond

Open cross-country ski areas in western Switzerland: trail status, drive time from a place you choose, and weather.

    python3 server.py        # then open http://localhost:8765

Python standard library only.

- `.github/workflows/publish.yml` rebuilds the GitHub Pages site every 30 minutes from November to April. GitHub pauses scheduled workflows after 60 days without repository activity: re-enable it in the Actions tab each autumn.
- `places.json`: coordinates, and drive times from the default home. To change it, edit `HOME` in `build_places.py` and run it.
- `python3 test_server.py`: checks the scrapers against the live sites.

Unofficial. Data: Romandie ski de fond, Vallée de Joux Tourisme, MySwitzerland, Open-Meteo, OSRM, swisstopo.
