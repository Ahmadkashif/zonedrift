"""Compare what was saved with what the clocks will really do."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .events import Event
from .history import FIRST, LAST, History

MOVED, SAME, UNSURE = "moved", "same", "can't tell"


@dataclass(frozen=True)
class Drift:
    event: Event
    wall: datetime  # the hour people meant
    status: str
    shows: datetime | None = None  # what the clock on the wall shows at the saved moment
    saved: int | None = None  # the saved moment, in UTC seconds
    right: int | None = None  # the moment it should be
    release: str = ""  # the release that settled it
    told: str = ""  # that release's day
    why: str = ""
    note: str = ""

    @property
    def minutes(self) -> int:
        """How late the saved moment is on the wall clock. Early is below zero."""
        return round((self.shows - self.wall).total_seconds() / 60) if self.shows else 0


def drift(history: History, event: Event, wall: datetime, new: int, old: int | None = None) -> Drift:
    """One time of one event. `old` is the release it was saved with, if the file doesn't give the moment or the day."""
    if not FIRST <= wall <= LAST:
        return Drift(event, wall, UNSURE, note="the history here covers 2014 to 2037")
    clock = history.clock(new, event.zone)
    if clock is None:
        return Drift(event, wall, UNSURE, note=f"{event.zone} is not in release {history.names[new]}")
    right, happens = clock.moment(wall)
    note = {"once": "", "twice": "the clocks go back over this hour, so it happens twice. The first is used", "never": "the clocks jump over this hour, so it never shows on the wall"}[happens]
    if event.made is not None and old is None:
        old = min(history.on(event.made), new)
    if event.utc is not None:
        saved = event.utc
        if old is None:
            found = [r for r in range(new + 1) if (c := history.clock(r, event.zone)) and c.moment(wall)[0] == saved]
            if saved != right and not found:
                return Drift(event, wall, UNSURE, clock.shows(saved), saved, right, note="the saved UTC time and the local time never matched in any release since 2015")
            old = found[-1] if found else new
    else:
        if old is None:
            return Drift(event, wall, UNSURE, right=right, note="the file doesn't say when it was saved. Use --saved-with")
        before = history.clock(old, event.zone)
        if before is None:
            return Drift(event, wall, UNSURE, right=right, note=f"{event.zone} was not in release {history.names[old]}")
        saved = before.moment(wall)[0]
    apart = history.splits(event.zone, wall, old, new)
    if apart:
        note = (note + ". " if note else "") + f"if the place is in the area of {' or '.join(apart)}, use that zone. It is newer than this event and has another time"
    if saved == right:
        return Drift(event, wall, SAME, wall if happens != "never" else clock.shows(saved), saved, right, note=note)
    steps = history.steps(event.zone, wall, old, new)
    step = next((r for r, moment in reversed(steps) if moment == right), None)
    release = history.releases[step] if step is not None else None
    return Drift(event, wall, MOVED, clock.shows(saved), saved, right, release.name if release else "", release.day.isoformat() if release else "", history.why(step, event.zone) if step is not None else "", note)


def check(history: History, events: list[Event], new: int, old: int | None = None, after: datetime = FIRST, until: datetime = LAST) -> list[list[Drift]]:
    """The drift of every event, one list for each event with an entry for each time it happens in the period."""
    out = []
    for e in events:
        times = [t for t in (e.repeats or (e.wall,)) if after <= t <= until]
        if times:
            out.append([drift(history, e, t, new, old) for t in times])
    return out


def utc(moment: int) -> str:
    return (datetime(1970, 1, 1) + timedelta(seconds=moment)).strftime("%Y-%m-%d %H:%M UTC")
