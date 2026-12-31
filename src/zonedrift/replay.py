"""Replay eleven years of releases: how often would a meeting saved a year ahead have rung at the wrong hour?

One meeting every Tuesday at 09:00 in each of the database's places, saved as a UTC time 365 days before.
The newest release says what the clocks really did. The meetings are made up. The releases and their dates are real.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta

from .history import History, load, seconds

FIRST_TUESDAY, LAST_TUESDAY = date(2016, 1, 26), date(2026, 12, 29)
HABITS = {"never": None, "once a year": 365, "every 90 days": 90, "every 30 days": 30, "every 7 days": 7, "every day": 1}


def tuesdays():
    day = FIRST_TUESDAY
    while day <= LAST_TUESDAY:
        yield day
        day += timedelta(days=7)


def habits(h: History) -> dict:
    """Wrong meetings left by each habit of checking again. A check on the day before still counts."""
    newest, days = len(h.releases) - 1, list(tuesdays())
    origin = date(2015, 1, 1)
    wrong, total, per_zone, sizes = Counter(), 0, {k: Counter() for k in HABITS}, Counter()
    for zone in h.places:
        truth = h.clock(newest, zone)
        for day in days:
            made, wall = day - timedelta(days=365), datetime.combine(day, time(9))
            if h.clock(h.on(made), zone) is None:
                continue
            total += 1
            right, moment = truth.moment(wall)[0], {}
            for habit, every in HABITS.items():
                last = made
                if every:
                    n = ((day - timedelta(days=1)) - origin).days // every * every
                    last = max(made, origin + timedelta(days=n))
                r = h.on(last)
                if r not in moment:
                    moment[r] = h.clock(r, zone).moment(wall)[0]
                if moment[r] != right:
                    wrong[habit] += 1
                    per_zone[habit][zone] += 1
                    if habit == "never":
                        sizes[abs(moment[r] - right) // 60] += 1
    return {"meetings": total, "zones": len(h.places), "wrong": {k: wrong[k] for k in HABITS}, "zones_hit": {k: len(per_zone[k]) for k in HABITS},
            "minutes": {str(k): n for k, n in sorted(sizes.items())}, "worst": per_zone["never"].most_common(12)}


def shortcuts(h: History) -> dict:
    """Ways to pick out the wrong meetings at one check, half a year after they were saved.

    Meetings are up to half a year ahead at the check. Wrong means wrong by the newest release, so news that came later counts as missed.
    """
    out = {k: Counter() for k in ("zonedrift", "flag zones whose clock differs on the day of the check", "flag every meeting in a zone whose data changed", "never check")}
    truth_wrong = total = 0
    newest = len(h.releases) - 1
    for year in range(2015, 2026):
        for made in (date(year, 2, 1), date(year, 8, 1)):
            seen = made + timedelta(days=182)
            old, new = h.on(made), h.on(seen)
            ahead = [d for d in tuesdays_from(seen, 26)]
            for zone in h.places:
                a, b, c = h.clock(old, zone), h.clock(new, zone), h.clock(newest, zone)
                if a is None:
                    continue
                noon = seconds(datetime.combine(seen, time(12)))
                today, changed = a.offset(noon) != b.offset(noon), a is not b
                for day in ahead:
                    wall = datetime.combine(day, time(9))
                    saved = a.moment(wall)[0]
                    wrong = saved != c.moment(wall)[0]
                    total += 1
                    truth_wrong += wrong
                    for name, flag in zip(out, (saved != b.moment(wall)[0], today, changed, False)):
                        out[name][(flag, wrong)] += 1
    return {"meetings": total, "wrong": truth_wrong, "found": {k: {"found": c[True, True], "missed": c[False, True], "false alarms": c[True, False]} for k, c in out.items()}}


def tuesdays_from(day: date, n: int):
    day += timedelta(days=(1 - day.weekday()) % 7 or 7)
    return (day + timedelta(days=7 * i) for i in range(n))


def touched(h: History, r: int, zone: str, days: range = range(1, 731)) -> list[int]:
    """The days after release r (as numbers) when 09:00 in this place is another moment than release r - 1 said."""
    a, b = h.clock(r - 1, zone), h.clock(r, zone)
    if a is None or b is None or a is b:
        return []
    morning = datetime.combine(h.releases[r].day, time(9))
    return [n for n in days if a.moment(morning + timedelta(days=n))[0] != b.moment(morning + timedelta(days=n))[0]]


def warnings(h: History) -> list[dict]:
    """Every change to a place's future clock: the release, the first day it touched, and the days between.

    The first day can be before the release, up to 60 days back. Then the notice is zero or below.
    """
    out = []
    for r in range(1, len(h.releases)):
        for zone in h.places:
            if not touched(h, r, zone):
                continue
            n = touched(h, r, zone, range(-60, 731))[0]
            wall = datetime.combine(h.releases[r].day + timedelta(days=n), time(9))
            minutes = (h.clock(r - 1, zone).moment(wall)[0] - h.clock(r, zone).moment(wall)[0]) // 60
            out.append({"release": h.names[r], "day": h.releases[r].day.isoformat(), "zone": zone, "first": wall.date().isoformat(), "notice": n, "minutes": minutes, "why": h.why(r, zone)})
    return out


def run() -> dict:
    h = load()
    return {"habits": habits(h), "shortcuts": shortcuts(h), "warnings": warnings(h), "releases": [h.names[0], h.names[-1], len(h.names)]}
