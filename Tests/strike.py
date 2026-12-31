"""Drive one click against a fixed arena sample. Never overwrite the replay."""
import shutil
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Bridge'))
from channel import Stream, base, fmt, names, rb, strike, strike_ns, strike_start

state=next(s for _,s in rb.replay(base/'frames.bin') if s[0]==388)
start=10_000_000_000
stream=Stream()
stream.action(b'EV_ATTACK',start)
count=len(strike['frames'])
packets=[]
def sample(ns):
    return list(fmt.unpack(stream.encode(start+ns,state)))
for index in range(count):
    ns=(2*index+1)*strike_ns//(2*count)
    frame=sample(ns)
    assert frame[-3]==strike_start+index
    frame[2]=index+1
    packets.append(fmt.pack(*frame))
assert names[sample(strike_ns)[-3]].startswith('ArmsIdle')
for event,group in ((b'EV_KICK','ArmsKick'),(b'EV_BLOCK','ArmsBlock')):
    stream=Stream()
    stream.action(b'EV_ATTACK',start)
    stream.action(event,start+10_000_000)
    assert names[sample(20_000_000)[-3]].startswith(group)
    stream.action(b'EV_FREE',start+30_000_000)
    assert sample(40_000_000)[-3]<strike_start
print(f"OK • {strike['clip']} • {count} póz • {strike['duration_ms']} ms")
if len(sys.argv)>1:
    out=Path(sys.argv[1])
    out.mkdir()
    shutil.copyfile(base/'scene.json',out/'scene.json')
    (out/'shots.bin').write_bytes(b''.join(packets))
