"""Check the arithmetic against two programs that are not ours. Needs scripts/get_releases.sh to have run.

1. Python's own zoneinfo, reading files that zic makes afresh from the releases.
2. python-dateutil's repeat rules.
"""
import random
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr

from zonedrift.events import repeat
from zonedrift.history import EPOCH, load

h, rng = load(), random.Random(84)
checked = wrong = 0
for name in ("2015a", "2016f", "2018e", "2020a", "2022b", "2024a", "2026a", "2026f"):
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(Path(sys.argv[1]) / f"tzdata{name}.tar.gz") as t:
            t.extractall(tmp, filter="data")
        rules = [f"{tmp}/{f}" for f in "africa antarctica asia australasia europe northamerica southamerica etcetera backward".split() if Path(tmp, f).exists()]
        subprocess.run(["zic", "-b", "fat", "-d", f"{tmp}/out", *rules], check=True, capture_output=True)
        r = h.number(name)
        for zone in sorted(h.releases[r].zones):
            path = Path(tmp, "out", zone)
            if not path.exists():
                continue
            with open(path, "rb") as f:
                theirs = ZoneInfo.from_file(f)
            clock = h.clock(r, zone)
            edges = [t for t in clock.starts if t > 1.4e9]
            for _ in range(60):  # half anywhere, half within three hours of a clock change
                wall = datetime(2014, 1, 2) + timedelta(minutes=rng.randrange(24 * 365 * 1440 - 3000))
                if edges and rng.random() < 0.5:
                    t = rng.choice(edges)
                    wall = EPOCH + timedelta(seconds=t + clock.offset(t) + 60 * rng.randrange(-180, 180))
                if not datetime(2014, 1, 2) <= wall < datetime(2037, 12, 31):
                    continue
                expect = int(wall.replace(tzinfo=theirs).astimezone(timezone.utc).timestamp())
                checked += 1
                if clock.moment(wall)[0] != expect:
                    wrong += 1
                    print("differs", name, zone, wall, clock.moment(wall), expect) if wrong < 6 else None
print(f"zoneinfo: {checked:,} local times in 8 releases, {wrong} differ")

rules = differ = 0
for _ in range(3000):
    first = datetime(2024, 1, 1, 9) + timedelta(days=rng.randrange(800))
    kind = rng.choice(["DAILY", "WEEKLY", "WEEKLY", "MONTHLY", "MONTHLY", "YEARLY"])
    rule = f"FREQ={kind}"
    if rng.random() < 0.4:
        rule += f";INTERVAL={rng.randrange(1, 5)}"
    if kind == "WEEKLY" and rng.random() < 0.6:
        rule += ";BYDAY=" + ",".join(rng.sample(["MO", "TU", "WE", "TH", "FR", "SA", "SU"], rng.randrange(1, 5)))
    if kind == "MONTHLY" and rng.random() < 0.6:
        rule += ";BYDAY=" + rng.choice(["1", "2", "3", "4", "5", "-1"]) + rng.choice(["MO", "TU", "WE", "TH", "FR", "SA", "SU"])
    if rng.random() < 0.4:
        rule += f";COUNT={rng.randrange(1, 40)}"
    elif rng.random() < 0.5:
        rule += f";UNTIL={first + timedelta(days=rng.randrange(900)):%Y%m%dT%H%M%S}"
    end = datetime(2030, 1, 1)
    rules += 1
    if list(repeat(rule, first, set(), end)) != rrulestr(rule, dtstart=first).between(first, end, inc=True):
        differ += 1
        print("differs", rule, first) if differ < 6 else None
print(f"dateutil: {rules:,} repeat rules, {differ} differ")
sys.exit(bool(wrong or differ))
