#!/usr/bin/env python3
"""TASK-1207-RZW2 report: with the vdev queue in use (vdev property
scheduler=on, the path every release takes), does sequential zvol read
throughput fall with the width of one RAIDZ1 vdev as openzfs/zfs discussion
#19277 reports (4680 MiB/s at width 3, about 2100 at widths 7 to 11, on
NVMe), and how much of it is CPU, against scheduler=auto (the bypass of a
non-rotational block device)?  From the raw data of rzw2-bench.sh.  A row is
one (width, volblocksize, scheduler): widths 3 5 7 9 11 at 32K and 3 and 11
at 128K, each with auto and on (14 rows); each is visited from scratch (fresh
memory-backed devices, modules, pool, zvol written once with every leaf auto,
then the row's scheduler set on every leaf and read back) in up to three
passes, the order of the rows rotated and its direction set by the parity of
the pass.  The read: fio libaio direct=1 rw=read bs=1M numjobs=4 iodepth=8 on
the raw zvol.

    rzw2-report.py LOGDIR      the summary, on stdout
    rzw2-report.py --plan      the geometry of each row and the sizing, the
                               same text as `rzw2-bench.sh plan` (no data)

LOGDIR holds raw/P<k>/<row>/ (layout.txt, scheduler.txt, pool.txt, read.json,
read.cpu, read.dev, read.zd, read.iostat.0/.1, read.window), the optional
perf/<row>/perf-top30.txt, setup.txt and time-rule.txt.  Rules, written before
the run (what the answers rest on; the report quotes its figures and
recomputes none by eye).  With three passes no sign test can reach
significance (the smallest two-sided p of an exact sign test on three pairs
is 0.25): everything below is a median, a range, and whether the passes agree
in direction.

- per row: the median over the passes of every figure; the spread of the
  throughput = (max - min) / (2 x median);
- a ratio of two rows is the median of the per-pass ratios (both rows taken
  from the same pass), with the range of those ratios and how many passes lie
  below or above 1 (or below or inside a threshold);
- CPU-s/GiB = busy CPU seconds (user + nice + system + irq + softirq of
  /proc/stat, all CPUs) over the window, divided by the GiB the zvol served
  in it (the zvol block device's read sectors, else fio's rate x window);
  busy CPUs = the busy seconds over the window;
- device I/Os per MiB = the children's read I/Os completed (the block layer's
  /sys/block/<dev>/stat) over the window, summed, divided by the MiB served;
  average device I/O size = read sectors x 512 over those I/Os; the
  geometric child reads per MiB and sizes come from vdev_raidz_map_alloc()
  (the plan's table); aggregation factor = average device I/O size / the
  geometric child size (the data of one MiB over its child reads).  The
  `zpool iostat -r` histogram is raw reference data only: it counts merged
  reads in the ind columns of larger buckets, and its agg columns can stay
  at zero while the device I/Os grow;
- (a) with scheduler=on, throughput at w11-32K over w3-32K (and w9, w7):
  below 0.80 = "falls with width";
- (b) with scheduler=auto, the same ratios: all of w7, w9 and w11 within 0.90
  to 1.10 = "flat";
- (c) on/auto CPU-s/GiB per width: on costs more CPU per byte at a width if
  the ratio is above 1.2; YES if that holds at all five widths of 32K,
  PARTLY at some, NO at none;
- (d) aggregation factor with scheduler=on per width: merges if above 1.5;
  YES at all five widths of 32K, PARTLY at some, NO at none;
- (e) perf, one capture each of w3-32K and w11-32K with on and with auto: the
  top symbols by self time paired on against auto (symbols compared with all
  whitespace removed: perf report pads symbols differently per file).
"""

import json
import os
import re
import statistics
import sys
import time

GEOMS = ((3, "32K"), (5, "32K"), (7, "32K"), (9, "32K"), (11, "32K"),
         (3, "128K"), (11, "128K"))
SCHEDS = ("auto", "on")
ROWS = tuple((w, v, s) for w, v in GEOMS for s in SCHEDS)
W32 = (3, 5, 7, 9, 11)
VOL_G = 8
VM_MEM_MIB = 32768
ARC_CAP_MIB = 4096
SLACK_MIB = 3072
UTIL_MAX = 70
FALL_BELOW = 0.80
FLAT_LO, FLAT_HI = 0.90, 1.10
CPU_MORE = 1.2
MERGE_ABOVE = 1.5
EXPECT_READS = {(3, "32K"): 64, (5, "32K"): 128, (7, "32K"): 192,
                (9, "32K"): 256, (11, "32K"): 256, (3, "128K"): 16,
                (11, "128K"): 80}
EXPECT_SIZES = {(3, "32K"): "2x16K", (5, "32K"): "4x8K",
                (7, "32K"): "2x8K+4x4K", (9, "32K"): "8x4K",
                (11, "32K"): "8x4K", (3, "128K"): "2x64K",
                (11, "128K"): "2x16K+8x12K"}
PERF_ROWS = ((3, "32K", "on"), (3, "32K", "auto"),
             (11, "32K", "on"), (11, "32K", "auto"))
# the columns of `zpool iostat -r -H -p`, after the size label
HCOLS = ("sync_read_ind", "sync_read_agg", "sync_write_ind",
         "sync_write_agg", "async_read_ind", "async_read_agg",
         "async_write_ind", "async_write_agg", "scrub_ind", "scrub_agg",
         "trim_ind", "trim_agg", "rebuild_ind", "rebuild_agg")


def vbytes(vb):
    return int(vb[:-1]) * 1024


def rowid(w, vb, s=None):
    return f"w{w}-{vb}" + (f"-{s}" if s else "")


def geom(w, vb):
    """(child reads per block, sizes text) of one block of vb at width w."""
    s = vbytes(vb) // 4096
    d = w - 1
    q = s // d
    r = s - q * d
    if q == 0:
        return s, f"{s}x4K"
    if r == 0:
        return d, f"{d}x{q * 4}K"
    return d, f"{r}x{(q + 1) * 4}K+{d - r}x{q * 4}K"


def reads_per_mib(w, vb):
    return geom(w, vb)[0] * 1048576 // vbytes(vb)


def child_kib(w, vb):
    """Geometric average child read size, KiB: the data of one MiB over the
    child reads it takes (the parity column is not read)."""
    return 1024.0 / reads_per_mib(w, vb)


def alloc_mib(w, vb):
    s = vbytes(vb) // 4096
    d = w - 1
    tot = s + (s + d - 1) // d
    tot = (tot + 1) // 2 * 2
    return VOL_G * 1024 * tot // s


def devgb(w):
    mx = max(alloc_mib(w, v) for ww, v in GEOMS if ww == w)
    return (mx * 3 + w * 2 * 1024 - 1) // (w * 2 * 1024)


def memory_line(mem):
    dev = max(alloc_mib(w, v) for w, v in GEOMS)
    arc = mem // 2
    dirty = min(mem // 10, 4096)
    total = dev + arc + dirty + SLACK_MIB
    capsum = dev + ARC_CAP_MIB + dirty + SLACK_MIB
    if total <= mem:
        text = (f"NO-CAP device memory {dev}, default ARC max {arc}, dirty "
                f"{dirty}, slack {SLACK_MIB}: {total} of {mem} MiB")
    else:
        text = (f"CAP device memory {dev}, default ARC max {arc}, dirty "
                f"{dirty}, slack {SLACK_MIB}: {total} of {mem} MiB, over: "
                f"zfs_arc_max capped at {ARC_CAP_MIB}: {capsum} MiB")
    return text, (capsum <= mem or total <= mem)


def plan(out=print):
    """Print the plan table and the proof; True if it holds."""
    out("| row | width | volblocksize | scheduler | child reads per block | "
        "child read sizes | child reads per MiB | expected per MiB | zvol "
        "allocation MiB | device GiB | pool raw GiB | full % |")
    out("|---|---|---|---|---|---|---|---|---|---|---|---|")
    bad = 0
    total = 0
    for w, v, s in ROWS:
        total += 1
        g, sz = geom(w, v)
        rp = reads_per_mib(w, v)
        ex = EXPECT_READS.get((w, v), "none")
        exs = EXPECT_SIZES.get((w, v), "none")
        a = alloc_mib(w, v)
        gb = devgb(w)
        raw = w * gb
        pct = a * 100 // (raw * 1024)
        out(f"| {rowid(w, v, s)} | {w} | {v} | {s} | {g} | {sz} | {rp} | "
            f"{ex} | {a} | {gb} | {raw} | {pct} |")
        if s not in SCHEDS:
            out(f"FAIL {rowid(w, v, s)}: scheduler '{s}' is not one of: "
                f"{' '.join(SCHEDS)}")
            bad += 1
        if (w, v) not in GEOMS:
            out(f"FAIL {rowid(w, v, s)}: {w}:{v} is not a geometry")
            bad += 1
        if str(rp) != str(ex):
            out(f"FAIL {rowid(w, v, s)}: {rp} child reads per MiB, expected "
                f"{ex}")
            bad += 1
        if sz != exs:
            out(f"FAIL {rowid(w, v, s)}: child reads {sz}, expected {exs}")
            bad += 1
        if pct > UTIL_MAX:
            out(f"FAIL {rowid(w, v, s)}: {pct} % of the raw pool allocated, "
                f"at most {UTIL_MAX}")
            bad += 1
    out("")
    for w, v in GEOMS:
        for s in SCHEDS:
            n = sum(1 for r in ROWS if r == (w, v, s))
            if n != 1:
                out(f"FAIL {w}:{v} with scheduler {s}: {n} rows, expected 1")
                bad += 1
    prev = 0
    for w, v, s in ROWS:
        if v != "32K" or s != "auto":
            continue
        c = reads_per_mib(w, "32K")
        if c < prev:
            out(f"FAIL 32K: child reads per MiB fall at width {w}")
            bad += 1
        prev = c
    if reads_per_mib(9, "32K") != reads_per_mib(11, "32K"):
        out("FAIL 32K: widths 9 and 11 do not give the same child reads")
        bad += 1
    if total != 14:
        out(f"FAIL {total} rows, expected 14")
        bad += 1
    mem, ok = memory_line(VM_MEM_MIB)
    if not ok:
        bad += 1
        out("FAIL the memory does not fit")
    out(f"memory (MiB), VM {VM_MEM_MIB}: {mem}")
    if bad:
        out(f"PLAN FAILS: {bad} problems")
        return False
    out(f"PLAN OK: {total} rows (widths 3 5 7 9 11 at 32K, 3 and 11 at "
        "128K, each with scheduler auto and on); child reads per MiB 64 128 "
        "192 256 256 at 32K and 16 80 at 128K, each equal to its "
        "hand-written expectation, sizes as well; "
        f"every pool at most {UTIL_MAX} % allocated after the prewrite; the "
        "memory budget fits")
    return True


# ------------------------------------------------------------- loading

def load_json(path):
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        return None
    i = text.find("{")
    if i < 0:
        return None
    try:
        return json.loads(text[i:])
    except ValueError:
        return None


def pctl(d, key):
    """Percentile KEY of a fio percentile dict, in us."""
    if not d:
        return None
    for k, v in d.items():
        try:
            if abs(float(k) - key) < 1e-6:
                return v / 1000.0
        except ValueError:
            pass
    return None


def load_read(path):
    j = load_json(path)
    if not j or not j.get("jobs"):
        return None
    s = j["jobs"][0].get("read")
    if not s:
        return None
    lat = s.get("clat_ns", {}).get("percentile") or \
        s.get("lat_ns", {}).get("percentile")
    return {"mibs": s["bw_bytes"] / 2**20, "iops": s.get("iops"),
            "p50": pctl(lat, 50.0), "p99": pctl(lat, 99.0)}


def blocks(path):
    """{N: (time, [lines])} of a file made of '== N time' headed blocks."""
    out = {}
    cur = None
    try:
        with open(path) as f:
            for ln in f:
                if ln.startswith("== "):
                    w = ln.split()
                    cur = int(w[1])
                    out[cur] = (float(w[2]), [])
                elif cur is not None and ln.strip():
                    out[cur][1].append(ln.split())
    except (OSError, ValueError, IndexError):
        return {}
    return out


def load_cpu(path):
    """Busy CPU seconds, steal %, window, CPUs, CPUs >= 90 % busy and the
    busiest CPU's % from the two /proc/stat blocks of read.cpu."""
    b = blocks(path)
    if 0 not in b or 1 not in b:
        return None
    hz = os.sysconf("SC_CLK_TCK")

    def cpus(n):
        return {w[0]: [int(x) for x in w[1:9]] for w in b[n][1]}
    c0, c1 = cpus(0), cpus(1)
    dt = b[1][0] - b[0][0]
    if dt <= 0 or "cpu" not in c0 or "cpu" not in c1:
        return None

    def busy(a, z):
        d = [y - x for x, y in zip(a, z)]
        return d[0] + d[1] + d[2] + d[5] + d[6], sum(d) or 1
    tot_busy, tot = busy(c0["cpu"], c1["cpu"])
    d = [y - x for x, y in zip(c0["cpu"], c1["cpu"])]
    per = []
    for k in c0:
        if re.fullmatch(r"cpu\d+", k) and k in c1:
            bz, t = busy(c0[k], c1[k])
            per.append(100.0 * bz / t)
    return {"busy_s": tot_busy / hz, "steal": 100.0 * d[7] / tot, "dt": dt,
            "ncpu": len(per), "sat90": sum(1 for x in per if x >= 90.0),
            "maxcpu": max(per) if per else None}


def load_devs(path):
    """Sums over the devices of the read I/Os, merges and sectors, and the
    write I/Os, over the window, and the window's seconds."""
    b = blocks(path)
    if 0 not in b or 1 not in b:
        return None

    def tot(n):
        r = [0, 0, 0, 0]
        for w in b[n][1]:
            if w[0] != "dev":
                continue
            v = [int(x) for x in w[2:]]
            if len(v) < 3:
                raise ValueError("short device stat line")
            r[0] += v[0]
            r[1] += v[1]
            r[2] += v[2]
            r[3] += v[4] if len(v) > 4 else 0
        return r
    try:
        a, z = tot(0), tot(1)
    except ValueError:
        return None
    return {"ios": z[0] - a[0], "merges": z[1] - a[1],
            "sectors": z[2] - a[2], "wios": z[3] - a[3],
            "dt": b[1][0] - b[0][0]}


def load_hist(path):
    """{size: {column: count}} of the pool's histogram text, or None."""
    try:
        with open(path) as f:
            ls = [ln.rstrip("\n").split("\t") for ln in f]
    except OSError:
        return None
    out = {}
    seen = False
    for w in ls:
        if len(w) == 1 and w[0] and not seen:
            seen = True          # the pool's name: the first table follows
            continue
        if len(w) == len(HCOLS) + 1 and w[0].isdigit():
            try:
                out[int(w[0])] = {c: int(x) for c, x in zip(HCOLS, w[1:])}
            except ValueError:
                return None
        elif len(w) == 1 and w[0] and out:
            break                # the next vdev's table
    return out or None


def hist_delta(h0, h1):
    if not h0 or not h1:
        return None
    return {s: {c: h1[s][c] - h0.get(s, {}).get(c, 0) for c in HCOLS}
            for s in h1}


def kv(path):
    """The first 'key value...' words of a text file, as a dict of lists."""
    out = {}
    try:
        with open(path) as f:
            for ln in f:
                w = ln.split()
                if w:
                    out.setdefault(w[0], []).append(w[1:])
    except OSError:
        pass
    return out


def load_sched(path, want):
    """What the driver read back after setting the scheduler: True if the
    file says every leaf read back WANT (the last set of the file), False if
    some leaf did not, None if there is no such file."""
    try:
        with open(path) as f:
            ls = [ln.split() for ln in f]
    except OSError:
        return None
    leaves = [w[3] for w in ls if len(w) == 4 and w[0] == "leaf" and
              w[2] == "scheduler"]
    ok = any(len(w) == 6 and w[0] == "all" and w[3:5] == ["read", "back"]
             and w[5] == want for w in ls)
    if not leaves:
        return False
    return ok and all(x == want for x in leaves)


def load_row(d, w, vb, s):
    """The figures of one visit of a row (one pass)."""
    fio = load_read(os.path.join(d, "read.json"))
    if fio is None:
        return None
    v = dict(fio)
    cpu = load_cpu(os.path.join(d, "read.cpu"))
    dev = load_devs(os.path.join(d, "read.dev"))
    zd = load_devs(os.path.join(d, "read.zd"))
    dt = (cpu or {}).get("dt") or (dev or {}).get("dt")
    if dt is None:
        try:
            with open(os.path.join(d, "read.window")) as f:
                dt = float(f.read().split()[1])
        except (OSError, ValueError, IndexError):
            dt = None
    v["dt"] = dt
    v["sched_ok"] = load_sched(os.path.join(d, "scheduler.txt"), s)
    # MiB the zvol served in the window: its own counters, else fio's rate
    if zd and zd["sectors"] > 0:
        v["data_mib"] = zd["sectors"] * 512 / 2**20
        v["data_src"] = "zvol stat"
    elif dt:
        v["data_mib"] = fio["mibs"] * dt
        v["data_src"] = "fio"
    else:
        v["data_mib"] = None
        v["data_src"] = None
    v["win_mibs"] = v["data_mib"] / dt if v["data_mib"] and dt else None
    v["zd_ratio"] = (v["win_mibs"] / fio["mibs"]
                     if v["win_mibs"] and v["data_src"] == "zvol stat"
                     else None)
    gib = v["data_mib"] / 1024 if v["data_mib"] else None
    if cpu and gib:
        v.update(cpu_gib=cpu["busy_s"] / gib, busy_cpus=cpu["busy_s"] / dt,
                 steal=cpu["steal"], ncpu=cpu["ncpu"], sat90=cpu["sat90"],
                 maxcpu=cpu["maxcpu"])
    else:
        v.update(cpu_gib=None, busy_cpus=None, steal=None, ncpu=None,
                 sat90=None, maxcpu=None)
    if dev and v["data_mib"]:
        v["dev_ios_mib"] = dev["ios"] / v["data_mib"]
        v["dev_merge_mib"] = dev["merges"] / v["data_mib"]
        v["avg_kib"] = (dev["sectors"] * 512 / dev["ios"] / 1024
                        if dev["ios"] else None)
        v["agg_factor"] = (v["avg_kib"] / child_kib(w, vb)
                           if v["avg_kib"] else None)
        v["bytes_ratio"] = dev["sectors"] * 512 / (v["data_mib"] * 2**20)
        v["dev_iops"] = dev["ios"] / dt if dt else None
        v["wios"] = dev["wios"]
    else:
        v.update(dev_ios_mib=None, dev_merge_mib=None, avg_kib=None,
                 agg_factor=None, bytes_ratio=None, dev_iops=None, wios=None)
    h = hist_delta(load_hist(os.path.join(d, "read.iostat.0")),
                   load_hist(os.path.join(d, "read.iostat.1")))
    v["hist"] = h
    if h:
        t = {c: sum(b[c] for b in h.values()) for c in HCOLS}
        ind = t["sync_read_ind"] + t["async_read_ind"]
        agg = t["sync_read_agg"] + t["async_read_agg"]
        v["h_tot"] = t
        v["agg_share"] = 100.0 * agg / (ind + agg) if ind + agg else None
        v["ind_by_size"] = {sz: b["sync_read_ind"] + b["async_read_ind"]
                            for sz, b in h.items()
                            if b["sync_read_ind"] + b["async_read_ind"]}
        v["agg_by_size"] = {sz: b["sync_read_agg"] + b["async_read_agg"]
                            for sz, b in h.items()
                            if b["sync_read_agg"] + b["async_read_agg"]}
    else:
        v.update(h_tot=None, agg_share=None, ind_by_size={}, agg_by_size={})
    return v


def passes_of(raw):
    try:
        ds = os.listdir(raw)
    except OSError:
        return []
    return sorted((d for d in ds if re.fullmatch(r"P\d+", d)),
                  key=lambda d: int(d[1:]))


def pass_order(raw, name):
    try:
        with open(os.path.join(raw, name, "order.txt")) as f:
            return [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return []


def collect(raw):
    passes = passes_of(raw)
    data = {}
    for pn in passes:
        for w, vb, s in ROWS:
            v = load_row(os.path.join(raw, pn, rowid(w, vb, s)), w, vb, s)
            if v:
                data[(pn, w, vb, s)] = v
    return passes, data


# ------------------------------------------------------------ statistics

def fmt(x, nd=1):
    return "n/a" if x is None else f"{x:.{nd}f}"


def vals(data, passes, row, key):
    return [data[(p,) + row][key] for p in passes
            if (p,) + row in data and data[(p,) + row].get(key) is not None]


def med(xs):
    return statistics.median(xs) if xs else None


def spread(xs):
    if not xs:
        return None
    m = statistics.median(xs)
    return (max(xs) - min(xs)) / (2 * m) if m else None


def cv(xs):
    if len(xs) < 2 or not statistics.mean(xs):
        return None
    return statistics.pstdev(xs) / statistics.mean(xs)


def row_summary(data, passes):
    """{(w, vb, s): medians}"""
    res = {}
    for row in ROWS:
        m = {"n": len(vals(data, passes, row, "mibs"))}
        if not m["n"]:
            continue
        for k in ("mibs", "cpu_gib", "busy_cpus", "dev_ios_mib", "avg_kib",
                  "agg_factor", "agg_share", "dev_iops", "dev_merge_mib",
                  "bytes_ratio", "p50", "p99", "sat90", "maxcpu", "ncpu",
                  "win_mibs", "zd_ratio", "steal"):
            m[k] = med(vals(data, passes, row, k))
        xs = vals(data, passes, row, "mibs")
        m["min"], m["max"], m["spread"] = min(xs), max(xs), spread(xs)
        res[row] = m
    return res


def pratios(data, passes, key, num, den):
    """[(pass, ratio)] of key of row NUM over key of row DEN, same pass."""
    out = []
    for p in passes:
        a = data.get((p,) + num)
        b = data.get((p,) + den)
        if a and b and a.get(key) is not None and b.get(key):
            out.append((p, a[key] / b[key]))
    return out


def rstat(rs):
    """Median, min, max, n of a pratios list, or None."""
    xs = [r for _, r in rs]
    if not xs:
        return None
    return {"med": statistics.median(xs), "min": min(xs), "max": max(xs),
            "n": len(xs), "xs": xs}


def rtext(st, nd=2):
    if not st:
        return "n/a"
    return f"{st['med']:.{nd}f} ({st['min']:.{nd}f}-{st['max']:.{nd}f})"


def below_above(st, thr=1.0):
    if not st:
        return "n/a"
    lo = sum(1 for x in st["xs"] if x < thr)
    hi = sum(1 for x in st["xs"] if x > thr)
    return f"{lo} below, {hi} above of {st['n']}"


def agree_text(st, thr):
    """Do all passes lie on the same side of thr?"""
    if not st:
        return "no pass"
    lo = sum(1 for x in st["xs"] if x < thr)
    if lo == st["n"]:
        return f"all {st['n']} passes below {thr:.2f}"
    if lo == 0:
        return f"all {st['n']} passes at or above {thr:.2f}"
    return f"passes disagree ({lo} of {st['n']} below {thr:.2f})"


# -------------------------------------------------------------- sections

def section_setup(logdir, raw, passes, data):
    print("## 1. Setup as observed\n")
    lay = {}
    for p in passes:
        for w, vb, s in ROWS:
            f = os.path.join(raw, p, rowid(w, vb, s), "layout.txt")
            if os.path.exists(f):
                lay[(p, w, vb, s)] = f
    try:
        with open(os.path.join(logdir, "setup.txt")) as f:
            setup = f.read().strip()
    except OSError:
        setup = None
    if setup:
        print("From `setup`:\n")
        print("```\n" + setup + "\n```\n")
    if not lay:
        print("No layout.txt found.\n")
        return
    devs = set()
    rot = {}
    props = {}
    srcs = set()
    tun = {}
    zvol = set()
    for key, f in lay.items():
        try:
            with open(f) as fh:
                text = fh.read().split("\n")
        except OSError:
            continue
        in_tun = False
        in_props = False
        for ln in text:
            w = ln.split()
            if not w:
                continue
            if w[0] == "devices":
                devs.add(" ".join(w[1:]))
            elif w[0] == "blk":
                rot.setdefault(w[3], set()).add(w[1])
            elif w[0] in ("spl", "zfs") and len(w) >= 3 and \
                    w[1] in ("srcversion", "build-id"):
                srcs.add(f"{w[0]} {w[1]} {w[2]}")
            elif w[0] == "zvol":
                zvol.add(" ".join(w[1:]))
            elif ln.startswith("vdev properties"):
                in_props = True
                in_tun = False
            elif ln.startswith("tunables"):
                in_tun = True
                in_props = False
            elif in_tun and "=" in ln:
                k, _, v = ln.partition("=")
                tun.setdefault(k.strip(), set()).add(v.strip())
            elif in_props and len(w) == 3:
                props.setdefault((w[1], w[2]), set()).add(w[0])
    print("- Devices (every visit): " + "; ".join(sorted(devs)) + ".")
    print("- The block layer's rotational flag of the children: " +
          "; ".join(f"rotational={k} on {len(v)} device names"
                    for k, v in sorted(rot.items())) + ".")
    if props:
        print("- What ZFS sees at the start of every visit (vdev properties, "
              "`zpool get ... all-vdevs`): " + "; ".join(
                  f"{k[0]}={k[1]} on {len(v)} vdevs"
                  for k, v in sorted(props.items())) + ".  `rotational` is "
              "!vdev_nonrot, and vdev_nonrot decides the aggregation limit "
              "(zfs_vdev_aggregation_limit_non_rotating, 128K) and, with "
              "`scheduler=auto`, whether a non-rotational block device's "
              "I/Os are queued (and so aggregated) at all.")
    else:
        print("- What ZFS sees: the vdev properties `rotational` and "
              "`scheduler` could not be read in this tree (see layout.txt); "
              "only the block layer's flag is known.")
    ok = {}
    for key, v in data.items():
        s = key[3]
        t = ok.setdefault(s, [0, 0])
        t[1] += 1
        if v.get("sched_ok"):
            t[0] += 1
    print("- The row's scheduler, set with `zpool set scheduler=<value>` on "
          "every leaf after the prewrite (which ran with every leaf auto) "
          "and read back on every leaf (`zpool get scheduler`), as "
          "scheduler.txt of each visit records it: " + "; ".join(
              f"{s}: {a} of {b} visits read back as set"
              for s, (a, b) in sorted(ok.items())) +
          ("; a visit that did not read back stops the driver." if ok else
           "."))
    print("- Loaded modules (identical in every visit if one line per "
          "item): " + "; ".join(sorted(srcs)) + ".")
    print("- The zvol: " + "; ".join(sorted(zvol)) + ".")
    print("- Tunables as loaded (default, except zfs_arc_max if it was "
          "capped): " + "; ".join(
              f"{k}={'/'.join(sorted(v))}" for k, v in sorted(tun.items()) if
              k in ("zfs_vdev_aggregation_limit",
                    "zfs_vdev_aggregation_limit_non_rotating",
                    "zfs_vdev_read_gap_limit", "zfs_arc_max",
                    "zfs_vdev_async_read_max_active",
                    "zfs_vdev_sync_read_max_active", "zfs_prefetch_disable",
                    "zvol_threads", "zvol_num_taskqs", "zvol_request_sync",
                    "zvol_blk_mq_threads", "zvol_use_blk_mq",
                    "zvol_prefetch_bytes")) + ".")
    differ = sorted(k for k, v in tun.items() if len(v) > 1)
    print("- Tunables that differ between visits (other than zfs_arc_max "
          "being the same everywhere): " +
          (", ".join(differ) if differ else "none") + ".\n")
    for p in passes[:1]:
        for w, vb, s in ROWS:
            pf = os.path.join(raw, p, rowid(w, vb, s), "pool.txt")
            if os.path.exists(pf):
                print(f"- {rowid(w, vb, s)} prewrite and pool allocation "
                      f"({p}): " + "; ".join(
                          " ".join(x) for k, xs in kv(pf).items()
                          for x in xs[:1]) + ".")
    print()


def table_rows(res):
    print("## 2. Per row: median over the passes\n")
    print("Throughput is fio's MiB/s of the whole timed run; CPU-s/GiB, "
          "busy CPUs, device I/Os per MiB and the aggregation factor are "
          "over the measurement window (1 s after the ramp to 1 s before "
          "the end).  Geometric = vdev_raidz_map_alloc()'s child reads per "
          "MiB of zvol data and their average size; aggregation factor = "
          "average device I/O size / geometric child size (1 = nothing "
          "merged).  p50/p99 are fio's clat.\n")
    print("| width | volblocksize | scheduler | passes | MiB/s median | "
          "spread (min-max) | CPU-s/GiB | busy CPUs | device I/Os per MiB | "
          "geometric child reads per MiB | device / geometric | average "
          "device I/O KiB | geometric child KiB | aggregation factor | "
          "p50 ms | p99 ms |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for w, vb, s in ROWS:
        m = res.get((w, vb, s))
        g = reads_per_mib(w, vb)
        if not m:
            print(f"| {w} | {vb} | {s} | 0 | n/a | | | | | {g} | | | "
                  f"{child_kib(w, vb):.2f} | | | |")
            continue
        print(f"| {w} | {vb} | {s} | {m['n']} | {m['mibs']:.0f} | "
              f"{100 * (m['spread'] or 0):.1f} % ({m['min']:.0f}-"
              f"{m['max']:.0f}) | {fmt(m['cpu_gib'], 2)} | "
              f"{fmt(m['busy_cpus'], 1)} | {fmt(m['dev_ios_mib'], 1)} | {g} "
              f"| {fmt(m['dev_ios_mib'] / g if m['dev_ios_mib'] else None, 3)}"
              f" | {fmt(m['avg_kib'], 2)} | {child_kib(w, vb):.2f} | "
              f"{fmt(m['agg_factor'], 2)} | "
              f"{fmt(m['p50'] / 1000 if m['p50'] else None, 2)} | "
              f"{fmt(m['p99'] / 1000 if m['p99'] else None, 2)} |")
    print()
    print("Supplementary, medians: device read I/Os per second, block-layer "
          "merges per MiB, device bytes read per byte served (above 1: gap "
          "fill or readahead), the busiest CPU and how many CPUs were at "
          "least 90 % busy, steal %, and the zvol's own MiB/s over the "
          "window against fio's (a check of the window).\n")
    print("| width | volblocksize | scheduler | device I/Os per s | block "
          "merges per MiB | device bytes / data bytes | CPUs at least 90 % "
          "busy (of N) | busiest CPU % | steal % | zvol window MiB/s / fio "
          "MiB/s |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for w, vb, s in ROWS:
        m = res.get((w, vb, s))
        if not m:
            continue
        print(f"| {w} | {vb} | {s} | {fmt(m['dev_iops'], 0)} | "
              f"{fmt(m['dev_merge_mib'], 2)} | {fmt(m['bytes_ratio'], 3)} | "
              f"{fmt(m['sat90'], 0)} (of {fmt(m['ncpu'], 0)}) | "
              f"{fmt(m['maxcpu'], 1)} | {fmt(m['steal'], 2)} | "
              f"{fmt(m['zd_ratio'], 3)} |")
    print()


def section_sidebyside(data, passes, res):
    n = len(passes)
    print("## 3. scheduler=on against scheduler=auto, per width and "
          "volblocksize\n")
    print(f"Passes: {n}.  With {n} passes no sign test can reach "
          f"significance (the smallest two-sided p of an exact sign test on "
          f"{n} pairs is {2 * 0.5 ** n:.3g}), so this report gives medians, "
          "ranges, and whether the passes agree in direction, and claims "
          "nothing more.  on/auto is the median of the per-pass ratios (both "
          "rows from the same pass), with their range, and how many passes "
          "lie below or above 1.\n")
    print("| width | volblocksize | MiB/s auto | MiB/s on | on/auto MiB/s "
          "(min-max) | passes | CPU-s/GiB auto | CPU-s/GiB on | on/auto "
          "CPU-s/GiB (min-max) | busy CPUs auto | busy CPUs on | device "
          "I/Os per MiB auto | on | aggregation factor auto | on | p99 ms "
          "auto | p99 ms on |")
    print("|---|" + "---|" * 16)
    for w, vb in GEOMS:
        a, o = res.get((w, vb, "auto")), res.get((w, vb, "on"))
        if not a or not o:
            print(f"| {w} | {vb} | " + " | ".join(
                [fmt(a and a["mibs"], 0), fmt(o and o["mibs"], 0)] +
                ["n/a"] * 14) + " |")
            continue
        r = rstat(pratios(data, passes, "mibs", (w, vb, "on"),
                          (w, vb, "auto")))
        c = rstat(pratios(data, passes, "cpu_gib", (w, vb, "on"),
                          (w, vb, "auto")))

        def ms(m):
            return fmt(m["p99"] / 1000 if m["p99"] else None, 2)
        print(f"| {w} | {vb} | {a['mibs']:.0f} | {o['mibs']:.0f} | "
              f"{rtext(r)} | {below_above(r)} | {fmt(a['cpu_gib'], 2)} | "
              f"{fmt(o['cpu_gib'], 2)} | {rtext(c)} | "
              f"{fmt(a['busy_cpus'], 1)} | {fmt(o['busy_cpus'], 1)} | "
              f"{fmt(a['dev_ios_mib'], 1)} | {fmt(o['dev_ios_mib'], 1)} | "
              f"{fmt(a['agg_factor'], 2)} | {fmt(o['agg_factor'], 2)} | "
              f"{ms(a)} | {ms(o)} |")
    print()
    print("## 4. Width ratios within each scheduler (throughput over w3, "
          "median of the per-pass ratios)\n")
    print("| scheduler | volblocksize | width | MiB/s over w3 (min-max) | "
          "passes below 0.80 | passes within 0.90-1.10 | CPU-s/GiB over w3 "
          "(min-max) |")
    print("|---|---|---|---|---|---|---|")
    for s in SCHEDS:
        for vb, ws in (("32K", (5, 7, 9, 11)), ("128K", (11,))):
            for w in ws:
                r = rstat(pratios(data, passes, "mibs", (w, vb, s),
                                  (3, vb, s)))
                c = rstat(pratios(data, passes, "cpu_gib", (w, vb, s),
                                  (3, vb, s)))
                if r:
                    lo = sum(1 for x in r["xs"] if x < FALL_BELOW)
                    fl = sum(1 for x in r["xs"] if FLAT_LO <= x <= FLAT_HI)
                    cells = f"{lo} of {r['n']} | {fl} of {r['n']}"
                else:
                    cells = "n/a | n/a"
                print(f"| {s} | {vb} | {w} | {rtext(r)} | {cells} | "
                      f"{rtext(c)} |")
    print()


def size_label(s):
    return f"{s // 1024}K" if s >= 1024 else str(s)


def table_hist(data, passes):
    print("## 7. Reference: request-size histogram of the pool (`zpool "
          "iostat -r`), medians over the passes\n")
    print("Raw reference data, not a measure of aggregation: the merged "
          "reads of a queued vdev show up in the ind columns of the larger "
          "buckets, and the agg columns can stay at zero while the device "
          "I/Os get larger (they did in the predecessor run), so the "
          "aggregation factor of section 2 (average device I/O size from "
          "the block layer's counters over the geometric child size) is the "
          "measure.  Reads completed at the leaves over the window, per "
          "second: individual (ind) and aggregated (agg), sync and async; "
          "the largest bucket of each is given with its share of that "
          "column.\n")
    print("| width | volblocksize | scheduler | sync ind /s | sync agg /s | "
          "async ind /s | async agg /s | agg share of reads | main ind "
          "bucket | main agg bucket |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for w, vb, s in ROWS:
        ps = [p for p in passes if (p, w, vb, s) in data and
              data[(p, w, vb, s)].get("h_tot")]
        if not ps:
            continue

        def per_s(c):
            return med([data[(p, w, vb, s)]["h_tot"][c] /
                        data[(p, w, vb, s)]["dt"] for p in ps])

        def main(key):
            agg = {}
            for p in ps:
                for sz, n in data[(p, w, vb, s)][key].items():
                    agg[sz] = agg.get(sz, 0) + n
            tot = sum(agg.values())
            if not tot:
                return "none"
            sz = max(agg, key=lambda k: agg[k])
            return f"{size_label(sz)} ({100 * agg[sz] / tot:.0f} %)"
        print(f"| {w} | {vb} | {s} | {fmt(per_s('sync_read_ind'), 0)} | "
              f"{fmt(per_s('sync_read_agg'), 0)} | "
              f"{fmt(per_s('async_read_ind'), 0)} | "
              f"{fmt(per_s('async_read_agg'), 0)} | "
              f"{fmt(med([data[(p, w, vb, s)]['agg_share'] for p in ps]), 1)}"
              f" % | {main('ind_by_size')} | {main('agg_by_size')} |")
    print()


def perf_symbols(logdir, row):
    """{symbol: [kind, self %]} of one capture; the symbol with all
    whitespace removed (perf report pads symbols differently per file, so
    the same symbol must be compared without its padding)."""
    f = os.path.join(logdir, "perf", rowid(*row), "perf-top30.txt")
    syms = {}
    try:
        with open(f) as fh:
            for ln in fh:
                m = re.match(r"\s*([\d.]+)%\s+\[(.)\]\s+(.*\S)", ln)
                if m:
                    name = "".join(m.group(3).split())
                    if name in syms:
                        syms[name][1] += float(m.group(1))
                    else:
                        syms[name] = [m.group(2), float(m.group(1))]
    except OSError:
        pass
    return syms


def perf_pairs(logdir, w):
    """[(symbol, kind, pct_on, pct_auto)] of the width, by the larger share
    first, or None if neither capture exists."""
    on = perf_symbols(logdir, (w, "32K", "on"))
    au = perf_symbols(logdir, (w, "32K", "auto"))
    if not on and not au:
        return None
    names = sorted(set(on) | set(au), key=lambda n: -max(
        on.get(n, ("", 0))[1], au.get(n, ("", 0))[1]))
    return [(n, (on.get(n) or au.get(n))[0],
             on[n][1] if n in on else None, au[n][1] if n in au else None)
            for n in names]


def section_perf(logdir, res):
    print("## 5. perf: top symbols by self time, scheduler=on against "
          "auto, width 3 and width 11 (32K)\n")
    any_ = False
    for w in (3, 11):
        pairs = perf_pairs(logdir, w)
        if not pairs:
            continue
        any_ = True
        bo = (res.get((w, "32K", "on")) or {}).get("busy_cpus")
        ba = (res.get((w, "32K", "auto")) or {}).get("busy_cpus")
        if w == 3:
            print("`perf record -a -g -F 499` for 15 s during a read run of "
                  "each row (outside the measured data), `perf report "
                  "--no-children --sort symbol`, the top 30 of each; `[k]` "
                  "kernel (the zfs and spl modules included), `[.]` user.  "
                  "Symbols are paired by name with all whitespace removed.  "
                  "Self % is the share of that capture's samples, so it "
                  "can fall while the CPU spent in the symbol grows: the "
                  "CPUs column is share x the row's busy CPUs (median of "
                  "the passes), an estimate that assumes the samples are "
                  "busy time.  One capture per row: no spread.\n")
        print(f"### Width {w} (32K): busy CPUs on {fmt(bo, 1)}, auto "
              f"{fmt(ba, 1)}\n")
        print("| symbol | | self % on | self % auto | on - auto (points) | "
              "CPUs on | CPUs auto |")
        print("|---|---|---|---|---|---|---|")
        for n, k, x, y in pairs:
            d = fmt(x - y, 2) if x is not None and y is not None else "-"
            co = fmt(x / 100 * bo, 2) if x is not None and bo else "-"
            ca = fmt(y / 100 * ba, 2) if y is not None and ba else "-"
            print(f"| {n} | {k} | {fmt(x, 2) if x is not None else '-'} | "
                  f"{fmt(y, 2) if y is not None else '-'} | {d} | {co} | "
                  f"{ca} |")
        print()
    if not any_:
        print("Not run, or nothing captured (see driver.log: `perf` "
              "prints the reason when `perfprobe` fails, or the hard stop "
              "before a capture).\n")


def noise(raw, passes, data):
    print("## 6. Noise\n")
    print("| pass | start-end (UTC) | s | order | highest steal % | rows "
          "with steal > 1 % |")
    print("|---|---|---|---|---|---|")
    for p in passes:
        vs = [(w, vb, s, data[(p, w, vb, s)]) for w, vb, s in ROWS
              if (p, w, vb, s) in data]
        st = [v["steal"] for *_, v in vs if v["steal"] is not None]
        hi = [f"{rowid(w, vb, s)} {v['steal']:.2f}" for w, vb, s, v in vs
              if v["steal"] is not None and v["steal"] > 1.0]
        t = [0, 0]
        for i, f in enumerate(("t0", "t1")):
            try:
                with open(os.path.join(raw, p, f)) as fh:
                    t[i] = int(fh.read().split()[0])
            except (OSError, ValueError, IndexError):
                pass
        tm = " - ".join(time.strftime("%H:%M:%S", time.gmtime(x))
                        for x in t) if all(t) else "n/a"
        dur = f"{t[1] - t[0]}" if all(t) else "n/a"
        print(f"| {p} | {tm} | {dur} | {' '.join(pass_order(raw, p))} | "
              f"{fmt(max(st) if st else None, 2)} | "
              f"{', '.join(hi) or 'none'} |")
    print()
    print("Position in the pass (1 = first) and throughput of each row, "
          "MiB/s; a drift with the position would show here (the devices "
          "and the modules are reloaded before every row, so none is "
          "expected).\n")
    print("| row | " + " | ".join(f"{p} (position: MiB/s)" for p in passes) +
          " |")
    print("|---|" + "---|" * len(passes))
    for w, vb, s in ROWS:
        cells = []
        for p in passes:
            o = pass_order(raw, p)
            r = rowid(w, vb, s)
            pos = o.index(r) + 1 if r in o else None
            v = data.get((p, w, vb, s))
            cells.append(f"{pos}: {v['mibs']:.0f}" if v and pos else "n/a")
        print(f"| {rowid(w, vb, s)} | " + " | ".join(cells) + " |")
    print()


def answers(res, data, passes, logdir):
    """The five answers, as sentences."""
    out = []

    def ratio32(s, w):
        return rstat(pratios(data, passes, "mibs", (w, "32K", s),
                             (3, "32K", s)))

    def mibs_of(s, w):
        m = res.get((w, "32K", s))
        return m["mibs"] if m else None
    # (a) on: do the ratios fall below 0.80?
    ra = {w: ratio32("on", w) for w in (7, 9, 11)}
    if all(ra.values()):
        fall = ra[11]["med"] < FALL_BELOW
        verdict = ("YES, it falls with width" if fall else
                   "NO, it does not fall below 0.80")
        out.append(
            f"(a) With scheduler=on, sequential read throughput falls with "
            f"width: {verdict} (w11/w3 {rtext(ra[11])}, {agree_text(ra[11], FALL_BELOW)}; "
            f"w9/w3 {rtext(ra[9])}, w7/w3 {rtext(ra[7])}; threshold "
            f"{FALL_BELOW:.2f}; w3 {fmt(mibs_of('on', 3), 0)} and w11 "
            f"{fmt(mibs_of('on', 11), 0)} MiB/s, against the discussion's "
            "4680 and about 2100 on NVMe, ratio about 0.45).")
    else:
        out.append("(a) not answerable: a throughput ratio of the on rows "
                   "of 32K is missing.")
    # (b) auto: flat?
    rb = {w: ratio32("auto", w) for w in (7, 9, 11)}
    if all(rb.values()):
        flat = all(FLAT_LO <= rb[w]["med"] <= FLAT_HI for w in rb)
        r5 = ratio32("auto", 5)
        side = ""
        if not flat:
            out_ = [f"w{w} {rb[w]['med']:.2f}" for w in rb
                    if not FLAT_LO <= rb[w]["med"] <= FLAT_HI]
            side = f"; outside {FLAT_LO:.2f}-{FLAT_HI:.2f}: " + ", ".join(out_)
        out.append(
            f"(b) With scheduler=auto (the bypass) the same ratios are "
            f"flat: {'YES' if flat else 'NO'} (w11/w3 {rtext(rb[11])}, "
            f"w9/w3 {rtext(rb[9])}, w7/w3 {rtext(rb[7])}, w5/w3 "
            f"{rtext(r5)} for information; flat = w7, w9 and w11 within "
            f"{FLAT_LO:.2f}-{FLAT_HI:.2f}{side}; w3 "
            f"{fmt(mibs_of('auto', 3), 0)} and w11 "
            f"{fmt(mibs_of('auto', 11), 0)} MiB/s).")
    else:
        out.append("(b) not answerable: a throughput ratio of the auto "
                   "rows of 32K is missing.")
    # (c) CPU per byte, on / auto
    rc = {w: rstat(pratios(data, passes, "cpu_gib", (w, "32K", "on"),
                           (w, "32K", "auto"))) for w in W32}
    if all(rc.values()):
        more = [w for w in W32 if rc[w]["med"] > CPU_MORE]
        verdict = ("YES" if len(more) == len(W32) else
                   "PARTLY" if more else "NO")
        extra = rstat(pratios(data, passes, "cpu_gib", (11, "128K", "on"),
                              (11, "128K", "auto")))
        out.append(
            f"(c) scheduler=on costs more CPU per byte than auto (on/auto "
            f"CPU-s/GiB above {CPU_MORE}): {verdict} (" + ", ".join(
                f"w{w} {rtext(rc[w])}" for w in W32) + "; above the "
            f"threshold at widths {', '.join(map(str, more)) or 'none'}; "
            f"CPU-s/GiB on " + ", ".join(
                f"w{w} {fmt(res[(w, '32K', 'on')]['cpu_gib'], 2)}"
                for w in W32 if (w, "32K", "on") in res) + ", auto " +
            ", ".join(
                f"w{w} {fmt(res[(w, '32K', 'auto')]['cpu_gib'], 2)}"
                for w in W32 if (w, "32K", "auto") in res) +
            f"; w11-128K on/auto {rtext(extra)}).")
    else:
        out.append("(c) not answerable: CPU-s/GiB is missing for a width "
                   "of 32K with on or auto.")
    # (d) aggregation factor with on
    if all(res.get((w, "32K", "on")) and
           res[(w, "32K", "on")].get("agg_factor") for w in W32):
        f = {w: res[(w, "32K", "on")]["agg_factor"] for w in W32}
        merged = [w for w in W32 if f[w] > MERGE_ABOVE]
        verdict = ("YES" if len(merged) == len(W32) else
                   "PARTLY" if merged else "NO")
        out.append(
            f"(d) With scheduler=on the vdev queue merges the narrow child "
            f"reads (aggregation factor, average device I/O size over the "
            f"geometric child size, above {MERGE_ABOVE}): {verdict} (on " +
            ", ".join(f"w{w} x{f[w]:.2f} ({res[(w, '32K', 'on')]['avg_kib']:.1f}"
                      f" KiB vs {child_kib(w, '32K'):.1f})" for w in W32) +
            "; auto " + ", ".join(
                f"w{w} x{fmt((res.get((w, '32K', 'auto')) or {}).get('agg_factor'), 2)}"
                for w in W32) + "; device I/Os per MiB on " + ", ".join(
                f"w{w} {fmt(res[(w, '32K', 'on')]['dev_ios_mib'], 1)}"
                for w in W32) + ", auto " + ", ".join(
                f"w{w} {fmt((res.get((w, '32K', 'auto')) or {}).get('dev_ios_mib'), 1)}"
                for w in W32) + ").")
    else:
        out.append("(d) not answerable: the device counters of the on rows "
                   "of 32K are missing.")
    # (e) perf
    sent = []
    for w in (3, 11):
        pairs = perf_pairs(logdir, w)
        if not pairs:
            continue
        on = perf_symbols(logdir, (w, "32K", "on"))
        au = perf_symbols(logdir, (w, "32K", "auto"))

        def top(d, n=3):
            return ", ".join(f"{k} {v[1]:.1f} %" for k, v in
                             sorted(d.items(), key=lambda kv: -kv[1][1])[:n])
        # a symbol missing from one top 30 counts as 0 there; only symbols
        # of at least 1 % in a capture are compared
        diff = [(n, (x or 0.0) - (y or 0.0)) for n, k, x, y in pairs
                if max(x or 0.0, y or 0.0) >= 1.0]
        gain = max(diff, key=lambda t: t[1]) if diff else None
        lose = min(diff, key=lambda t: t[1]) if diff else None
        only_on = [n for n, k, x, y in pairs if x is not None and y is None
                   and x >= 1.0]
        sent.append(
            f"w{w}: top on {top(on) or 'none'}; top auto "
            f"{top(au) or 'none'}" +
            (f"; largest rise with on {gain[0]} {gain[1]:+.1f} points, "
             f"largest fall {lose[0]} {lose[1]:+.1f} points (symbols of at "
             "least 1 %)" if gain else "") +
            (f"; at least 1 % in the top 30 of on only: "
             f"{', '.join(only_on[:4])}" if only_on else ""))
    if sent:
        out.append("(e) perf, top symbols by self time, on against auto, "
                   "paired by name (one capture each, shares of that "
                   "capture): " + "; ".join(sent) + ".")
    else:
        out.append("(e) not answerable: no perf capture (see section 5).")
    return out


def appendix(raw, passes, data):
    print("## Appendix: MiB/s per row and pass\n")
    print("| row | " + " | ".join(passes) + " |")
    print("|---|" + "---|" * len(passes))
    for w, vb, s in ROWS:
        print(f"| {rowid(w, vb, s)} | " + " | ".join(
            fmt(data[(p, w, vb, s)]["mibs"], 0) if (p, w, vb, s) in data
            else "n/a" for p in passes) + " |")
    print()


def time_rule(logdir):
    try:
        with open(os.path.join(logdir, "time-rule.txt")) as f:
            t = f.read().strip()
    except OSError:
        return
    print("Time rule (time-rule.txt):\n")
    print("```\n" + t + "\n```\n")


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--plan":
        sys.exit(0 if plan() else 1)
    if len(sys.argv) != 2:
        sys.exit("usage: rzw2-report.py LOGDIR | --plan")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1207-RZW2 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}.\n")
    for p in passes:
        print(f"- {p}: {' '.join(pass_order(raw, p))}")
    print()
    res = row_summary(data, passes)
    section_setup(logdir, raw, passes, data)
    time_rule(logdir)
    table_rows(res)
    section_sidebyside(data, passes, res)
    section_perf(logdir, res)
    noise(raw, passes, data)
    table_hist(data, passes)
    appendix(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(answers(res, data, passes, logdir)) + "\n")
    print(f"Raw data: {raw}/P<k>/<row>/ (read.json, read.cpu, read.dev, "
          "read.zd, read.iostat.0/.1, layout.txt, scheduler.txt, pool.txt), "
          f"{logdir}/perf/, {logdir}/driver.log.")


if __name__ == "__main__":
    main()
