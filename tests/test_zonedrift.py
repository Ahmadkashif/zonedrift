import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from dateutil.rrule import rrulestr

from zonedrift.check import MOVED, SAME, UNSURE, check, drift, utc
from zonedrift.cli import main
from zonedrift.events import Event, NotRead, read, read_ics, repeat, zone_name
from zonedrift.history import load, seconds
from zonedrift.replay import run, touched

ROOT = Path(__file__).resolve().parents[1]
H = load()
NEW = len(H.releases) - 1
SAMPLE = ROOT / "src/zonedrift/samples/calendar.ics"


def one(zone, wall, made, **more):
    return drift(H, Event("x", datetime.fromisoformat(wall), zone, date.fromisoformat(made), **more), datetime.fromisoformat(wall), NEW)


def calendar(*lines):
    return "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", "SUMMARY:x", *lines, "END:VEVENT", "END:VCALENDAR"])


# 1. Finds what moved, by how much, and the release and words that explain it

@pytest.mark.parametrize("zone,wall,made,minutes,release,word", [
    ("America/Mexico_City", "2023-06-15T09:00", "2022-09-01", -60, "2022f", "Mexico"),
    ("America/Vancouver", "2026-12-01T09:00", "2026-03-01", 60, "2026b", "British Columbia"),
    ("Africa/Casablanca", "2026-11-12T14:00", "2026-05-18", -60, "2026c", "Morocco"),
    ("Asia/Pyongyang", "2015-09-01T09:00", "2015-08-01", -30, "2015f", "North Korea"),
    ("Africa/El_Aaiun", "2018-11-20T09:00", "2018-10-20", 60, "2018g", "Morocco"),
])
def test_finds_real_changes(zone, wall, made, minutes, release, word):
    d = one(zone, wall, made)
    assert (d.status, d.minutes, d.release) == (MOVED, minutes, release)
    assert word in d.why


@pytest.mark.parametrize("zone,wall,made", [("Europe/London", "2026-11-04T16:00", "2015-06-01"), ("America/Mexico_City", "2023-01-15T09:00", "2022-09-01"), ("America/Mexico_City", "2023-06-15T09:00", "2022-10-28")])
def test_leaves_right_ones_alone(zone, wall, made):
    assert one(zone, wall, made).status == SAME


def test_a_change_that_was_taken_back_is_not_reported():
    # Release 2016e gave Egypt a summer time and 2016f took it away a few weeks later.
    assert one("Africa/Cairo", "2016-08-01T09:00", "2016-05-01").status == SAME
    d = one("Africa/Cairo", "2016-08-01T09:00", "2016-06-20")
    assert (d.status, d.release, d.minutes) == (MOVED, "2016f", -60)


# 2. Awkward hours

def test_hour_that_never_shows_and_hour_that_shows_twice():
    clock = H.clock(NEW, "Europe/Berlin")
    assert clock.moment(datetime(2026, 3, 29, 2, 30)) == (seconds(datetime(2026, 3, 29, 1, 30)), "never")
    assert clock.moment(datetime(2026, 10, 25, 2, 30)) == (seconds(datetime(2026, 10, 25, 0, 30)), "twice")
    assert "never shows" in one("Europe/Berlin", "2026-03-29T02:30", "2026-01-01").note
    assert "twice" in one("Europe/Berlin", "2026-10-25T02:30", "2026-01-01").note


def test_agrees_with_zoneinfo_on_this_computer():
    """Places whose rules have not changed since 2015, so any copy of the database will do."""
    from zoneinfo import ZoneInfo
    for zone in ("Europe/Paris", "America/New_York", "Asia/Kolkata", "Australia/Sydney", "Australia/Lord_Howe", "Asia/Kathmandu"):
        try:
            theirs = ZoneInfo(zone)
        except Exception:
            pytest.skip("no zone files on this computer")
        clock = H.clock(NEW, zone)
        for n in range(0, 24 * 365 * 3, 5):
            wall = datetime(2025, 1, 1, 0, 30) + timedelta(hours=n)
            assert clock.moment(wall)[0] == int(wall.replace(tzinfo=theirs).astimezone(timezone.utc).timestamp()), (zone, wall)


def test_after_2037_is_not_guessed():
    d = one("Europe/London", "2040-01-01T09:00", "2026-01-01")
    assert d.status == UNSURE and "2037" in d.note


def test_split_zone_is_pointed_out():
    d = one("America/Ojinaga", "2023-01-10T09:00", "2022-11-01")
    assert "America/Ciudad_Juarez" in d.note
    assert one("Asia/Vladivostok", "2026-06-10T09:00", "2015-03-01").note == ""  # Russia has many new zones, none that kept its time


# 3. Reading files

def test_sample_calendar():
    events, skipped = read(SAMPLE, set(H.releases[NEW].zones), datetime(2037, 12, 31))
    found = check(H, events, NEW, None, datetime(2026, 10, 28))
    assert sum(any(d.status == MOVED for d in t) for t in found) == 4
    assert [t for t, _ in skipped] == ["Office closed"]
    vancouver = {d.wall: d.status for d in found[0]}
    assert vancouver[datetime(2027, 3, 9, 9)] == MOVED and vancouver[datetime(2027, 3, 16, 9)] == SAME


def test_calendar_oddities():
    known = set(H.releases[NEW].zones)
    text = calendar("DTSTART;TZID=\"/example.org/20050126_1/America/Argentina/Ushuaia\":20260105T090000", "RRULE:FREQ=DAILY;COUNT=5", "EXDATE;TZID=America/Argentina/Ushuaia:20260106T090000,2026", " 0107T090000",
                    "BEGIN:VALARM", "SUMMARY:not this", "END:VALARM")
    (e,), skipped = read_ics(text, known, datetime(2030, 1, 1))
    assert (e.title, e.zone, skipped) == ("x", "America/Argentina/Ushuaia", [])
    assert [t.day for t in e.repeats] == [5, 8, 9]


def test_a_moved_repeat_is_checked_at_its_new_time_only():
    text = "\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:a", "DTSTART;TZID=Asia/Tokyo:20260105T090000", "RRULE:FREQ=WEEKLY;COUNT=3", "END:VEVENT",
                      "BEGIN:VEVENT", "UID:a", "RECURRENCE-ID;TZID=Asia/Tokyo:20260112T090000", "DTSTART;TZID=Asia/Tokyo:20260113T100000", "END:VEVENT", "END:VCALENDAR"])
    (a, b), _ = read_ics(text, {"Asia/Tokyo"}, datetime(2030, 1, 1))
    assert [t.day for t in a.repeats] == [5, 19] and b.wall == datetime(2026, 1, 13, 10)


@pytest.mark.parametrize("line,reason", [("DTSTART:20260105T090000Z", "UTC"), ("DTSTART:20260105T090000", "no time zone"), ("DTSTART;TZID=Mars/Base:20260105T090000", "Mars/Base"), ("DTSTART;TZID=Asia/Tokyo:2026", "")])
def test_says_what_it_did_not_read(line, reason):
    events, ((_, why),) = read_ics(calendar(line), set(H.releases[NEW].zones), datetime(2030, 1, 1))
    assert events == [] and reason in why


@pytest.mark.parametrize("rule", ["FREQ=DAILY;INTERVAL=3;COUNT=9", "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH", "FREQ=MONTHLY;BYDAY=-1FR", "FREQ=MONTHLY;BYDAY=5WE", "FREQ=MONTHLY;COUNT=7", "FREQ=YEARLY", "FREQ=WEEKLY;UNTIL=20260401T100000"])
def test_repeat_rules_match_dateutil(rule):
    first, end = datetime(2024, 1, 31, 10), datetime(2029, 1, 1)
    assert list(repeat(rule, first, set(), end)) == rrulestr(rule, dtstart=first).between(first, end, inc=True)


@pytest.mark.parametrize("rule", ["FREQ=HOURLY", "FREQ=MONTHLY;BYSETPOS=2;BYDAY=MO", "FREQ=MONTHLY;BYMONTHDAY=3", "FREQ=DAILY;BYDAY=MO", "FREQ=DAILY;INTERVAL=0"])
def test_repeat_rules_it_refuses(rule):
    with pytest.raises(NotRead):
        repeat(rule, datetime(2026, 1, 1, 9), set(), datetime(2027, 1, 1))


def test_windows_names():
    assert zone_name("Pakistan Standard Time", set(H.releases[NEW].zones)) == "Asia/Karachi"


def test_table_with_saved_moments(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("title,start,zone,saved,utc\nA,2023-06-15 09:00,America/Mexico_City,,2023-06-15T14:00Z\nB,2023-06-15 09:00,America/Mexico_City,,2023-06-15T15:00Z\nC,2023-06-15 09:00,America/Mexico_City,,2023-06-15T03:00Z\nD,2023-06-15 09:00,America/Mexico_City,,\nE,2023-06-15,Asia/Tokyo,,\nF,2023-06-15 09:00,,2022-01-01,\n")
    events, skipped = read(f, set(H.releases[NEW].zones), datetime(2030, 1, 1))
    got = [t[0] for t in check(H, events, NEW)]
    assert [d.status for d in got] == [MOVED, SAME, UNSURE, UNSURE]
    assert got[0].release == "2022f" and utc(got[0].right) == "2023-06-15 15:00 UTC"
    assert [t for t, _ in skipped] == ["E", "F"]


# 4. The command line

def test_command_line(capsys, tmp_path):
    assert main(["check", str(SAMPLE), "--from", "2026-10-28"]) == 1
    out = capsys.readouterr().out
    assert "MOVED  Museum call, Havana" in out and "4 will ring at the wrong hour" in out
    assert main(["check", str(SAMPLE), "--from", "2026-10-28", "--saved-with", "latest"]) == 0
    capsys.readouterr()
    main(["check", str(SAMPLE), "--from", "2026-10-28", "--json"])
    assert len([e for e in json.loads(capsys.readouterr().out)["events"] if e["status"] == MOVED]) == 22
    assert main(["changes", "2026e"]) == 0 and "Cuba" in capsys.readouterr().out
    assert main(["changes", "1999z"]) == 2
    assert main(["check", str(tmp_path / "none.ics")]) == 2


# 5. The replay and the page

@pytest.fixture(scope="module")
def replay():
    return run()


def test_replay_is_the_saved_one(replay):
    assert json.loads(json.dumps(replay)) == json.loads((ROOT / "study/replay.json").read_text(encoding="utf-8"))


def test_checking_more_often_never_hurts_and_beats_the_shortcuts(replay):
    wrong = list(replay["habits"]["wrong"].values())
    assert wrong[0] > wrong[1] > wrong[2] > wrong[-1] > 0
    f = replay["shortcuts"]["found"]
    simple = f["flag zones whose clock differs on the day of the check"]
    assert f["zonedrift"]["found"] > simple["found"] and f["zonedrift"]["false alarms"] < simple["false alarms"]


def test_every_change_has_words(replay):
    assert len(replay["warnings"]) == 131 and all(w["why"] for w in replay["warnings"])
    assert not touched(H, NEW, "Europe/London")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_page_script_agrees_with_python(tmp_path):
    page = (ROOT / "demo/index.html").read_text(encoding="utf-8")
    (tmp_path / "page.cjs").write_text(re.search(r"<script>(.*)</script>", page, re.S)[1], encoding="utf-8")
    cases = [(z, f"{y}-{m:02}-{d:02}T{t}", made) for z in ("America/Mexico_City", "Africa/Casablanca", "Europe/Berlin", "Asia/Gaza", "America/Havana", "Pacific/Fiji", "Africa/Cairo", "Australia/Lord_Howe")
             for y, m, d in ((2016, 7, 20), (2019, 3, 31), (2022, 10, 30), (2023, 4, 25), (2026, 3, 29), (2026, 11, 1)) for t in ("00:30", "02:15", "09:00") for made in ("2015-02-01", "2016-06-20", "2022-09-01")]
    (tmp_path / "run.cjs").write_text("""globalThis.document={getElementById:()=>null};const{build,judge}=require('./page.cjs');const fs=require('fs'),z=require('zlib');
const h=build(JSON.parse(z.gunzipSync(fs.readFileSync(process.argv[2]))));const c=JSON.parse(fs.readFileSync(0));
console.log(JSON.stringify(c.map(([a,b,m])=>{const r=judge(h,a,Date.parse(b+':00Z')/1000,m);return[r.saved,r.right,r.release?r.release.name:'']})))""")
    r = subprocess.run(["node", tmp_path / "run.cjs", ROOT / "src/zonedrift/history.json.gz"], input=json.dumps(cases), capture_output=True, text=True, check=True)
    mine = [one(*c) for c in cases]
    assert json.loads(r.stdout) == [[d.saved, d.right, d.release] for d in mine]


def test_demo_page(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path / "i.html")]) == 0
    page = (tmp_path / "i.html").read_text(encoding="utf-8")
    assert "{{" not in page.split("<script>")[0] and not re.search(r"(src|href)=[\"']?http|@import|fetch\(", page)
    assert "The calendar is made up" in page
