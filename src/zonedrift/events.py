"""Read saved events from a calendar file (.ics) or a table (.csv)."""
from __future__ import annotations

import csv
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# Outlook writes Windows names. These are the common ones.
WINDOWS = {"Pacific Standard Time": "America/Los_Angeles", "Mountain Standard Time": "America/Denver", "US Mountain Standard Time": "America/Phoenix", "Central Standard Time": "America/Chicago", "Eastern Standard Time": "America/New_York", "Atlantic Standard Time": "America/Halifax", "GMT Standard Time": "Europe/London", "W. Europe Standard Time": "Europe/Berlin", "Romance Standard Time": "Europe/Paris", "Central Europe Standard Time": "Europe/Budapest", "Central European Standard Time": "Europe/Warsaw", "FLE Standard Time": "Europe/Kiev", "GTB Standard Time": "Europe/Bucharest", "Turkey Standard Time": "Europe/Istanbul", "Russian Standard Time": "Europe/Moscow", "Egypt Standard Time": "Africa/Cairo", "Morocco Standard Time": "Africa/Casablanca", "South Africa Standard Time": "Africa/Johannesburg", "Jordan Standard Time": "Asia/Amman", "Middle East Standard Time": "Asia/Beirut", "Iran Standard Time": "Asia/Tehran", "Arabian Standard Time": "Asia/Dubai", "Pakistan Standard Time": "Asia/Karachi", "India Standard Time": "Asia/Kolkata", "China Standard Time": "Asia/Shanghai", "Singapore Standard Time": "Asia/Singapore", "Tokyo Standard Time": "Asia/Tokyo", "Korea Standard Time": "Asia/Seoul", "AUS Eastern Standard Time": "Australia/Sydney", "New Zealand Standard Time": "Pacific/Auckland", "Central Standard Time (Mexico)": "America/Mexico_City", "E. South America Standard Time": "America/Sao_Paulo", "Pacific SA Standard Time": "America/Santiago", "Paraguay Standard Time": "America/Asuncion", "Cuba Standard Time": "America/Havana", "Greenland Standard Time": "America/Nuuk"}
DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


@dataclass(frozen=True)
class Event:
    title: str
    wall: datetime
    zone: str
    made: date | None = None  # when it was saved, if the file says
    utc: int | None = None  # the moment that was saved, if the file has one
    repeats: tuple[datetime, ...] = field(default=())


class NotRead(Exception):
    pass


def zone_name(given: str, known: set[str]) -> str:
    given = given.strip().strip('"')
    if given in known:
        return given
    parts = given.split("/")
    for i in range(1, len(parts)):  # some programs put their own path in front
        if "/".join(parts[i:]) in known and i < len(parts) - 1:
            return "/".join(parts[i:])
    if WINDOWS.get(given) in known:
        return WINDOWS[given]
    raise NotRead(f'the zone "{given}" is not a name in the database' if given else "it has no time zone")


def when(text: str) -> datetime:
    text = text.strip()
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        raise NotRead(f'the time "{text}" can\'t be read') from None
    if len(text) <= 10 and not re.search(r"T\d", text):
        raise NotRead("it has a day but no time")
    return t


def repeat(rule: str, first: datetime, skip: set[datetime], until: datetime) -> tuple[datetime, ...]:
    """The times of a repeating event up to a limit: every day, week, month or year, with the usual options."""
    r = dict(p.split("=", 1) for p in rule.upper().split(";") if "=" in p)
    kind, step = r.pop("FREQ", ""), int(r.pop("INTERVAL", "1"))
    count = int(r.pop("COUNT")) if "COUNT" in r else None
    r.pop("WKST", None) if step == 1 else None
    if "UNTIL" in r:
        end = r.pop("UNTIL")
        limit = datetime.strptime(end.rstrip("Z")[:15], "%Y%m%dT%H%M%S") if "T" in end else datetime.strptime(end, "%Y%m%d") + timedelta(days=1)
        # An UNTIL in UTC can be up to 14 hours from the wall time. Events are days apart, so compare days.
        until = min(until, limit + timedelta(hours=14) if end.endswith("Z") and first.time() > limit.time() else limit)
    days = r.pop("BYDAY", "").split(",") if "BYDAY" in r else []
    if r.pop("BYMONTHDAY", str(first.day)) != str(first.day) or r.pop("BYMONTH", str(first.month)) != str(first.month) or r or step < 1 or kind not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        raise NotRead(f"its repeat rule is not one this tool reads: {rule}")
    if days and not (kind == "WEEKLY" and all(d in DAYS for d in days) or kind == "MONTHLY" and len(days) == 1 and re.fullmatch(r"(-1|[1-5])(MO|TU|WE|TH|FR|SA|SU)", days[0])):
        raise NotRead(f"its repeat rule is not one this tool reads: {rule}")

    def times():
        n = 0
        while True:
            if kind == "DAILY":
                yield first + timedelta(days=n * step)
            elif kind == "WEEKLY":
                monday = first - timedelta(days=first.weekday()) + timedelta(weeks=n * step)
                for d in sorted(DAYS[x] for x in days) if days else [first.weekday()]:
                    yield monday + timedelta(days=d)
            else:
                m = first.month - 1 + (n * step if kind == "MONTHLY" else 0)
                year, month = first.year + m // 12 + (n * step if kind == "YEARLY" else 0), m % 12 + 1
                size = monthrange(year, month)[1]
                if days:
                    nth, d = int(days[0][:-2]), DAYS[days[0][-2:]]
                    same = [x for x in range(1, size + 1) if date(year, month, x).weekday() == d]
                    day = same[nth if nth < 0 else nth - 1] if nth < 0 or nth <= len(same) else None
                else:
                    day = first.day if first.day <= size else None
                if day:
                    yield first.replace(year=year, month=month, day=day)
                elif year > until.year:
                    return
            n += 1

    out = []
    for t in times():
        if t > until or (count is not None and len(out) >= count):
            break
        if t >= first:
            out.append(t)
    return tuple(t for t in out if t not in skip)


def _properties(text: str):
    """(block, name, parameters, value) for each line of a calendar file, long lines joined."""
    blocks: list[str] = []
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        m = re.match(r'([A-Za-z0-9-]+)((?:;[^=:;]+=(?:"[^"]*"|[^":;]*))*):(.*)$', line)
        if not m:
            continue
        name, params, value = m[1].upper(), dict((k.upper(), v.strip('"')) for k, v in re.findall(r';([^=]+)=("[^"]*"|[^;]*)', m[2])), m[3]
        if name == "BEGIN":
            blocks.append(value.upper())
        yield tuple(blocks), name, params, value
        if name == "END" and blocks:
            blocks.pop()


def read_ics(text: str, known: set[str], until: datetime) -> tuple[list[Event], list[tuple[str, str]]]:
    raw, now = [], None
    for blocks, name, params, value in _properties(text):
        if name == "BEGIN" and value.upper() == "VEVENT":
            now = {"EXDATE": []}
        elif now is not None and blocks and blocks[-1] == "VEVENT":
            if name == "END":
                raw.append(now)
                now = None
            elif name == "EXDATE":
                now["EXDATE"] += [(params, v) for v in value.split(",")]
            else:
                now.setdefault(name, (params, value))
    moved: dict[str, set[datetime]] = {}
    for e in raw:
        if "RECURRENCE-ID" in e and "UID" in e:
            try:
                moved.setdefault(e["UID"][1], set()).add(_stamp(e["RECURRENCE-ID"], known)[0])
            except NotRead:
                pass
    events, skipped = [], []
    for e in raw:
        title = re.sub(r"\\([,;\\])", r"\1", e.get("SUMMARY", ({}, "(no title)"))[1]).replace("\\n", " ")
        try:
            if e.get("STATUS", ({}, ""))[1].upper() == "CANCELLED":
                raise NotRead("it is cancelled")
            if "DTSTART" not in e:
                raise NotRead("it has no start")
            wall, zone = _stamp(e["DTSTART"], known)
            saved = e.get("LAST-MODIFIED") or e.get("CREATED")
            made = datetime.strptime(saved[1][:8], "%Y%m%d").date() if saved else None
            times: tuple[datetime, ...] = ()
            if "RRULE" in e:
                skip = {_stamp(x, known)[0] for x in e["EXDATE"] if not x[1].endswith("Z")} | (moved.get(e.get("UID", ({}, ""))[1], set()) if "RECURRENCE-ID" not in e else set())
                times = repeat(e["RRULE"][1], wall, skip, until)
            events.append(Event(title, wall, zone, made, None, times))
        except (NotRead, ValueError) as problem:
            skipped.append((title, str(problem)))
    return events, skipped


def _stamp(prop: tuple[dict, str], known: set[str]) -> tuple[datetime, str]:
    params, value = prop
    if params.get("VALUE", "").upper() == "DATE" or re.fullmatch(r"\d{8}", value):
        raise NotRead("it lasts all day, so it has no hour to move")
    if value.endswith("Z"):
        raise NotRead("only a UTC time was saved, so the hour people meant is not known")
    if "TZID" not in params:
        raise NotRead("it has no time zone")
    return datetime.strptime(value, "%Y%m%dT%H%M%S"), zone_name(params["TZID"], known)


COLUMNS = {"title": ("title", "summary", "name", "subject", "event"), "wall": ("start", "start_local", "local", "local_time", "when"), "zone": ("zone", "timezone", "time_zone", "tz", "tzid"),
           "made": ("saved", "saved_on", "created", "created_at", "updated_at"), "utc": ("utc", "start_utc", "saved_utc", "utc_start")}


def read_csv(path: Path, known: set[str]) -> tuple[list[Event], list[tuple[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        heads = {h.strip().lower().replace(" ", "_"): h for h in rows.fieldnames or []}
        use = {k: next((heads[n] for n in names if n in heads), None) for k, names in COLUMNS.items()}
        if not use["wall"] or not use["zone"]:
            raise SystemExit(f"{path}: the table needs a column called start (local time) and one called zone. It has: {', '.join(heads) or 'nothing'}")
        events, skipped = [], []
        for n, row in enumerate(rows, 2):
            title = (row.get(use["title"]) or "").strip() if use["title"] else ""
            title = title or f"row {n}"
            try:
                wall = when(row[use["wall"]] or "")
                if wall.tzinfo:
                    raise NotRead("its start has an offset, so the hour people meant is not known")
                made = utc = None
                if use["made"] and (row[use["made"]] or "").strip():
                    try:
                        made = datetime.fromisoformat(row[use["made"]].strip()).date()
                    except ValueError:
                        raise NotRead(f'the day it was saved, "{row[use["made"]]}", can\'t be read') from None
                if use["utc"] and (row[use["utc"]] or "").strip():
                    t = when(row[use["utc"]])
                    utc = int((t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp())
                events.append(Event(title, wall, zone_name(row[use["zone"]] or "", known), made, utc))
            except NotRead as problem:
                skipped.append((title, str(problem)))
        return events, skipped


def read(path: Path, known: set[str], until: datetime) -> tuple[list[Event], list[tuple[str, str]]]:
    if path.suffix.lower() == ".csv":
        return read_csv(path, known)
    return read_ics(path.read_text(encoding="utf-8-sig", errors="replace"), known, until)
