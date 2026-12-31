"""Measure the synthetic W event, Source movement and UE present callback in one playcheck."""
import csv
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Unreal/Content/Python'))
import rb_wire

run = Path(sys.argv[1])
host = Path(os.environ['RB_HOST'])
assert (host/'.ashen-l00-sandbox').is_file()
events = {}
for line in run.with_suffix('.log').read_text().splitlines():
    fields = line.split()
    if len(fields)==3 and fields[:1]==['CHECK'] and fields[1] in ('walk','pause'):
        events[fields[1]]=int(fields[2])
start, stop = events['walk'], events['pause']
with (run/'timing.csv').open() as f:
    times = {int(r['relay_ns']):int(r['backbuffer_ns']) for r in csv.DictReader(f)}
frames = [(t, obj[1][2][1], obj[0][2][1]) for t, (_, _, obj) in
          rb_wire.replay(host/'runs'/run.name/'frames.bin') if 0 in obj and t<stop]
_, player, camera = next(row for row in reversed(frames) if row[0]<start)
# On r96guards, W moves along +Y. Ignore initial drift under one Source unit.
moved = next(t for t,y,_ in frames if t>=start and y>player+1)
shown = next(t for t,_,y in frames if t>=start and y>camera+1 and t in times)
delays = [(times[t]-t)/1e6 for t,_,_ in frames if t in times]
assert all(d>=0 for d in delays)
print(f'W → ruch gracza w RB01 {(moved-start)/1e6:.1f} ms • W → bufor z ruchem kamery {(times[shown]-start)/1e6:.1f} ms')
print(f'RB01 → bufor do pauzy • n={len(delays)} • p50 {statistics.median(delays):.1f} ms • p95 {statistics.quantiles(delays,n=100,method="inclusive")[94]:.1f} ms')
