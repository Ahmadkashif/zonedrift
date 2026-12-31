# zonedrift

Many programs save a meeting as one fixed moment in UTC, so when a country changes its clock rules the meeting rings at the wrong hour. zonedrift finds those meetings in a calendar file or table, and names the change that moved each one.

![The demo page: four of six meetings will ring at the wrong hour](demo/screenshot.png)

## Quick start

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv run zonedrift demo                                   # a made-up calendar and the replay, writes demo/index.html
uv run zonedrift check calendar.ics                     # from today, for two years
uv run zonedrift check bookings.csv --saved-with 2026-01-15
uv run zonedrift changes 2026-01-01                     # places whose clocks changed since a day
```

```text
MOVED  Clinic visit, Winnipeg
       meant for   2026-11-20 08:30, America/Winnipeg
       will ring   09:30 there, 1 hour late
       save again  2026-11-20 13:30 UTC instead of 2026-11-20 14:30 UTC
       settled by  release 2026e of 2026-09-29: "Manitoba moves to permanent -05 on 2026-10-31."
```

A table needs the columns `start` (local time) and `zone`. `title`, `saved` (the day it was saved) and `utc` (the moment that was saved) are optional. With `utc`, the tool checks the saved moment itself. Without it, the tool works out what a program would have saved that day.

A calendar file already holds the local time and the place, so a program that reads it fresh with new rules gets it right. The report tells you about copies: servers, reminders, and other people's calendars that turned it into UTC when it was saved.

## How it works

The time zone database is the list of clock rules that most computers use. zonedrift carries what 65 releases of it, 2015a to 2026f, said about every place's clock from 2014 to 2037. That fits in 41 KB, because most clocks don't change between releases.

For each event it takes the release that was newest on the day it was saved, turns the local time into a UTC moment, and does the same with the newest release. If the two differ, the event moved. It then walks through the releases between them to find the one that settled it, and picks the sentence about that place from the release's notes.

There is no language model and no learning.

## Measured results

**The replay.** One made-up meeting every Tuesday at 09:00 in each of 418 places, January 2016 to December 2026, each saved 365 days ahead. The releases and their dates are real. "Wrong" means wrong by the newest release.

| Checked again | Wrong meetings, of 235,696 | Places |
|---|---|---|
| Never | 2,757 (1.17%) | 61 |
| Once a year | 1,753 (0.74%) | 51 |
| Every 90 days | 954 (0.40%) | 29 |
| Every 30 days | 775 (0.33%) | 20 |
| Every 7 days | 724 (0.31%) | 14 |
| Every day | 712 (0.30%) | 7 |

Most meetings are fine: 357 of the 418 places had none wrong. The last 712 can't be fixed by checking, because the release came out after the meeting. 693 of them are at three research stations in the Antarctic region.

**Against simpler checks.** Meetings saved on 1 February or 1 August, 2015 to 2025, with one check 182 days later, for the 26 weeks that follow. 2,317 of 235,872 were wrong by the newest release.

| Way to check | Wrong ones found | False alarms |
|---|---|---|
| zonedrift | 966 | 42 |
| Compare the two clocks on the day of the check only | 639 | 505 |
| Flag every meeting in a zone whose data changed | 1,013 | 6,111 |

zonedrift missed 1,351 here because the news came after the check, or a forecast in the data changed again. Its 42 false alarms are changes that were later taken back. Flagging everything finds 47 more, by luck: the news about those also came later.

**Notice.** 131 times, a release changed a place's future clock. 16 came out on or after the first day they touched, and 25 more gave a week or less.

**The arithmetic.** On 284,220 random local times in 8 releases, half of them close to a clock change, it gave the same moment as Python's own `zoneinfo` every time. On 3,000 random repeat rules it gave the same days as `python-dateutil`. Both need to be exact, so any other result would be a bug.

**The explanations.** I read the sentence picked for each of the 131 changes. 130 explain the change. One (Ojinaga, release 2022f) is about the right country but not that town. The picking rules were written while looking at these same releases, so expect more misses in future ones.

Run it again with `uv run python scripts/replay.py`. The results are in [`study/replay.json`](study/replay.json).

## Limits

- It knows clock changes up to release 2026f of 27 October 2026. For a newer release, run `scripts/get_releases.sh` and `scripts/build_history.py`, which needs `zic`.
- It assumes that a program had the newest release on the day an event was saved. Many computers are weeks or months behind. If you know the release, use `--saved-with`.
- For calendar files it uses the day of the last change as the day of saving. An edit to the title also counts as a change.
- Repeat rules it reads: every day, week, month or year, with an interval, a count, an end, weekdays, and rules such as "last Friday". Others are listed as not read.
- When a zone is split in two, it can only say that a newer zone may fit better. It doesn't know the town.
- The replay counts every place once, however many people live there. It is not the share of real meetings that go wrong.

## Data sources

IANA time zone database, https://data.iana.org/time-zones/releases/, public domain. See [DATA_LICENSES.md](DATA_LICENSES.md). The sample calendar is made up.

Code: MIT.
