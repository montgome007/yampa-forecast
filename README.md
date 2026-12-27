# yampa-forecast

Hourly weather readings and forecasts for Steamboat, Hayden, Oak Creek, Yampa and Clark, collected to test and improve a local 10-day forecast.

- `collect.py` gathers the data. GitHub runs it every hour (see the Actions tab).
- `data/obs` holds sensor readings and `data/forecasts` holds what each forecast said, so the two can be compared.
- `score.py` compares each saved forecast with what happened. Results are in `scores`.
- `ours.py` makes our own forecast every 6 hours for Steamboat and Hayden, and `public/forecast.json` is what the web page shows.

Forecast data: Open-Meteo.com (CC BY 4.0), from NOAA, ECMWF and Environment Canada. Airport history: Iowa Environmental Mesonet.

`site/weather.js` and `site/snow.js` are the live code for yampavalleyguides.com/weather and /snow. A change here reaches the site within minutes, so test first.
