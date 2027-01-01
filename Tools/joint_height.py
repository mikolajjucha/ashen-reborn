"""Periodic height and glTF normals from colour and game normals. No UE writes.

Run from the root, e.g. python Tools/joint_height.py --map L01_A --out Runs/joints
or --all / --list names.txt. To include entity GLBs pass --entities. For one
pair use --color D.png --normal N.png --ppm 160. Outputs are isolated per
map and group. H is 8-bit height, never metalness (L00). With --pack use
existing Look masks as templates, preserving roughness and wetness. Rules are optional JSON:
{key: {"kind":"blocks", "strength":0.8, "mask":"relative.png"}}. Masks are
white joints on black. "add" repairs omissions without replacing detection.
"""
import argparse
import hashlib
import json
import mmap
import os
import resource
from pathlib import Path
import re
import struct
import threading

import numpy as np
from PIL import Image

from l00_walls import blur, distance, height, label, linked, valley
from l00_look_mats import image

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
RULES = PRIVATE / "JointHeight/rules.json"
LOCK = threading.Lock()
KINDS = ("weathered", "blocks", "paving", "boards", "shingles", "architecture", "plain")


def resize(a, size):
    """Bilinear interpolation through the wrap, including the half texel."""
    for axis, n in enumerate(size[::-1]):
        if n == a.shape[axis]:
            continue
        p = (np.arange(n) + .5) * (a.shape[axis] / n) - .5
        j = np.floor(p).astype(int)
        f = (p - j).astype('f').reshape((-1, 1) if axis == 0 else (1, -1))
        a = a.take(j, axis, mode='wrap') * (1-f) + a.take(j+1, axis, mode='wrap') * f
    return a


def standard(a):
    return (a - a.mean()) / max(a.std(), 1.e-6)


def diff(a, axis):
    return (np.roll(a, -1, axis) - np.roll(a, 1, axis)) * .5


def zones(q, guided):
    """Close small gaps. Grow each core back to the middle of the joint.

    Nearest core via two bounded separable passes. An isolated stain on a
    single stone never creates an edge. Exclude unassigned pixels.
    """
    if guided:
        along = [sum(np.roll(q, k, ax) for k in range(-4, 5))/9 for ax in (0, 1)]
        q = np.maximum(q, 1.50 * np.maximum(*along))
    network = linked(q > 2.4, q > .52)
    dist = distance(~network, 5)
    core = label(dist > 2.9)
    sizes = np.bincount(core.ravel(), minlength=q.size+1)
    sizes[-1] = 0
    valid = sizes[core] > 38
    src = np.where(valid, core, q.size)
    d = np.where(valid, 0, 500)
    for axis in (0, 1):
        best, nearest = d.copy(), src.copy()
        for k in range(1, 14):
            for shift in (-k, k):
                cost = np.roll(d, shift, axis) + k*k
                nearest = np.where(cost < best, np.roll(src, shift, axis), nearest)
                best = np.minimum(best, cost)
        d, src = best, nearest
    rim = np.zeros_like(network)
    for axis in (0, 1):
        other = np.roll(src, 1, axis)
        delta = (src != other) & (src < q.size) & (other < q.size)
        rim |= delta | np.roll(delta, -1, axis)
    return rim & (dist < 3), network, src


def along(a, axis, radius):
    return sum(np.roll(a, k, axis) for k in range(-radius, radius+1))/(2*radius+1)


def line_field(q, kind):
    """Continuous support for long weak courses and cuts that wrap onto
    the same face. Use local line direction, not the shape of the stain."""
    scores = []
    for axis in (0, 1):
        across = 1-axis
        # The small scale follows a chipped edge. The longer scale vetoes
        # isolated pits and nail heads. Accumulate at three orientations.
        v = q.clip(-1, 4)
        aligned = along(v, axis, 8)
        if kind != "boards":
            for slope in (-.22,.22):
                oblique = sum(np.roll(v, (k,round(slope*k)), (axis,across))
                              for k in range(-8,9,2))/9
                aligned = np.maximum(aligned, .86*oblique)
        local = along(v, axis, 3)
        peak = .5*(np.roll(aligned,3,across)+np.roll(aligned,-3,across))
        support = np.minimum(aligned, .70*(aligned-peak))
        scores.append(support + .20*(local-aligned))
    return np.maximum(*scores)


def course_mask(q, along_axis, boards=False):
    """Use a regular course only if a peak survives across most of the tile.
    Across each course keep short cuts supported on both ends. Coordinates
    are periodic even for a plank that straddles the last row."""
    v = np.moveaxis(q.clip(-1,4), along_axis, 1)
    def peaks(profile, threshold, sep):
        local = np.flatnonzero((profile > np.roll(profile,1)) &
                               (profile >= np.roll(profile,-1)) & (profile > threshold))
        indices = []
        for i in local[np.argsort(-profile[local])]:
            if all(min(abs(i-j), len(profile)-abs(i-j)) >= sep for j in indices):
                indices.append(i)
        return sorted(indices)
    lines = peaks(v.mean(1), 1.18 if boards else .59, 12)
    if len(lines) < 3:
        return None
    gaps = np.diff(lines+[lines[0]+len(v)])
    if gaps.max() > 2.2*np.median(gaps):
        return None
    result = np.zeros_like(v, bool)
    cuts = 0
    for start, width in zip(lines, gaps):
        result[[start, (start+1)%len(v)]] = True
        strip = v.take(range(start+3,start+width-2), 0, mode="wrap")
        envelope = np.maximum.reduce([np.roll(strip,k,1) for k in (-1,0,1)])
        profile = .55*strip.mean(0) + .45*envelope.mean(0)
        for col in peaks(profile, 1.22 if boards else .88, max(10, int(width*.40))):
            if np.mean(envelope[:,col] > .50) < .64:
                continue
            rows = np.arange(start,start+width+1)%len(v)
            result[rows,col] = result[rows,(col+1)%v.shape[1]] = True
            cuts += 1
    if boards:
        # A continuous rail can cover the ends of multiple boards.
        rails = peaks(v.mean(0), 1.4, 12)
        spans = np.diff(rails+[rails[0]+v.shape[1]]) if rails else []
        for start, width in zip(rails, spans):
            if width < .33*v.shape[1]:
                span = np.arange(start+3,start+width-2)%v.shape[1]
                if v[lines][:,span].mean() < .56:
                    result[:,span] = False
                    result[:,[start,(start+1)%v.shape[1],(start+width)%v.shape[1]]] = True
    if not boards and cuts < len(lines)*1.5:
        return None
    return np.moveaxis(result,1,along_axis)


def detect(lum, z):
    """Confidence is a geometric heuristic, not a calibrated probability."""
    a, b = standard(valley(z, 1.3)), standard(valley(lum, 1.15))
    q = standard(a + .65*b)
    agreement = (a*b).mean()
    soft = blur(z if a.std() > .1 else lum, 1.5)
    x, y = diff(soft, 1), diff(soft, 0)
    # Fourth angular moment: rectilinear masonry, diagonal scales, cobbles.
    energy = ((x*x + y*y)**2).sum()
    orth = 1 - 8*(x*x*y*y).sum()/max(energy, 1.e-10)
    aspect = (x.var()+1.e-9)/(y.var()+1.e-9)
    skew = (standard(y)**3).mean()
    cov = np.fft.irfft2(abs(np.fft.rfft2(q))**2, q.shape) / q.size
    repeats = min(v[10:len(v)//2+1].max(initial=0) for v in (cov[0], cov[:, 0]))
    bands = [np.mean(q > 1., axis=k).std() for k in (0, 1)]
    kind = "blocks"
    if orth < -.18 or (skew < -1.7 and aspect < .65 and orth > .45):
        kind = "shingles"
    elif orth < .17 and agreement > .35:
        kind = "paving"
    elif aspect > 4 and agreement > .40 and orth > .75:
        kind = "boards"
    elif min(bands) > .073 and (aspect > 1.5 or repeats > .6 or agreement < .35):
        kind = "architecture"
    elif (aspect > 2.7 or aspect < .21) and max(bands) > .10:
        kind = "boards"
    if min(q.shape) < 40 or max(q.shape) > 5*min(q.shape) or q.std() < .1:
        return "plain", 0., np.zeros_like(q, bool), np.zeros_like(q)
    if kind == "architecture" and orth > .91 and aspect > 2 and repeats < .72:
        kind = "blocks"
    if kind == "architecture" and .37 < aspect < .85 and orth > .56 and repeats < .48:
        kind = "blocks"
    rim, mask, ids = zones(q, kind in ("blocks", "shingles", "paving"))
    sizes = np.bincount(ids.ravel(), minlength=q.size+1)
    largest = sizes.max()/q.size
    support = (rim & mask).sum()/max(rim.sum(), 1)
    count = (sizes[:-1] > 70).sum()
    # Sparse cracks and a dominant, unbroken region are poor evidence.
    score = min(1., (1-largest)*1.48, rim.mean()*60, support,
                max(0., (support-.66)*4), count/4)
    if kind == "paving":
        score = min(score, max(0., agreement*1.6), count/55)
    if kind == "blocks":
        score = min(score, max(0., (support-.785)*6), max(0., (orth-.14)*3.))
        if count > 4 and largest > .32:
            score = min(score, .45)
        if max(bands) > .1 and min(bands) > .05 and support < .89 and aspect > 1.25:
            kind = "architecture"
    if kind == "architecture" and support > .76 and score > .4:
        score = min(.88, support)
    if kind == "boards" and aspect < .1:
        kind = "architecture"
    support_map = np.zeros_like(q)
    if kind in ("boards", "blocks") and orth > .15:
        support_map = line_field(q, kind)
        if kind == "boards":
            planks = course_mask(q, int(aspect < 1.), True)
            if planks is not None:
                rim = planks
            support_map *= 0.
        elif score >= .58 and (aspect < .36 or aspect < .7 and agreement < .4):
            courses = course_mask(q, 1)
            if courses is not None:
                rim = courses
                support_map = np.maximum(support_map, 1.55*rim)
        elif (agreement > .25 or orth > .54) and max(bands) > .044:
            # Partial brick networks keep shallow bevels. Score and
            # amplitude are separate from the presence of a closed face.
            if score < .58 or orth < .5:
                kind = "weathered"
                score = min(.86, max(agreement, orth, support*.84))
                rim[:] = False
        elif agreement < .10:
            score = 0.
    if kind == "architecture" and aspect > 6 and min(bands) > .073:
        courses = course_mask(q,1)
        if courses is not None:
            kind, rim = "blocks", courses
            support_map = np.maximum(line_field(q,kind), 1.55*rim)
    return kind, float(np.clip(score, 0, 1)), rim, support_map


def tilt(rim, kind):
    """Small deterministic plane per connected face, with circular centroid."""
    ids = label(~rim)
    keys, inv, counts = np.unique(ids, return_inverse=True, return_counts=True)
    inv = inv.reshape(ids.shape)
    rng = np.random.default_rng(42)
    offset = rng.uniform(-.064, .064, len(keys))[inv]
    for axis, n in enumerate(ids.shape):
        p = np.arange(n).reshape((-1, 1) if axis == 0 else (1, -1)) / n
        wave = np.broadcast_to(np.exp(2j*np.pi*p), ids.shape)
        c = np.bincount(inv.ravel(), wave.real.ravel()) + 1j*np.bincount(inv.ravel(), wave.imag.ravel())
        delta = ((p - np.angle(c)[inv]/(2*np.pi) + .5) % 1) - .5
        # A wrapping strip has no centre on its long axis.
        length = np.sqrt(counts[inv]).clip(10)
        gradient = rng.uniform(-.09, .09, len(keys))
        if kind == "shingles" and axis == 0:
            gradient += .20
        offset += np.where(abs(c)[inv] > .70*counts[inv],
                           np.clip(delta*n/length, -.8, .8)*gradient[inv], 0.)
    return np.where(rim | (counts[inv] < 30), 0., offset)


def load_rule(key, rules):
    if not rules or not Path(rules).is_file():
        return {}
    rule = json.loads(Path(rules).read_text()).get(key, {})
    for k in ("mask", "add"):
        if k in rule:
            rule[k] = Path(rules).parent / rule[k]
    return rule


def _generate(colour, normal, ppm, rule, original, depth):
    size = colour.size
    scale = min(1., 512/max(size))
    small = tuple(max(1, round(n*scale)) for n in size)
    lum = np.log(np.asarray(colour.convert("L").resize(small), float)+12)
    z = height(np.asarray(normal.convert("RGB").resize(small), float)/255)
    detected, score, rim, evidence = detect(lum, z)
    kind = rule.get("kind", detected if score >= .58 else "plain")
    if "mask" in rule and "kind" not in rule and kind == "plain":
        kind = "blocks"
    strength = float(rule.get("strength", 1.))
    if kind not in KINDS or not 0 <= strength <= 1.5:
        raise ValueError(rule)
    for k in ("mask", "add"):
        if k in rule:
            with Image.open(rule[k]) as im:
                manual = np.asarray(im.convert("L").resize(small, Image.Resampling.BOX)) > 40
            rim = manual if k == "mask" else rim | manual
    # Keep painted arches and trim intact. Suppress integration drift and
    # restrain isolated hollows without turning the ornament into blocks.
    density = np.broadcast_to(np.asarray(ppm, float), (2,))
    if np.any(~np.isfinite(density)) or min(density) <= 0:
        raise ValueError("invalid px/m")
    rate = np.sqrt(density.prod())*scale
    grain = np.tanh(.45*standard(blur(z,.6)-blur(z,2.4)))
    if kind == "weathered":
        detail = blur(z, .75)-blur(z, 8)
        profile = np.tanh(np.maximum(evidence-.42, 0.)*.83)
        profile = .6*blur(profile,1.05)+.4*blur(profile,2.4)
        field = .78 - .56*profile + .105*np.tanh(standard(detail)*.72)
    elif kind in ("plain", "architecture") or not rim.any():
        detail = blur(z,.65)-blur(z, np.clip(.12*rate, 4, 23))
        if kind == "architecture":
            field = .75 + .41*np.tanh(standard(detail)*.53)
        else:
            field = .69 + .14*np.tanh(standard(detail)*.55)
    else:
        width = dict(blocks=.081, paving=.045, boards=.024, shingles=.022)[kind]
        radius = np.clip(rate*width, 2.45, 7.8)
        dist = distance(~rim, 12)
        # Rounded shoulder. Blur after computing distance for smooth diagonals.
        shoulder = 1 - np.exp(-((dist+.14)/(.69*radius))**1.65)
        field = .10 + shoulder*(.76+tilt(rim, kind)*1.25)
        if kind == "blocks" and not rule.get("mask"):
            # Avoid false bridges introduced by propagation at a broken
            # joint, yet retain an actual line between merged regions.
            ridge = blur(np.clip((evidence-.36)*.76, 0, 1), .9)
            local = blur(ridge, 2.2)
            weight = np.clip(local*2.7+.12, .18, 1.)
            field = .84 + (field-.84)*weight
            field = np.minimum(field, .86 - .60*ridge - .10*local)
        field = blur(field, np.clip(.22*radius,.69,1.3))
        if kind == "shingles":
            # Keep the asymmetric overlap profile across rows.
            overlap = .60 + .34*np.tanh(standard(z - blur(z, 38))*.88)
            field = .36*field + .64*overlap
    field = np.clip(.78 + (field-.78)*strength, .05,.98)
    info = dict(kind=kind, detected=detected, confidence=round(score, 3), override=bool(rule))
    # Limit FFT memory to 512; original high frequency normal and colour
    # are evaluated at native resolution in stripes.
    h = resize(np.clip(field + .027*grain, .02,1).astype('f'), size)
    result = np.empty((size[1],size[0],3), np.uint8)
    base = np.asarray((original or normal).convert("RGB").resize(size))
    if kind == "plain" and original is not None:
        return Image.fromarray(base), h, info
    L = np.asarray(colour.convert('L'))
    gain = min(.75, .35/max(L.mean()/255,.08))
    blend = dict(plain=0., architecture=.30, weathered=.64, shingles=.47,
                 paving=.77, boards=.76, blocks=.92)[kind]
    slopes = []
    edge_gain = dict(blocks=1.65, weathered=1.45, boards=1.45, paving=1.12).get(kind, 1.)
    for axis in (1,0):
        slope = (diff(field,axis)*(-1 if axis else 1))*density[1-axis]*scale*depth*.01*edge_gain
        slopes.append(resize(slope.astype('f'), size))
    for i in range(0,size[1],128):
        s = slice(i,i+128)
        n = base[s].astype('f') / 127.5 - 1
        xy = n[...,:2] / np.maximum(n[...,2:],.36)
        if original is None:
            rows = L.take(np.arange(i-1,min(i+128,size[1])+1),0,mode='wrap').astype('f')/255
            xy *= 1.32
            xy[...,0] -= gain*diff(rows[1:-1],1)
            xy[...,1] += gain*(rows[2:]-rows[:-2])*.5
        # Replace some of the original slope near the bevel only. Bound the
        # added slope to avoid glitter at grazing incidence.
        sx,sy = slopes[0][s],slopes[1][s]
        amt = np.minimum(1.,np.hypot(sx,sy)*2.5)*blend
        xy *= 1 - .58*amt[...,None]
        xy += .94*blend*np.tanh(np.stack([sx,sy],-1)*1.2)
        n[...,:2] = xy
        n[...,2] = 1
        n /= np.linalg.norm(n,axis=-1,keepdims=True)
        result[s] = np.uint8((n+1)*127.5+.5)
    return Image.fromarray(result), h, info


def generate(colour, normal, ppm, *, key="", rules=RULES, original=None, depth=3.):
    """PIL RGB(+Y up), float H [0..1], metadata. ppm is scalar or (u,v)."""
    with LOCK:
        return _generate(colour, normal, ppm, load_rule(key, rules), original, depth)


def occlusion(cavity, h, kind):
    """Bake the occlusion of the surrounding rim into Look R. Keep
    far-field material variation, including the original contact dirt."""
    gain = dict(blocks=.88, weathered=.70, paving=.69, boards=.71, shingles=.45).get(kind, 0.)
    if not gain:
        return cavity
    size = cavity.shape[::-1]
    ratio = min(1., 1024/max(size))
    work = tuple(max(1, round(n*ratio)) for n in size)
    h = resize(h, work)
    # A range of radii suppresses the tiny pits in the grain and lets
    # adjacent stones occlude a wide joint from both sides.
    radius = np.clip(max(work)/115, 2., 12.)
    soft = blur(h, max(.6,radius*.14))
    hollow = np.maximum(blur(h,radius)-soft,0.)
    shade = np.clip(hollow*2.1 + np.maximum(.78-soft,0.)*.58, 0, 1)
    if kind in ("blocks", "boards", "paving"):
        # Contact extends beyond an already dark joint. A low pass of the
        # depression follows broad bevels without stamping an artificial
        # light direction into the albedo. Limit the effect on dense paving.
        spread, amount = dict(blocks=(1.35,1.08), boards=(1.,.79), paving=(.88,.59))[kind]
        recess = np.clip((.78-soft)*1.95, 0., 1.)
        contact = np.clip(blur(recess, radius*spread)*amount, 0., 1.)
        shade = 1 - (1-shade)*(1-contact)
    shade = resize(shade.astype("f"), size)
    return np.uint8(255 - (255-cavity)*(1-gain*shade) + .5)


def depth_cm(kind, old):
    if old <= 0:
        return old
    return max(old, dict(blocks=4.8, weathered=3.8, boards=1.95, paving=3.7).get(kind, old))


def layer(diffuse, normal, size_cm, key, depth, old, packed=None):
    """Adapter for a precomputed (relief, height, lum) tuple from relieve()."""
    ppm = 100*np.array(diffuse.size)/np.maximum(size_cm, 1.e-4)
    n, h, info = generate(diffuse, normal, ppm, key=key, original=old[0], depth=depth)
    if packed is not None:
        packed[...,0] = occlusion(packed[...,0], h, info["kind"])
    return n, h, old[2], depth_cm(info["kind"], depth)


def stamp(path):
    if path and path.is_file():
        st = path.stat()
        return [str(path), st.st_size, st.st_mtime_ns]
    return None


def overview(colour, old, normal, height):
    """Fixed light and identical framing for offline contact sheets."""
    tile = Image.new("RGB", (4*112,112), (22,22,22))
    c = colour.convert("RGB")
    c.thumbnail((112,112),Image.Resampling.LANCZOS)
    for i, picture in enumerate([c, height, old, normal]):
        pic = picture.resize(c.size, Image.Resampling.BOX)
        if i >= 2:
            n = np.asarray(pic.convert("RGB"),np.float32)/127.5-1
            lit = .33+1.15*(n@np.array([-.75,.40,.52],np.float32)).clip(0,1)
            pic = Image.fromarray(np.uint8((np.asarray(c)*lit[...,None]).clip(0,255)))
        tile.paste(pic,(112*i+(112-c.width)//2,(112-c.height)//2))
    return tile


def write_one(args, folder, key, colour, normal, ppm, depth, old_n=None, old_m=None, earth=False):
    """JSON is the commit marker. Ignore partially written or stale sets."""
    if Path(key).name != key or key in ("", ".", ".."):
        raise ValueError(f"unsafe texture key {key!r}")
    folder.mkdir(exist_ok=True, parents=True)
    template_ok = old_m and old_m.is_file()
    pack = args.complete or (args.pack and template_ok)
    legacy = bool(template_ok and old_m.parent.name == "masks")
    outputs = [folder/(key+s) for s in ("_N.png", "_H.png")]
    if pack:
        outputs.append(folder/(key+"_M.png"))
    if args.complete:
        outputs.append(folder/(key+"_review.jpg"))
    marker = folder/(key+".json")
    rule = load_rule(key, args.rules)
    sig = hashlib.sha256(Path(__file__).read_bytes())
    for item in (colour, normal):
        sig.update(str(item.size).encode())
        sig.update(item.convert("RGB").tobytes())
    for p in (rule.get("mask"), rule.get("add"), old_n, old_m):
        sig.update(repr(stamp(p)).encode())
    sig.update(repr((rule, list(ppm), depth, earth)).encode())
    sig.update(str((legacy,args.complete)).encode())
    digest = sig.hexdigest()
    if not args.force and marker.is_file():
        meta = json.loads(marker.read_text())
        if meta["digest"] == sig.hexdigest() and meta["files"] == [stamp(p) for p in outputs]:
            args.cache[digest] = marker
            print("ready", folder, key, flush=True)
            return
    if digest in args.cache:
        previous = args.cache[digest]
        info = json.loads(previous.read_text())
        for dst, item in zip(outputs,info["files"],strict=True):
            tmp = dst.with_suffix(".tmp")
            tmp.unlink(missing_ok=True)
            os.link(item[0], tmp)
            tmp.replace(dst)
        info["files"] = [stamp(p) for p in outputs]
        tmp = marker.with_suffix(".tmp")
        tmp.write_text(json.dumps(info,indent=1))
        tmp.replace(marker)
        print("reuse",folder,key,flush=True)
        return
    original = Image.open(old_n) if old_n and old_n.is_file() else None
    n, h, info = generate(colour, normal, ppm, key=key, rules=args.rules, original=original, depth=depth)
    raw_height = h
    if earth:
        h = h * .5
    a = Image.fromarray(np.uint8(h*255+.5))
    pictures = [n, a]
    if pack:
        if template_ok:
            with Image.open(old_m) as template:
                mask = template.convert("RGBA")
        else:
            # Candidate only. Transfer the red and alpha channels onto the
            # actual object's Look template at import planning time.
            mask = Image.new("RGBA", tuple(min(1024,x) for x in colour.size), (0,224,0,255))
        red = occlusion(np.asarray(mask.getchannel("R")), raw_height, info["kind"])
        mask = Image.merge("RGBA", (Image.fromarray(red), *mask.split()[1:3],
                                    mask.getchannel("A") if legacy else a.resize(mask.size, Image.Resampling.BOX)))
        pictures.append(mask)
    if args.complete:
        pictures.append(overview(colour, original or normal, n,a))
    for p, im in zip(outputs, pictures, strict=True):
        tmp = p.with_suffix(".tmp")
        if p.suffix == ".jpg":
            im.save(tmp, format="JPEG", quality=90)
        else:
            im.save(tmp, format="PNG", compress_level=2)
        tmp.replace(p)
    info.update(size=list(colour.size), template=bool(template_ok), legacy=legacy,
                fallback_normal=normal.size==(1,1))
    args.cache[digest] = marker
    info.update(digest=sig.hexdigest(), files=[stamp(p) for p in outputs], ppm=list(ppm), depth=depth_cm(info["kind"], depth))
    tmp = marker.with_suffix(".tmp")
    tmp.write_text(json.dumps(info, indent=1))
    tmp.replace(marker)
    print(folder, key, info["kind"], info["confidence"], resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)


def specs(tag):
    root = PRIVATE/(tag+"Look")
    path = root/"spec.json"
    if not path.is_file():
        return {}
    return {s["texture"]:s for r in json.loads(path.read_text())["materials"]
            for s in (r, r.get("second")) if s and "texture" in s}


def write_shared(args, folder, key, ref, row, size):
    """The embedded second layer of a shared material has no own GLB."""
    tex = ref["textures"]
    previous = args.baseline/"SharedLook/textures"
    for suffix in ("", "2"):
        if "D"+suffix not in tex:
            continue
        spec = (row.get("second") or {}) if suffix else row
        colour = Image.open(PRIVATE/"SharedTex"/(tex["D"+suffix]+".png"))
        normal = (Image.open(PRIVATE/"SharedTex"/(tex["N"+suffix]+".png"))
                  if "N"+suffix in tex else Image.new("RGB", (1,1), (128,128,255)))
        old_m = previous/(spec["mask"]+".png") if spec.get("mask") else None
        old_n = previous/(spec["relief"]+".png") if spec.get("relief") else None
        extent = spec.get("size") or row.get("size") or size
        ppm = (100*np.asarray(colour.size)/np.maximum(extent,.001) if extent
               else np.full(2, args.ppm, float))
        earth = spec.get("kind") == "earth" and ("_blend_" in key or "D2" in tex)
        write_one(args, folder/"Layer2" if suffix else folder, key, colour, normal,
                  ppm, spec.get("depth",args.depth), old_n, old_m, earth)


def batches(args, tag, shared, looks, wanted):
    # scales() is independent of the selected campaign map. The original
    # module binds RB_MAP on import and excludes the legacy L00 tag.
    import os
    value = os.environ.pop("RB_MAP", None)
    try:
        from map_look_mats import scales
    finally:
        if value is not None:
            os.environ["RB_MAP"] = value
    local = specs(tag)
    directory = PRIVATE/(tag+"Materials")
    paths = sorted(directory.glob("*.glb"))
    if args.entities:
        paths.append(PRIVATE/(tag+"Entities")/"Entities.glb")
    for path in paths:
        if not path.is_file():
            continue
        with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as glb:
            length = struct.unpack_from("<I", glb, 12)[0]
            doc = json.loads(glb[20:20+length])
            if wanted is not None and not any(re.sub("^MI?_", "", m["name"]) in wanted
                                              for m in doc.get("materials", [])):
                continue
            with memoryview(glb)[28+length:] as blob:
                sizes = scales(doc, blob)
                group = path.stem
                folder = args.out/tag/group
                for index, m in enumerate(doc.get("materials", [])):
                    key = re.sub("^MI?_", "", m["name"])
                    if wanted is not None and key not in wanted:
                        continue
                    src = m.get("pbrMetallicRoughness", {})
                    # Material-only GLBs reference the shared library.
                    ref = shared.get("MI_"+key, {})
                    if "baseColorTexture" in src:
                        colour = image(doc, blob, src["baseColorTexture"]["index"])
                        normal = (image(doc, blob, m["normalTexture"]["index"]) if "normalTexture" in m
                                  else Image.new("RGB", (1,1), (128,128,255)))
                        row = local.get(key, {})
                        previous = args.baseline/(tag+"Look")/"textures"
                        old_n = previous/(key+"_N.png")
                        old_m = previous/(key+"_M.png")
                        if tag == "L00":
                            old_m = previous.parent/"masks"/(key+"_M.png")
                            old_n = None
                        if row.get("group") != group:
                            old_n = old_m = None
                    elif "D" in ref.get("textures", {}):
                        write_shared(args, folder, key, ref, looks.get("MI_"+key) or {}, sizes.get(index))
                        yield key
                        continue
                    else:
                        print("no diffuse", tag, group, key)
                        continue
                    size = row.get("size") or sizes.get(index)
                    ppm = (100*np.asarray(colour.size)/np.maximum(size,.001) if size
                           else np.full(2, args.ppm, float))
                    earth = row.get("kind") == "earth" and ("_blend_" in key or ref.get("class") == "blend")
                    write_one(args, folder, key, colour, normal, ppm, row.get("depth", args.depth),
                              old_n, old_m, earth)
                    yield key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--map", help="campaign map name or tag")
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--color", type=Path)
    parser.add_argument("--normal", type=Path)
    parser.add_argument("--list", type=Path, help="one exported texture key per line, optionally with --map")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rules", type=Path, default=RULES)
    parser.add_argument("--baseline", type=Path, default=PRIVATE, help="read original Look PNGs here")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--pack", action="store_true")
    parser.add_argument("--entities", action="store_true")
    parser.add_argument("--ppm", type=float, default=160., help="pixels/m for standalone or missing UV data")
    parser.add_argument("--depth", type=float, default=3., help="POM depth in cm if unknown")
    parser.add_argument("--complete", action="store_true", help="also save candidate masks without a template and review tiles")
    args = parser.parse_args()
    args.cache = {}
    if args.color:
        if not args.normal or args.list:
            parser.error("--color requires --normal and cannot use --list")
        write_one(args,args.out,args.color.stem,Image.open(args.color),Image.open(args.normal),
                  np.full(2,args.ppm),args.depth)
        return
    if not (args.map or args.all or args.list):
        parser.error("select --map, --list, --all, or --color")
    wanted = None
    if args.list:
        wanted = {s.strip() for s in args.list.read_text().splitlines() if s.strip()}
        if not wanted:
            parser.error("empty texture list")
    maps = dict(re.findall(r'ASHEN_MAP\("(\w+)",\s*"(\w+)"', (ROOT/"Bridge/maps.h").read_text()))
    tags = [maps.get(args.map.upper(),args.map.upper())] if args.map else list(maps.values())
    if not set(tags).issubset(maps.values()):
        parser.error("unknown campaign map")
    meta = PRIVATE/"SharedMeta"
    shared = json.loads((meta/"materials.json").read_text())["assets"] if (meta/"materials.json").exists() else {}
    looks = json.loads((meta/"look.json").read_text()) if (meta/"look.json").exists() else {}
    found = set()
    for tag in tags:
        found.update(batches(args,tag,shared,looks,wanted))
    if wanted and wanted-found:
        parser.error("missing: "+", ".join(sorted(wanted-found)))
    if not found:
        parser.error("no textures found")


if __name__ == "__main__":
    main()
