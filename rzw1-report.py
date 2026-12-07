#!/usr/bin/env python3
"""TASK-1207-RZW1 report: why does sequential zvol read throughput fall with
the width of one RAIDZ1 vdev (openzfs/zfs discussion #19277)?  From the raw
data of rzw1-bench.sh.  A row is one (width, volblocksize): widths 3 5 7 9 11
at 32K and the controls 3 and 11 at 128K; each is visited from scratch (fresh
memory-backed devices, modules, pool, zvol written once) in three passes,
the order of the rows rotated and its direction set by the parity of the
pass.  The read: fio libaio direct=1 rw=read bs=1M numjobs=4 iodepth=8 on
the raw zvol.

    rzw1-report.py LOGDIR      the summary, on stdout
    rzw1-report.py --plan      the geometry of each row and the sizing, the
                               same text as `rzw1-bench.sh plan` (no data)

LOGDIR holds raw/P<k>/<row>/ (layout.txt, pool.txt, read.json, read.cpu,
read.dev, read.zd, read.iostat.0/.1, read.window), the optional perf/<row>/
perf-top30.txt and sched/<row>/ (the scheduler=on probe), setup.txt and
time-rule.txt.  Rules, written before the run (what the four answers rest
on; the report quotes its figures and recomputes none by eye):

- per row: the median over the passes of every figure; the spread of the
  throughput = (max - min) / (2 x median);
- CPU-s/GiB = busy CPU seconds (user + nice + system + irq + softirq of
  /proc/stat, all CPUs) over the window, divided by the GiB the zvol served
  in it (the zvol block device's read sectors, else fio's rate x window);
  busy CPUs = the busy seconds over the window;
- device I/Os per MiB = the children's read I/Os completed (the block layer's
  /sys/block/<dev>/stat) over the window, summed, divided by the MiB served;
  average device I/O size = read sectors x 512 over those I/Os; the
  geometric child reads per MiB and sizes come from vdev_raidz_map_alloc()
  (the plan's table);
- aggregated share = the share of device read I/Os that `zpool iostat -r`
  counts as aggregated (the agg columns of sync and async reads), over the
  window;
- (a) CPU-s/GiB grows roughly in proportion to the child reads per MiB:
  "yes" if the ratio of w11 to w3 (32K) is at least 2.0 (the child reads
  grow x4) and the straight-line fit over the five 32K widths has R^2 >=
  0.90; "partly" if the ratio is at least 1.25 otherwise; "no" below that;
- (b) aggregation merges the narrow child reads: "yes" if the average device
  I/O size at widths 9 and 11 (32K) is at least 1.5 x the geometric child
  size; "no" if it is below 1.1 x at every width of 32K; else "partly";
- (c) throughput bound by CPU: "yes" if the busy CPUs at widths 7 to 11 are
  at least 80 % of the CPUs; otherwise not by total CPU time, and the
  report says whether a CPU is saturated (a single-thread limit) and which
  of throughput, device I/Os per second and busy CPUs is flattest over
  widths 7 to 11;
- (d) 128K at width 11 recovers width 3's throughput: "yes" if w11-128K is
  at least 0.90 x w3-32K; "partly" if at least 0.5 x and at least 1.2 x
  w11-32K; else "no".
"""

import itertools
import json
import math
import os
import re
import statistics
import sys
import time

ROWS = ((3, "32K"), (5, "32K"), (7, "32K"), (9, "32K"), (11, "32K"),
        (3, "128K"), (11, "128K"))
VOL_G = 8
VM_MEM_MIB = 32768
ARC_CAP_MIB = 4096
SLACK_MIB = 3072
UTIL_MAX = 70
EXPECT_READS = {(3, "32K"): 64, (5, "32K"): 128, (7, "32K"): 192,
                (9, "32K"): 256, (11, "32K"): 256, (3, "128K"): 16,
                (11, "128K"): 80}
EXPECT_SIZES = {(3, "32K"): "2x16K", (5, "32K"): "4x8K",
                (7, "32K"): "2x8K+4x4K", (9, "32K"): "8x4K",
                (11, "32K"): "8x4K", (3, "128K"): "2x64K",
                (11, "128K"): "2x16K+8x12K"}
# the columns of `zpool iostat -r -H -p`, after the size label
HCOLS = ("sync_read_ind", "sync_read_agg", "sync_write_ind",
         "sync_write_agg", "async_read_ind", "async_read_agg",
         "async_write_ind", "async_write_agg", "scrub_ind", "scrub_agg",
         "trim_ind", "trim_agg", "rebuild_ind", "rebuild_agg")


def vbytes(vb):
    return int(vb[:-1]) * 1024


def rowid(w, vb):
    return f"w{w}-{vb}"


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
    mx = max(alloc_mib(w, v) for ww, v in ROWS if ww == w)
    return (mx * 3 + w * 2 * 1024 - 1) // (w * 2 * 1024)


def memory_line(mem):
    dev = max(alloc_mib(w, v) for w, v in ROWS)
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
    out("| row | width | volblocksize | child reads per block | child read "
        "sizes | child reads per MiB | expected per MiB | zvol allocation "
        "MiB | device GiB | pool raw GiB | full % |")
    out("|---|---|---|---|---|---|---|---|---|---|---|")
    bad = 0
    total = 0
    for w, v in ROWS:
        total += 1
        g, sz = geom(w, v)
        rp = reads_per_mib(w, v)
        ex = EXPECT_READS.get((w, v), "none")
        exs = EXPECT_SIZES.get((w, v), "none")
        a = alloc_mib(w, v)
        gb = devgb(w)
        raw = w * gb
        pct = a * 100 // (raw * 1024)
        out(f"| {rowid(w, v)} | {w} | {v} | {g} | {sz} | {rp} | {ex} | {a} "
            f"| {gb} | {raw} | {pct} |")
        if str(rp) != str(ex):
            out(f"FAIL {rowid(w, v)}: {rp} child reads per MiB, expected "
                f"{ex}")
            bad += 1
        if sz != exs:
            out(f"FAIL {rowid(w, v)}: child reads {sz}, expected {exs}")
            bad += 1
        if pct > UTIL_MAX:
            out(f"FAIL {rowid(w, v)}: {pct} % of the raw pool allocated, "
                f"at most {UTIL_MAX}")
            bad += 1
    out("")
    prev = 0
    for w, v in ROWS:
        if v != "32K":
            continue
        c = reads_per_mib(w, "32K")
        if c < prev:
            out(f"FAIL 32K: child reads per MiB fall at width {w}")
            bad += 1
        prev = c
    if reads_per_mib(9, "32K") != reads_per_mib(11, "32K"):
        out("FAIL 32K: widths 9 and 11 do not give the same child reads")
        bad += 1
    if total != 7:
        out(f"FAIL {total} rows, expected 7")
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
        "128K); child reads per MiB 64 128 192 256 256 at 32K and 16 80 at "
        "128K, each equal to its hand-written expectation, sizes as well; "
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


def load_row(d, w, vb):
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
        v["bytes_ratio"] = dev["sectors"] * 512 / (v["data_mib"] * 2**20)
        v["dev_iops"] = dev["ios"] / dt if dt else None
        v["wios"] = dev["wios"]
    else:
        v.update(dev_ios_mib=None, dev_merge_mib=None, avg_kib=None,
                 bytes_ratio=None, dev_iops=None, wios=None)
    h = hist_delta(load_hist(os.path.join(d, "read.iostat.0")),
                   load_hist(os.path.join(d, "read.iostat.1")))
    v["hist"] = h
    if h:
        t = {c: sum(b[c] for b in h.values()) for c in HCOLS}
        ind = t["sync_read_ind"] + t["async_read_ind"]
        agg = t["sync_read_agg"] + t["async_read_agg"]
        v["h_tot"] = t
        v["agg_share"] = 100.0 * agg / (ind + agg) if ind + agg else None
        v["ind_by_size"] = {s: b["sync_read_ind"] + b["async_read_ind"]
                            for s, b in h.items()
                            if b["sync_read_ind"] + b["async_read_ind"]}
        v["agg_by_size"] = {s: b["sync_read_agg"] + b["async_read_agg"]
                            for s, b in h.items()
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
        for w, vb in ROWS:
            v = load_row(os.path.join(raw, pn, rowid(w, vb)), w, vb)
            if v:
                data[(pn, w, vb)] = v
    return passes, data


# ------------------------------------------------------------ statistics

def fmt(x, nd=1):
    return "n/a" if x is None else f"{x:.{nd}f}"


def vals(data, passes, w, vb, key):
    return [data[(p, w, vb)][key] for p in passes
            if (p, w, vb) in data and data[(p, w, vb)].get(key) is not None]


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


def linfit(xs, ys):
    """slope, intercept, R^2 of the least-squares line."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    b = sxy / sxx
    return b, my - b * mx, (sxy * sxy) / (sxx * syy)


def row_summary(data, passes):
    """{(w, vb): medians}"""
    res = {}
    for w, vb in ROWS:
        m = {"n": len(vals(data, passes, w, vb, "mibs"))}
        if not m["n"]:
            continue
        for k in ("mibs", "cpu_gib", "busy_cpus", "dev_ios_mib", "avg_kib",
                  "agg_share", "dev_iops", "dev_merge_mib", "bytes_ratio",
                  "p50", "p99", "sat90", "maxcpu", "ncpu", "win_mibs",
                  "zd_ratio", "steal"):
            m[k] = med(vals(data, passes, w, vb, k))
        xs = vals(data, passes, w, vb, "mibs")
        m["min"], m["max"], m["spread"] = min(xs), max(xs), spread(xs)
        res[(w, vb)] = m
    return res


# -------------------------------------------------------------- sections

def section_setup(logdir, raw, passes):
    print("## 1. Setup as observed\n")
    lay = {}
    for p in passes:
        for w, vb in ROWS:
            f = os.path.join(raw, p, rowid(w, vb), "layout.txt")
            if os.path.exists(f):
                lay[(p, w, vb)] = f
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
        print("- What ZFS sees (vdev properties, `zpool get ... "
              "all-vdevs`): " + "; ".join(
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
        for w, vb in ROWS:
            pf = os.path.join(raw, p, rowid(w, vb), "pool.txt")
            if os.path.exists(pf):
                print(f"- {rowid(w, vb)} prewrite and pool allocation "
                      f"({p}): " + "; ".join(
                          " ".join(x) for k, xs in kv(pf).items()
                          for x in xs[:1]) + ".")
    print()


def table_rows(res):
    print("## 2. Per row: median over the passes\n")
    print("Throughput is fio's MiB/s of the whole timed run; CPU-s/GiB, "
          "busy CPUs, device I/Os per MiB and the aggregated share are over "
          "the measurement window (1 s after the ramp to 1 s before the "
          "end).  Geometric = vdev_raidz_map_alloc()'s child reads per MiB "
          "of zvol data and their average size.  p50/p99 are fio's clat.\n")
    print("| width | volblocksize | passes | MiB/s median | spread "
          "(min-max) | CPU-s/GiB | busy CPUs | device I/Os per MiB | "
          "geometric child reads per MiB | device / geometric | average "
          "device I/O KiB | geometric child KiB | aggregated share | "
          "p50 ms | p99 ms |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for w, vb in ROWS:
        m = res.get((w, vb))
        if not m:
            print(f"| {w} | {vb} | 0 | n/a | | | | | "
                  f"{reads_per_mib(w, vb)} | | | "
                  f"{child_kib(w, vb):.2f} | | | |")
            continue
        g = reads_per_mib(w, vb)
        print(f"| {w} | {vb} | {m['n']} | {m['mibs']:.0f} | "
              f"{100 * (m['spread'] or 0):.1f} % ({m['min']:.0f}-"
              f"{m['max']:.0f}) | {fmt(m['cpu_gib'], 2)} | "
              f"{fmt(m['busy_cpus'], 1)} | {fmt(m['dev_ios_mib'], 1)} | {g} "
              f"| {fmt(m['dev_ios_mib'] / g if m['dev_ios_mib'] else None, 3)}"
              f" | {fmt(m['avg_kib'], 2)} | {child_kib(w, vb):.2f} | "
              f"{fmt(m['agg_share'], 1)} % | "
              f"{fmt(m['p50'] / 1000 if m['p50'] else None, 2)} | "
              f"{fmt(m['p99'] / 1000 if m['p99'] else None, 2)} |")
    print()
    print("Supplementary, medians: device read I/Os per second, block-layer "
          "merges per MiB, device bytes read per byte served (above 1: gap "
          "fill or readahead), the busiest CPU and how many CPUs were at "
          "least 90 % busy, steal %, and the zvol's own MiB/s over the "
          "window against fio's (a check of the window).\n")
    print("| width | volblocksize | device I/Os per s | block merges per "
          "MiB | device bytes / data bytes | CPUs at least 90 % busy (of "
          "N) | busiest CPU % | steal % | zvol window MiB/s / fio MiB/s |")
    print("|---|---|---|---|---|---|---|---|---|")
    for w, vb in ROWS:
        m = res.get((w, vb))
        if not m:
            continue
        print(f"| {w} | {vb} | {fmt(m['dev_iops'], 0)} | "
              f"{fmt(m['dev_merge_mib'], 2)} | {fmt(m['bytes_ratio'], 3)} | "
              f"{fmt(m['sat90'], 0)} (of {fmt(m['ncpu'], 0)}) | "
              f"{fmt(m['maxcpu'], 1)} | {fmt(m['steal'], 2)} | "
              f"{fmt(m['zd_ratio'], 3)} |")
    print()


def size_label(s):
    return f"{s // 1024}K" if s >= 1024 else str(s)


def table_hist(data, passes):
    print("### Request-size histogram of the pool (`zpool iostat -r`), "
          "medians over the passes\n")
    print("Reads completed at the leaves over the window, per second: "
          "individual (ind) and aggregated (agg), sync and async.  The "
          "largest bucket of each is given with its share of that "
          "column.\n")
    print("| width | volblocksize | sync ind /s | sync agg /s | async ind "
          "/s | async agg /s | aggregated share | main ind bucket | main "
          "agg bucket |")
    print("|---|---|---|---|---|---|---|---|---|")
    for w, vb in ROWS:
        ps = [p for p in passes if (p, w, vb) in data and
              data[(p, w, vb)].get("h_tot")]
        if not ps:
            continue

        def per_s(c):
            return med([data[(p, w, vb)]["h_tot"][c] /
                        data[(p, w, vb)]["dt"] for p in ps])

        def main(key):
            agg = {}
            for p in ps:
                for s, n in data[(p, w, vb)][key].items():
                    agg[s] = agg.get(s, 0) + n
            tot = sum(agg.values())
            if not tot:
                return "none"
            s = max(agg, key=lambda k: agg[k])
            return f"{size_label(s)} ({100 * agg[s] / tot:.0f} %)"
        print(f"| {w} | {vb} | {fmt(per_s('sync_read_ind'), 0)} | "
              f"{fmt(per_s('sync_read_agg'), 0)} | "
              f"{fmt(per_s('async_read_ind'), 0)} | "
              f"{fmt(per_s('async_read_agg'), 0)} | "
              f"{fmt(med([data[(p, w, vb)]['agg_share'] for p in ps]), 1)} % "
              f"| {main('ind_by_size')} | {main('agg_by_size')} |")
    print()


def section_perf(logdir):
    print("## 3. perf: top symbols by self time, width 3 against width 11 "
          "(32K)\n")
    tops = {}
    for r in ("w3-32K", "w11-32K"):
        f = os.path.join(logdir, "perf", r, "perf-top30.txt")
        syms = []
        try:
            with open(f) as fh:
                for ln in fh:
                    m = re.match(r"\s*([\d.]+)%\s+\[(.)\]\s+(.*\S)", ln)
                    if m:
                        syms.append((m.group(3), m.group(2),
                                     float(m.group(1))))
        except OSError:
            pass
        tops[r] = syms
    if not any(tops.values()):
        print("Not run, or nothing captured (see driver.log: `perf` "
              "prints the reason when `perfprobe` fails).\n")
        return
    print("`perf record -a -g -F 499` for 15 s during a read run of each "
          "row (outside the measured data), `perf report --no-children "
          "--sort symbol`, the top 30 of each; `[k]` kernel (the zfs and "
          "spl modules included), `[.]` user.\n")
    a = {s: (m, p) for s, m, p in tops["w3-32K"]}
    b = {s: (m, p) for s, m, p in tops["w11-32K"]}
    names = sorted(set(a) | set(b), key=lambda s: -max(
        a.get(s, ("", 0))[1], b.get(s, ("", 0))[1]))
    print("| symbol | | self % w3 | self % w11 | w11 / w3 |")
    print("|---|---|---|---|---|")
    for s in names:
        x = a.get(s)
        y = b.get(s)
        print(f"| {s} | {(x or y)[0]} | {fmt(x[1], 2) if x else '-'} | "
              f"{fmt(y[1], 2) if y else '-'} | "
              f"{fmt(y[1] / x[1], 2) if x and y and x[1] else '-'} |")
    print()


def section_sched(logdir, res):
    print("## 6. Probe: vdev property scheduler=on (outside the measured "
          "data)\n")
    rows = []
    for w, vb in ((3, "32K"), (11, "32K")):
        d = os.path.join(logdir, "sched", rowid(w, vb))
        v = load_row(d, w, vb) if os.path.isdir(d) else None
        rows.append((w, vb, v))
    if not any(v for *_, v in rows):
        print("Not run.\n")
        return
    print("One visit of each row with `zpool set scheduler=on` on every "
          "leaf, against the medians of the passes (scheduler=auto): "
          "does the vdev queue then merge the narrow child reads?\n")
    print("| width | scheduler | MiB/s | CPU-s/GiB | device I/Os per MiB | "
          "average device I/O KiB | aggregated share |")
    print("|---|---|---|---|---|---|---|")
    for w, vb, v in rows:
        m = res.get((w, vb))
        if m:
            print(f"| {w} | auto (median of {m['n']}) | {m['mibs']:.0f} | "
                  f"{fmt(m['cpu_gib'], 2)} | {fmt(m['dev_ios_mib'], 1)} | "
                  f"{fmt(m['avg_kib'], 2)} | {fmt(m['agg_share'], 1)} % |")
        if v:
            print(f"| {w} | on (one run) | {v['mibs']:.0f} | "
                  f"{fmt(v['cpu_gib'], 2)} | {fmt(v['dev_ios_mib'], 1)} | "
                  f"{fmt(v['avg_kib'], 2)} | {fmt(v['agg_share'], 1)} % |")
    print()


def noise(raw, passes, data):
    print("## 4. Noise\n")
    print("| pass | start-end (UTC) | s | order | highest steal % | rows "
          "with steal > 1 % |")
    print("|---|---|---|---|---|---|")
    for p in passes:
        vs = [(w, vb, data[(p, w, vb)]) for w, vb in ROWS
              if (p, w, vb) in data]
        st = [v["steal"] for *_, v in vs if v["steal"] is not None]
        hi = [f"{rowid(w, vb)} {v['steal']:.2f}" for w, vb, v in vs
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
    for w, vb in ROWS:
        cells = []
        for p in passes:
            o = pass_order(raw, p)
            r = rowid(w, vb)
            pos = o.index(r) + 1 if r in o else None
            v = data.get((p, w, vb))
            cells.append(f"{pos}: {v['mibs']:.0f}" if v and pos else "n/a")
        print(f"| {rowid(w, vb)} | " + " | ".join(cells) + " |")
    print()


def answers(res, logdir):
    """The four answers, as sentences."""
    out = []
    r32 = {w: res.get((w, "32K")) for w in (3, 5, 7, 9, 11)}
    # (a)
    if all(r32[w] and r32[w]["cpu_gib"] for w in r32):
        xs = [reads_per_mib(w, "32K") for w in (3, 5, 7, 9, 11)]
        ys = [r32[w]["cpu_gib"] for w in (3, 5, 7, 9, 11)]
        ratio = ys[-1] / ys[0]
        fit = linfit(xs, ys)
        verdict = "no"
        if ratio >= 2.0 and fit and fit[2] >= 0.90:
            verdict = "yes"
        elif ratio >= 1.25:
            verdict = "partly"
        extra = ""
        if fit:
            b, a0, r2 = fit
            extra = (f"; straight-line fit CPU-s/GiB = {a0:.2f} + "
                     f"{b * 1e3:.3f} x 10^-3 x child reads per MiB, R^2 "
                     f"{r2:.3f}, i.e. {b / 1024 * 1e6:.2f} CPU-us per child "
                     f"read, {100 * b * xs[-1] / ys[-1]:.0f} % of w11's "
                     "CPU-s/GiB")
        out.append(
            f"(a) CPU-s/GiB grows with the width roughly in proportion to "
            f"the child reads per MiB: {verdict.upper()}.  At 32K it is "
            + ", ".join(f"w{w} {fmt(r32[w]['cpu_gib'], 2)}"
                        for w in (3, 5, 7, 9, 11)) +
            f" while the child reads per MiB are {', '.join(map(str, xs))}: "
            f"w11/w3 CPU-s/GiB x{ratio:.2f} against child reads x"
            f"{xs[-1] / xs[0]:.2f}{extra}.")
    else:
        out.append("(a) not answerable: CPU-s/GiB is missing for some "
                   "width of 32K.")
    # (b)
    if all(r32[w] and r32[w]["avg_kib"] for w in r32):
        q = {w: r32[w]["avg_kib"] / child_kib(w, "32K") for w in r32}
        if q[9] >= 1.5 and q[11] >= 1.5:
            verdict = "yes"
        elif max(q.values()) < 1.1:
            verdict = "no"
        else:
            verdict = "partly"
        out.append(
            f"(b) Aggregation merges the narrow child reads: "
            f"{verdict.upper()}.  Average device I/O size against the "
            "geometric child size at 32K: " + ", ".join(
                f"w{w} {r32[w]['avg_kib']:.2f} KiB vs "
                f"{child_kib(w, '32K'):.2f} KiB (x{q[w]:.2f})"
                for w in (3, 5, 7, 9, 11)) +
            "; aggregated share of device read I/Os (zpool iostat -r) " +
            ", ".join(f"w{w} {fmt(r32[w]['agg_share'], 1)} %"
                      for w in (3, 5, 7, 9, 11)) +
            "; device I/Os per MiB " + ", ".join(
                f"w{w} {fmt(r32[w]['dev_ios_mib'], 1)}"
                for w in (3, 5, 7, 9, 11)) + " against the geometric " +
            ", ".join(str(reads_per_mib(w, "32K"))
                      for w in (3, 5, 7, 9, 11)) + ".")
    else:
        out.append("(b) not answerable: the device counters are missing "
                   "for some width of 32K.")
    # (c)
    hi = [r32[w] for w in (7, 9, 11) if r32[w]]
    if hi and all(m["busy_cpus"] is not None and m["ncpu"] for m in hi):
        n = hi[0]["ncpu"]
        frac = [m["busy_cpus"] / m["ncpu"] for m in hi]
        sat = max(m["sat90"] or 0 for m in hi)
        if min(frac) >= 0.80:
            what = "YES, bound by CPU (busy CPUs at least 80 % of the CPUs)"
        elif sat >= 1:
            what = (f"NO, not by total CPU time, but {sat:g} CPUs reach "
                    "90 % busy: a thread-level limit (a single taskq or "
                    "request thread) is possible; read it with the perf "
                    "symbols")
        else:
            what = ("NO, not by CPU: busy CPUs are below 80 % of the CPUs "
                    "and no CPU is saturated, so something else limits it "
                    "(queue depth, the device model, a lock)")
        tp = cv([m["mibs"] for m in hi])
        io = cv([m["dev_iops"] for m in hi if m["dev_iops"]])
        bz = cv([m["busy_cpus"] for m in hi])
        flat = {k: x for k, x in (("throughput", tp), ("device I/Os per "
                                                       "second", io),
                                  ("busy CPUs", bz)) if x is not None}
        fl = min(flat, key=lambda k: flat[k]) if flat else "n/a"
        out.append(
            f"(c) Throughput bound by CPU: {what}.  Busy CPUs of {n}: " +
            ", ".join(f"w{w} {fmt(r32[w]['busy_cpus'], 1)}"
                      for w in (3, 5, 7, 9, 11) if r32[w]) +
            f" (CPUs at least 90 % busy at w11: {fmt(r32[11]['sat90'], 0)}"
            f", busiest {fmt(r32[11]['maxcpu'], 1)} %); over widths 7 to "
            "11 the variation (coefficient) of throughput is " +
            f"{fmt(100 * tp if tp is not None else None, 1)} %, of device "
            f"I/Os per second {fmt(100 * io if io is not None else None, 1)}"
            f" %, of busy CPUs {fmt(100 * bz if bz is not None else None, 1)}"
            f" %: the flattest is {fl}.")
    else:
        out.append("(c) not answerable: CPU figures are missing for widths "
                   "7 to 11 of 32K.")
    # (d)
    a, c, d = res.get((3, "32K")), res.get((11, "32K")), res.get((11, "128K"))
    e = res.get((3, "128K"))
    if a and c and d:
        r1 = d["mibs"] / a["mibs"]
        r2 = d["mibs"] / c["mibs"]
        if r1 >= 0.90:
            v = "YES"
        elif r1 >= 0.5 and r2 >= 1.2:
            v = "PARTLY"
        else:
            v = "NO"
        out.append(
            f"(d) volblocksize 128K at width 11 recovers width 3's "
            f"throughput: {v}.  w11/128K {d['mibs']:.0f} MiB/s is "
            f"x{r1:.2f} of w3/32K ({a['mibs']:.0f}) and x{r2:.2f} of "
            f"w11/32K ({c['mibs']:.0f}); its device I/Os per MiB "
            f"{fmt(d['dev_ios_mib'], 1)} (geometric {reads_per_mib(11, '128K')}"
            f") against w3/32K {fmt(a['dev_ios_mib'], 1)}; CPU-s/GiB "
            f"{fmt(d['cpu_gib'], 2)} against {fmt(a['cpu_gib'], 2)}" +
            (f"; control w3/128K {e['mibs']:.0f} MiB/s (x"
             f"{e['mibs'] / a['mibs']:.2f} of w3/32K)" if e else "") + ".")
    else:
        out.append("(d) not answerable: a row of the comparison is missing.")
    return out


def appendix(raw, passes, data):
    print("## Appendix: MiB/s per row and pass\n")
    print("| row | " + " | ".join(passes) + " |")
    print("|---|" + "---|" * len(passes))
    for w, vb in ROWS:
        print(f"| {rowid(w, vb)} | " + " | ".join(
            fmt(data[(p, w, vb)]["mibs"], 0) if (p, w, vb) in data else "n/a"
            for p in passes) + " |")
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
        sys.exit("usage: rzw1-report.py LOGDIR | --plan")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1207-RZW1 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}.\n")
    for p in passes:
        print(f"- {p}: {' '.join(pass_order(raw, p))}")
    print()
    res = row_summary(data, passes)
    section_setup(logdir, raw, passes)
    time_rule(logdir)
    table_rows(res)
    table_hist(data, passes)
    section_perf(logdir)
    noise(raw, passes, data)
    section_sched(logdir, res)
    appendix(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(answers(res, logdir)) + "\n")
    print(f"Raw data: {raw}/P<k>/<row>/ (read.json, read.cpu, read.dev, "
          "read.zd, read.iostat.0/.1, layout.txt, pool.txt), "
          f"{logdir}/perf/, {logdir}/sched/, {logdir}/driver.log.")


if __name__ == "__main__":
    main()
