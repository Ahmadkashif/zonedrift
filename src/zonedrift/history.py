"""What every zone's clock did, or was going to do, in each release of the time zone database since 2015."""
from __future__ import annotations

import gzip
import json
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cache, cached_property
from importlib.resources import files

EPOCH = datetime(1970, 1, 1)
FIRST, LAST = datetime(2014, 1, 2), datetime(2037, 12, 31)


def seconds(wall: datetime) -> int:
    return int((wall - EPOCH).total_seconds())


class Clock:
    """One zone's offsets from UTC, as one release gives them."""

    def __init__(self, line: list[list]):
        self.line = line
        self.starts = [t for t, _, _ in line]

    def offset(self, utc: int) -> int:
        return self.line[max(0, bisect_right(self.starts, utc) - 1)][1]

    def shows(self, utc: int) -> datetime:
        """The time on the wall at a moment."""
        return EPOCH + timedelta(seconds=utc + self.offset(utc))

    def moment(self, wall: datetime) -> tuple[int, str]:
        """The moment the wall shows this time, and whether it happens "once", "twice" or "never".

        Twice: the first of the two. Never: the clocks jump over it, so it is read with the offset from before the jump.
        """
        local = seconds(wall)
        found = sorted({local - o for o in {o for _, o, _ in self.line} if self.offset(local - o) == o})
        if found:
            return found[0], "once" if len(found) == 1 else "twice"
        before = self.offset(local - 86400 - self.line[0][1])
        for i in range(1, len(self.line)):
            start, new, _ = self.line[i]
            old = self.line[i - 1][1]
            if start + old <= local < start + new:
                before = old
        return local - before, "never"


@dataclass(frozen=True)
class Release:
    name: str
    day: date
    zones: dict[str, int]


class History:
    def __init__(self, raw: dict, news: str):
        self.places, self.hints, self.news = raw["places"], raw["hints"], news
        self._clocks = [Clock(line) for line in raw["lines"]]
        self.releases: list[Release] = []
        now: dict[str, int] = {}
        for r in raw["releases"]:
            now = {z: i for z, i in {**now, **r["set"]}.items() if z not in r["gone"]}
            self.releases.append(Release(r["name"], date.fromisoformat(r["date"]), now))
        self.names = [r.name for r in self.releases]

    def number(self, name: str) -> int:
        if name in ("latest", "newest"):
            return len(self.releases) - 1
        if name not in self.names:
            raise KeyError(f"no release called {name}. Known: {self.names[0]} to {self.names[-1]}")
        return self.names.index(name)

    def on(self, day: date) -> int:
        """The release that was newest on a day."""
        return max(0, bisect_right([r.day for r in self.releases], day) - 1)

    def clock(self, release: int, zone: str) -> Clock | None:
        i = self.releases[release].zones.get(zone)
        return None if i is None else self._clocks[i]

    def steps(self, zone: str, wall: datetime, old: int, new: int) -> list[tuple[int, int]]:
        """Each release after `old`, up to `new`, that changed the moment of this wall time: (release, moment)."""
        out, last = [], None
        for r in range(old, new + 1):
            clock = self.clock(r, zone)
            if clock is None:
                continue
            now = clock.moment(wall)[0]
            if last is not None and now != last:
                out.append((r, now))
            last = now
        return out

    # The notes that come with each release

    @cached_property
    def _notes(self) -> dict[str, tuple[list[str], list[str]]]:
        out = {}
        for part in re.split(r"^(?=Release \d{4}[a-z] - )", self.news, flags=re.M)[1:]:
            name = part.split()[1]
            sections = re.split(r"^  (?=\S)", part, flags=re.M)
            short = next((s for s in sections if s.startswith("Briefly")), "")
            brief = [" ".join(x.split()) for x in re.split(r"\n {4}(?=\S)", short)[1:]]
            future = [s for s in sections if re.match(r"Changes? (affecting|to) .*?(future|current|near-future)", s)]
            long = [" ".join(p.split()) for s in future for p in re.split(r"\n\s*\n", s)[1:]]
            out[name] = (brief, long)
        return out

    def why(self, release: int, zone: str) -> str:
        """The sentence or paragraph in the release's notes about this zone. Empty when none names it."""
        found = self._why(release, zone)
        if not found:  # a place that follows its neighbour, such as Western Sahara and Morocco
            clock = self.releases[release].zones.get(zone)
            near = (z for z, i in self.releases[release].zones.items() if i == clock and z in self.places and z != zone)
            found = next((w for z in near if (w := self._why(release, z))), "")
        return found

    def _why(self, release: int, zone: str) -> str:
        brief, long = self._notes.get(self.releases[release].name, ([], []))
        city = plain(zone.split("/")[-1].replace("_", " "))
        home = zone if zone in self.places else next((z for z, i in self.releases[-1].zones.items() if i == self.releases[-1].zones.get(zone) and z in self.places), "")
        country = plain(self.places.get(home, "").split("(")[0])
        hint = self.hints.get(home, "")
        areas = [w for w in re.findall(r"[a-z]{5,}", plain(hint)) if w not in COMMON]
        areas += [full for short, full in REGIONS.items() if re.search(rf"\b{short}\b", hint)]

        def points(text: str) -> int:
            low = plain(text)
            near = zone.lower() in low or re.search(rf"\b{re.escape(city)}\b", low) or any(a in low for a in areas)
            return 2 * bool(near) + any(len(w) > 3 and w[:-1] in low for w in re.findall(r"[a-z]+", country)[:1])

        for texts in (brief, long):
            best = max(texts, key=points, default="")  # the first of the best
            if best and points(best):
                return " ".join(re.sub(r"\s*\((?:Thanks|thanks|Problem)[^()]*\)\.?", "", best).split())
        return ""

    def splits(self, zone: str, wall: datetime, old: int, new: int) -> list[str]:
        """Zones that may have been split off from this one since `old`, where this wall time is now another moment.

        Such a zone is in the same country, is new, and showed the same time as this zone in the year before `old`.
        """
        here, country = self.clock(new, zone), self.places.get(zone)
        if here is None or country is None:
            return []
        now, day = here.moment(wall)[0], seconds(datetime.combine(self.releases[old].day, datetime.min.time()))
        out = []
        for z, c in self.places.items():
            there = self.clock(new, z) if c == country and z != zone and z not in self.releases[old].zones else None
            if there and there.moment(wall)[0] != now and all(there.offset(day - d * 86400) == here.offset(day - d * 86400) for d in range(0, 366, 30)):
                out.append(z)
        return out


def plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


COMMON = set("areas north south eastern western central mountain pacific northern southern northeast northwest standard island islands except former coast".split())
# Provinces and states that zone.tab shortens and the notes write out.
REGIONS = {"BC": "british columbia", "AB": "alberta", "MB": "manitoba", "SK": "saskatchewan", "NT": "northwest territories", "NU": "nunavut", "YT": "yukon", "ON": "ontario", "QC": "quebec", "NS": "nova scotia", "NB": "new brunswick", "NL": "newfoundland"}


@cache
def load() -> History:
    folder = files("zonedrift")
    return History(json.loads(gzip.decompress((folder / "history.json.gz").read_bytes())), gzip.decompress((folder / "news.txt.gz").read_bytes()).decode())
