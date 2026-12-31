"""zonedrift: find saved meetings that will ring at the wrong hour because a country changed its clocks."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from .check import MOVED, SAME, UNSURE, Drift, check, utc
from .events import read
from .history import FIRST, LAST, History, load


def release(history: History, text: str) -> int:
    """A release name such as 2026a, or a day, which means the newest release on that day."""
    try:
        return history.on(date.fromisoformat(text))
    except ValueError:
        return history.number(text)


def length(minutes: int) -> str:
    h, m = divmod(abs(minutes), 60)
    return " ".join(x for x in (f"{h} hour{'s' * (h != 1)}" if h else "", f"{m} minutes" if m else "") if x) + (" late" if minutes > 0 else " early")


def runs(times: list[Drift]) -> list[tuple[Drift, Drift, int]]:
    """Join the times of one repeating event that moved alike: (first, last, how many)."""
    out: list[tuple[Drift, Drift, int]] = []
    for d in times:
        if out and (out[-1][0].status, out[-1][0].minutes, out[-1][0].release, out[-1][0].note) == (d.status, d.minutes, d.release, d.note):
            out[-1] = (out[-1][0], d, out[-1][2] + 1)
        else:
            out.append((d, d, 1))
    return out


def report(history: History, found: list[list[Drift]], skipped: list[tuple[str, str]], new: int) -> str:
    lines = []
    for times in found:
        for first, last, n in runs(times):
            if first.status != MOVED:
                continue
            e = first.event
            span = f"{first.wall:%Y-%m-%d %H:%M}" + (f" to {last.wall:%Y-%m-%d}, {n} times" if n > 1 else "")
            lines += [f"MOVED  {e.title}", f"       meant for   {span}, {e.zone}", f"       will ring   {first.shows:%H:%M}" + (f" on {first.shows:%Y-%m-%d}" if first.shows.date() != first.wall.date() else "") + f" there, {length(first.minutes)}",
                      f"       save again  {utc(first.right)} instead of {utc(first.saved)}" + (" (the first one)" if n > 1 else "")]
            if first.release:
                lines.append(f"       settled by  release {first.release} of {first.told}" + (f': "{first.why}"' if first.why else ""))
            if first.note:
                lines.append(f"       note        {first.note}")
            lines.append("")
    for times in found:
        for first, _, n in runs(times):
            if first.status == UNSURE or (first.status == SAME and first.note):
                lines.append(f"{'NOTE  ' if first.status == SAME else 'UNSURE'} {first.event.title}, {first.wall:%Y-%m-%d %H:%M}{f' and {n - 1} more' if n > 1 else ''}: {first.note}")
    lines += [f"UNREAD {title}: {problem}" for title, problem in skipped]
    count = lambda s: sum(any(d.status == s for d in times) for times in found)
    lines.append(f"{len(found)} events checked against release {history.names[new]} of {history.releases[new].day}: {count(MOVED)} will ring at the wrong hour, {sum(all(d.status == SAME for d in t) for t in found)} are right, {count(UNSURE)} can't be judged, {len(skipped)} not read.")
    return "\n".join(lines)


def as_json(found: list[list[Drift]], skipped: list[tuple[str, str]]) -> str:
    rows = [{"title": d.event.title, "zone": d.event.zone, "meant": d.wall.isoformat(), "status": d.status, "will_show": d.shows and d.shows.isoformat(), "minutes_late": d.minutes,
             "saved_utc": d.saved and utc(d.saved), "right_utc": d.right and utc(d.right), "release": d.release, "release_day": d.told, "why": d.why, "note": d.note} for times in found for d in times]
    return json.dumps({"events": rows, "not_read": [{"title": t, "why": w} for t, w in skipped]}, indent=1, ensure_ascii=False)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="zonedrift", description=__doc__, epilog="check exits with 1 when an event moved, 0 when none did.")
    sub = p.add_subparsers(dest="do", required=True)
    c = sub.add_parser("check", help="check the events in a calendar file (.ics) or a table (.csv)")
    c.add_argument("file", type=Path)
    c.add_argument("--saved-with", metavar="WHEN", help="the day the events were saved, or the release they were saved with, such as 2025-06-01 or 2025b. Default: what the file says for each event")
    c.add_argument("--against", metavar="RELEASE", default="latest", help="the release to trust. Default: the newest one here")
    c.add_argument("--from", dest="after", metavar="DAY", type=date.fromisoformat, default=None, help="the first day to check. Default: today")
    c.add_argument("--until", metavar="DAY", type=date.fromisoformat, help="the last day to check. Default: two years after the first")
    c.add_argument("--json", action="store_true")
    s = sub.add_parser("changes", help="list the places whose future clocks changed since a day or release")
    s.add_argument("since", help="a day or a release, such as 2026-01-01 or 2025c")
    d = sub.add_parser("demo", help="check a made-up calendar, replay eleven years of releases and write demo/index.html")
    d.add_argument("--out", type=Path, default=Path("demo/index.html"))
    a = p.parse_args(argv)
    history = load()
    try:
        if a.do == "check":
            after = datetime.combine(a.after or date.today(), datetime.min.time())
            until = datetime.combine(a.until, datetime.max.time()) if a.until else min(after + timedelta(days=730), LAST)
            new = release(history, a.against)
            events, skipped = read(a.file, set(history.releases[new].zones) | (set(history.releases[release(history, a.saved_with)].zones) if a.saved_with else set()), until)
            found = check(history, events, new, release(history, a.saved_with) if a.saved_with else None, max(after, FIRST) if a.after else after, until)
            print(as_json(found, skipped) if a.json else report(history, found, skipped, new))
            return int(any(d.status == MOVED for times in found for d in times))
        if a.do == "changes":
            old, n = release(history, a.since), 0
            for r in range(old + 1, len(history.releases)):
                for why, zones in changes(history, r).items():
                    n += 1
                    print(f"{history.names[r]}  {history.releases[r].day}  {', '.join(zones)}\n       {why or '(no note names it)'}")
            print(f"{n} changes since release {history.names[old]}.")
            return 0
    except (KeyError, OSError) as problem:
        print(f"zonedrift: {problem.args[0] if isinstance(problem, KeyError) else problem}", file=sys.stderr)
        return 2
    from .demo import run
    return run(a.out)


def changes(history: History, r: int) -> dict[str, list[str]]:
    """The places whose clock after the release's day differs from the release before, grouped by the note about them."""
    from .replay import touched
    out: dict[str, list[str]] = {}
    for zone in history.places:
        if touched(history, r, zone):
            out.setdefault(history.why(r, zone), []).append(zone)
    return out


if __name__ == "__main__":
    sys.exit(main())
