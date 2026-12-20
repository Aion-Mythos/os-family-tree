#!/bin/bash
# usage: matrix.sh <tag> [file]   runs every combination and writes JSON next to the screenshots
SC=/tmp/claude-0/s/604653066988/scratchpad/ui-graph
cd "$(dirname "$0")"
for d in real 3x; do for r in gl canvas; do for dev in desktop phone; do
  node perf.js --data $d --renderer $r --device $dev --file ${2:-app.html} --json $SC/$1-$d-$r-$dev.json >/dev/null 2>$SC/$1-$d-$r-$dev.err || echo "FAIL $d $r $dev"
done; done; done
