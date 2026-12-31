# Data licences

## IANA time zone database, releases 2015a to 2026f

- **From:** https://data.iana.org/time-zones/releases/ (65 `tzdata` files)
- **Fetched:** 2026-12-31, with `scripts/get_releases.sh`, one file a second. The site's robots.txt allows it.
- **Licence, quoted from the `LICENSE` file inside release 2026f:** "Unless specified below, all files in the tz code and data (including this LICENSE file) are in the public domain." The exceptions are three code files (`date.c`, `newstrftime.3`, `strftime.c`), which are not used here.
- **In this repo:**
  - `src/zonedrift/history.json.gz`: each place's clock from 2014 to 2037 in each release, compiled with `zic` by `scripts/build_history.py`. It also has the country names and place comments from `iso3166.tab` and `zone.tab`.
  - `src/zonedrift/news.txt.gz`: the releases' own notes (`NEWS`) back to 2015a, text unchanged.
  - The 25 MB of original files are not in the repo.

## Sample calendar

`src/zonedrift/samples/calendar.ics` is made up for this project. It names no real person or meeting. MIT, like the code.
