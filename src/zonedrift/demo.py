"""The demo: check the made-up calendar, replay the releases, and write one page that works offline."""
from __future__ import annotations

import base64
import html
import json
import math
from datetime import datetime
from importlib.resources import as_file, files
from pathlib import Path

from .check import MOVED, check
from .cli import length, report, runs
from .events import read
from .history import LAST, load
from .replay import run as replay

START = datetime(2026, 10, 28)  # the day after release 2026f, so the demo prints the same on any day


def hands(t: datetime, kind: str) -> str:
    out = ""
    for angle, size, width in ((t.hour % 12 * 30 + t.minute / 2, 24, 6), (t.minute * 6, 36, 4)):
        x, y = 50 + size * math.sin(math.radians(angle)), 50 - size * math.cos(math.radians(angle))
        out += f'<line class="{kind}" x1="50" y1="50" x2="{x:.1f}" y2="{y:.1f}" stroke-width="{width}"/>'
    return out


def clock(meant: datetime, rings: datetime) -> str:
    ticks = "".join(f'<line x1="50" y1="6" x2="50" y2="{14 if n % 3 == 0 else 10}" transform="rotate({n * 30} 50 50)"/>' for n in range(12))
    moved = hands(rings, "rings") if meant != rings else ""
    label = f"Clock: meant for {meant:%H:%M}" + (f", will ring at {rings:%H:%M}" if moved else "")
    return f'<svg class="clock" viewBox="0 0 100 100" role="img" aria-label="{label}"><circle cx="50" cy="50" r="47"/><g class="ticks">{ticks}</g>{hands(meant, "ghost" if moved else "meant")}{moved}</svg>'


def rows(found) -> str:
    out = ""
    for times in found:
        for first, last, n in runs(times):
            e = html.escape
            span = f"{first.wall:%-d %b %Y}" + (f" to {last.wall:%-d %b %Y}, {n} times" if n > 1 else "")
            if first.status == MOVED:
                result = f'<p class="big"><s>{first.wall:%H:%M}</s> <b>{first.shows:%H:%M}</b></p><p class="tag bad">{length(first.minutes)}</p>'
                why = f'<p class="why">{e(first.why)} <span>Release {first.release}, {datetime.fromisoformat(first.told):%-d %b %Y}</span></p>'
            else:
                result, why = f'<p class="big">{first.wall:%H:%M}</p><p class="tag">on time</p>', '<p class="why">No change since it was saved.</p>'
            out += f'<li>{clock(first.wall, first.shows)}<div class="what"><h3>{e(first.event.title)}</h3><p>{span}</p><p class="zone">{e(first.event.zone)}, saved {first.event.made:%-d %b %Y}</p></div><div class="result">{result}</div>{why}</li>'
    return out


def bars(data: list[tuple[str, int]], total: int | None = None) -> str:
    top = max(n for _, n in data)
    return '<table class="bars">' + "".join(f'<tr title="{html.escape(k)}: {n:,}"><th scope="row">{html.escape(k)}</th><td><i style="width:{100 * n / top:.1f}%"></i></td><td class="n">{n:,}{f"<small> {100 * n / total:.2f}%</small>" if total else ""}</td></tr>' for k, n in data) + "</table>"


BINS = (("Too late: already in force", -999, 0), ("1 to 7 days", 1, 7), ("8 to 30 days", 8, 30), ("31 to 90 days", 31, 90), ("91 days or more", 91, 9999))


def run(out: Path) -> int:
    history = load()
    new = len(history.releases) - 1
    with as_file(files("zonedrift") / "samples" / "calendar.ics") as path:
        events, skipped = read(path, set(history.releases[new].zones), LAST)
    found = check(history, events, new, None, START)
    print("A made-up calendar, checked as on 28 October 2026:\n")
    print(report(history, found, skipped, new))
    print("\nReplaying the releases (about 20 seconds) ...")
    r = replay()
    h, s, w = r["habits"], r["shortcuts"], r["warnings"]
    notice = [(name, sum(a <= x["notice"] <= b for x in w)) for name, a, b in BINS]
    print(f"{h['meetings']:,} made-up weekly meetings in {h['zones']} places, 2016 to 2026, each saved 365 days ahead as a UTC time.")
    for habit, n in h["wrong"].items():
        print(f"  checked {habit:14} {n:5,} ring at the wrong hour ({100 * n / h['meetings']:.2f}%), in {h['zones_hit'][habit]} places")
    print(f"{len(w)} times a place's future clock changed. Notice: " + ", ".join(f"{k.lower()}: {n}" for k, n in notice) + ".")

    moved = sum(any(d.status == MOVED for d in t) for t in found)
    whys = {f"{x['release']} {x['zone']}": x["why"] for x in w}
    raw = base64.b64encode((files("zonedrift") / "history.json.gz").read_bytes()).decode()
    short = {"zonedrift": "zonedrift", "flag every meeting in a zone whose data changed": "Flag every meeting in a zone whose data changed", "flag zones whose clock differs on the day of the check": "Compare the two clocks on the day of the check only"}
    table = "".join(f"<tr><th scope='row'>{name}</th><td>{s['found'][k]['found']:,}</td><td>{s['found'][k]['false alarms']:,}</td></tr>" for k, name in short.items())
    page = (files("zonedrift") / "page.html").read_text(encoding="utf-8")
    fill = {"MOVED": str(moved), "EVENTS": str(len(found)), "ROWS": rows(found), "UNREAD": html.escape("; ".join(f"{t}: {p}" for t, p in skipped)), "MEETINGS": f"{h['meetings']:,}", "PLACES": str(h["zones"]),
            "WRONG": f"{h['wrong']['never']:,}", "HIT": str(h["zones_hit"]["never"]), "HABITS": bars([({"never": "Never"}.get(k, k[0].upper() + k[1:]), n) for k, n in h["wrong"].items()], h["meetings"]), "NOTICE": bars(notice), "CHANGES": str(len(w)),
            "SOON": str(notice[0][1] + notice[1][1]), "SHORTCUTS": table, "SWRONG": f"{s['wrong']:,}", "SMISSED": f"{s['found']['zonedrift']['missed']:,}", "RELEASES": str(len(history.releases)), "NEWEST": history.names[-1],
            "DATA": raw, "WHYS": json.dumps(whys, ensure_ascii=False).replace("</", "<\\/")}
    for k, v in fill.items():
        page = page.replace("{{" + k + "}}", v)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"\nWrote {out}")
    return 0
