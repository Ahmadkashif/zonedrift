"""Compile every downloaded tz release with zic and keep what each zone's clock does from 2014 to 2037.

    python scripts/build_history.py data/rel src/zonedrift/history.json.gz

Needs `zic`, which comes with Linux and macOS. Only this script needs it, not the tool.
"""
import gzip
import json
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SOURCES = ["africa", "antarctica", "asia", "australasia", "europe", "northamerica", "southamerica", "etcetera", "backward"]
START, END = 1388534400, 2145916800  # 2014-01-01 to 2038-01-01


def read_tzif(data: bytes) -> list[list]:
    """[[from this UTC second, offset in seconds, abbreviation], ...] from 2014 on. The first entry has 0 as its start."""
    def header(at):
        return struct.unpack(">6l", data[at + 20:at + 44])
    isutc, isstd, leap, times, types, chars = header(0)
    at = 44 + times * 5 + types * 6 + chars + leap * 8 + isstd + isutc
    isutc, isstd, leap, times, types, chars = header(at)
    at += 44
    moments = struct.unpack(f">{times}q", data[at:at + 8 * times]); at += 8 * times
    which = data[at:at + times]; at += times
    kinds = [struct.unpack(">lbB", data[at + 6 * i:at + 6 * i + 6]) for i in range(types)]; at += 6 * types
    names = data[at:at + chars]
    entry = lambda k: [kinds[k][0], names[kinds[k][2]:names.index(b"\0", kinds[k][2])].decode()]
    out = [[0, *entry(0)]]
    for t, k in zip(moments, which):
        if t < START:
            out = [[0, *entry(k)]]
        elif t < END and entry(k) != out[-1][1:]:
            out.append([t, *entry(k)])
    return out


def compile_release(archive: Path) -> tuple[dict[str, list], dict[str, str]]:
    with tempfile.TemporaryDirectory() as work:
        work, texts = Path(work), {}
        with tarfile.open(archive) as tar:
            for member in tar:
                name = member.name.removeprefix("./")
                if member.isfile() and name in (*SOURCES, "NEWS", "iso3166.tab", "zone.tab"):
                    texts[name] = tar.extractfile(member).read()
        for name in SOURCES:
            (work / name).write_bytes(texts[name])
        done = subprocess.run(["zic", "-b", "fat", "-d", str(work / "out"), *(str(work / n) for n in SOURCES)], capture_output=True, text=True)
        if done.returncode:
            sys.exit(f"{archive.name}: {done.stderr[:400]}")
        zones = {}
        for file in (work / "out").rglob("*"):
            if file.is_file():
                zones[str(file.relative_to(work / "out"))] = read_tzif(file.read_bytes())
        return zones, {k: v.decode("utf-8", "replace") for k, v in texts.items() if k not in SOURCES}


def main(folder: str, target: str) -> None:
    pool, index, releases, before = [], {}, [], {}
    for archive in sorted(Path(folder).glob("tzdata*.tar.gz")):
        name = archive.name[6:11]
        zones, texts = compile_release(archive)
        now = {}
        for zone, line in zones.items():
            key = json.dumps(line)
            if key not in index:
                index[key] = len(pool)
                pool.append(line)
            now[zone] = index[key]
        releases.append({"name": name, "set": {z: i for z, i in sorted(now.items()) if before.get(z) != i}, "gone": sorted(set(before) - set(now))})
        before = now
    news = texts["NEWS"]
    dates = dict(re.findall(r"^Release (\d{4}[a-z]) - (\d{4}-\d\d-\d\d)", news, re.M))
    for r in releases:
        r["date"] = dates[r["name"]]
    countries = dict(line.split("\t")[:2] for line in texts["iso3166.tab"].splitlines() if line and line[0] != "#")
    places, hints = {}, {}
    for line in texts["zone.tab"].splitlines():
        if line and line[0] != "#":
            code, _, zone, *about = line.split("\t")
            places[zone] = countries[code]
            hints[zone] = about[0] if about else ""
    out = json.dumps({"releases": releases, "lines": pool, "places": places, "hints": hints}, separators=(",", ":"), ensure_ascii=False).encode()
    with open(target, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as z:
        z.write(out)
    kept = news[:news.index("Release 2014j")] if "Release 2014j" in news else news
    with open(Path(target).with_name("news.txt.gz"), "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as z:
        z.write(kept.encode())
    print(len(releases), "releases,", len(before), "zone names,", len(pool), "different clocks,", Path(target).stat().st_size, "bytes; news", len(kept))


if __name__ == "__main__":
    main(*sys.argv[1:])
