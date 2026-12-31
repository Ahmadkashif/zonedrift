#!/bin/sh
# Fetch every tz database release since 2015 (about 25 MB) into data/rel, one request a second. Stops at the first refusal.
set -eu
cd "$(dirname "$0")/.."
mkdir -p data/rel
base=https://data.iana.org/time-zones/releases
curl -sSfL -A public-data-fetch -o data/index.html "$base/"
for name in $(grep -oE 'tzdata20(1[5-9]|[2-9][0-9])[a-z]\.tar\.gz' data/index.html | sort -u); do
  [ -s "data/rel/$name" ] && continue
  curl -sSfL -A public-data-fetch -o "data/rel/$name.part" "$base/$name"
  mv "data/rel/$name.part" "data/rel/$name"
  sleep 1
done
ls data/rel | wc -l
