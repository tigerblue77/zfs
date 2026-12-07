#!/usr/bin/env python3
"""TASK-1207-TQL11 report: with two write issue taskqs, does picking the
write issue taskq per zio (zio_taskq_write_spread=1, arm r12) keep the gain
of splitting z_wr_iss (zio_taskq_write_tpq=12, arm t12, TQL6's tpq12) on 4K
random O_SYNC writes and lose nothing on the one-object rows against base,
and does it change how contiguously one file is allocated?  From the raw
data of tql11-bench.sh.  The tree is the fork branch wr-iss-spread-bench
(upstream master plus the tunable zio_taskq_write_spread, default 0, which
makes a write zio with an allocator go to the ISSUE taskq io_allocator % count
as master does; with 1 it goes to gethrtime() % count, the allocator is
unchanged).  An arm is a value of zio_taskq_write_tpq and
zio_taskq_write_spread at a point n (n online CPUs of one 40 vCPU VM); in every
arm zio_taskq_write is master's default 'sync null scale null' (no wr_iss_h)
and spl is loaded without parameters:

    base  tpq 16, spread 0: one wr_iss taskq (1x25 at 32 CPUs, 1x28 at 36);
          the baseline of every point
    t12   tpq 12, spread 0: 2 wr_iss taskqs (2x12, 2x14), a write zio goes to
          io_allocator % 2
    r12   tpq 12, spread 1: the same 2 taskqs, a write zio goes to
          gethrtime() % 2

    tql11-report.py LOGDIR      the summary, on stdout
    tql11-report.py --plan      the arms of each point, their expected
                               layouts and the proof that they differ
                               (no data needed)
    tql11-report.py --frag-parse FILE
                               the figures of one `zdb -ddddd` dump of a
                               file (FILE may be gzip): blocks, pairs,
                               fraction, runs, regions, skipped, gang

LOGDIR holds raw/, check/ and, if they ran, lock/ and frag/.  The throughput
passes are raw/P<k>, each with order.txt (one line per point visited: n, then
its arms in the order they ran) and raw/P<k>/n<N>/<arm>/<row>.* ; the warm-up
raw/W1 is not reported.  Rows (J = n): z1 (one job, one file, zstd-9), zJ (J
jobs, regions of ONE file, zstd-9), vJ (J jobs, regions of ONE zvol, zstd-9)
and lJ (J jobs, regions of ONE file, lz4), all 128K sequential buffered
writes of half compressible data; sJ (4K random O_SYNC writes, one 32M file
per job; the metric is fio's IOPS) and wiJ (128K sequential buffered writes
of half compressible data, one 32M file per job, lz4).  The metric of every
other row is fio's MiB/s.  The rules are those of TASK-1207-TQL11, written
before the run, and TQL7's:

- per point n, row and non-baseline arm X, over the passes that hold X and
  base at n: ratio = X / base of the row's metric in that pass; the
  geometric mean of the ratios and the exact sign-flip permutation p
  (two-sided) of their logarithms;
- spread = (max - min) / (2 x median) of base's metric over the same
  passes;
- verdict, over at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05
  or every ratio above 1 + max(0.03, spread)); "lower" if geo <= 0.97 and
  (p <= 0.05 or every ratio below 1 - max(0.03, spread)); otherwise "no
  difference shown";
- p99 latency, CPU-seconds per GiB and the bytes written to the pool (the
  pool's io kstat over the CPU window, else the RAM disk's write sectors):
  listed as ratios, not part of the decision;
- section 3, "Does r12 keep both?", per arm (t12 and r12): (a) whether it
  loses on any one-object row z1, zJ, vJ, lJ (a "lower" verdict or a ratio
  below 0.97); (b) its ratio and verdict on sJ, with TQL6's tpq12, TQL8's f2
  and TQL9B's h ratios on sJ (other runs) quoted beside it; (c) wiJ and every
  row with CPU-s/GiB and p99, the share of the busiest wr_iss taskq (the
  mechanism check: tasks_dispatched of each wr_iss taskq over the CPU window;
  a measurement, not a verdict), the fragmentation of one file (step 6c); and
  per row r12 against t12 (r12 / t12 of the same pass, same verdict rule);
- the lock capture (section 5, outside the measured data): the share of CPU
  time spent waiting on the z_wr_iss taskqs' tq_lock (summed over the
  taskqs) and on all taskq locks, for sJ at n32, per arm;
- the fragmentation step (outside the measured data): per arm and file kind
  (z1, zJ), over 3 rounds, the L0 blocks of one fresh 1 GiB file by file
  offset, their DVA[0] (vdev, offset, asize), the pairs of neighbours that
  are contiguous on the vdev, the contiguous fraction (pairs / (blocks - 1)),
  the runs (blocks minus pairs) and the 1 GiB-aligned DVA regions touched.
"""

import gzip
import itertools
import json
import math
import os
import re
import statistics
import sys
import time

BASE = "base"
CANDS = ("t12", "r12")
POINTS = (32, 36)
ARMS = {32: ("base", "t12", "r12"), 36: ("base", "t12", "r12")}
# by hand: wr_iss COUNTxTHREADS, from the derivation in formula() below:
# tpq 16 gives one taskq of 80 % of the CPUs (25 at 32, 28 at 36), tpq 12 two
# taskqs of 40 % (12 at 32, 14 at 36).  t12 and r12 differ only in spread.
EXPECT = {(32, "base"): "1x25", (32, "t12"): "2x12", (32, "r12"): "2x12",
          (36, "base"): "1x28", (36, "t12"): "2x14", (36, "r12"): "2x14"}
# zio_taskq_write of every arm (master's default: ISSUE sync, no ISSUE_HIGH),
# zio_taskq_write_tpq and zio_taskq_write_spread of each, written by hand
WRITE_ROW = "sync null scale null"
TPQ = {"base": 16, "t12": 12, "r12": 12}
SPREAD = {"base": 0, "t12": 0, "r12": 1}
# spl_taskq_thread_dynamic of each arm, by hand (spl loaded with no
# parameter)
DYN = {"base": 1, "t12": 1, "r12": 1}
KINDS = ("z1", "z", "v", "l", "s", "wi")
ONE_OBJECT = ("z1", "z", "v", "l")
KIND_NAME = {"z1": "z1", "z": "zJ", "v": "vJ", "l": "lJ", "s": "sJ",
             "wi": "wiJ"}
KIND_DESC = {"z1": "1 job, 1 file, zstd-9", "z": "J jobs, 1 file, zstd-9",
             "v": "J jobs, 1 zvol, zstd-9", "l": "J jobs, 1 file, lz4",
             "s": "4K random O_SYNC, 1 file per job (IOPS)",
             "wi": "128K seq buffered, 1 file per job, lz4"}
LOSS = 0.97
# Cross-run references on sJ, quoted only, never compared: TQL6's tpq12
# against tpq16 (2 x 12 taskqs at 32 CPUs, 2 x 14 at 36), TQL8's f2
# (fixed,2,25 / fixed,2,28) against base and TQL9B's h (one wr_iss_h).
TQL6_SJ = {32: 1.1478, 36: 1.1275}
TQL8_SJ = {32: 1.0638, 36: 1.0488}
TQL9B_SJ = {32: 1.0263, 36: 1.0449}
FRAG_KINDS = ("z1", "z32")
FRAG_NAME = {"z1": "z1", "z32": "zJ"}
FRAG_ARMS = ARMS[32]


def formula(n, tpq, pct=80, na=4, cpa=4):
    """(count, threads_max) of the write issue taskqs of spa_taskqs_init()
    (ZTI_MODE_SYNC) at n online CPUs, written from the code:
      threads = max(1, n * pct / 100)
      count   = max(1, threads / tpq), at least (pct + 99) / 100, at most
                spa_alloc_count = max(min(na, n / cpa), 1) (spa_misc.c, na =
                spa_num_allocators 4, cpa = spa_cpus_per_allocator 4: 4 at
                both points), then reduced while spa_alloc_count % count != 0
                and spa_alloc_count < 2 * count
      value   = min((pct + count / 2) / count, 100); each taskq has
                n * value / 100 threads (TASKQ_THREADS_CPU_PCT)
    tpq 16: n32 25 / 16 = 1, value 80, 25 threads -> 1x25; n36 28 / 16 = 1,
    value 80, 28 -> 1x28.  tpq 12: n32 25 / 12 = 2, 4 % 2 = 0, value 40,
    32 * 40 / 100 = 12 -> 2x12; n36 28 / 12 = 2, value 40, 14 -> 2x14."""
    thr = max(1, n * pct // 100)
    count = max(1, thr // max(1, tpq))
    count = max(count, (pct + 99) // 100)
    alloc = max(min(na, n // max(cpa, 1)), 1)
    count = min(count, alloc)
    while alloc % count != 0 and alloc < count * 2:
        count -= 1
    value = min((pct + count // 2) // count, 100)
    return count, max(1, n * value // 100)


def layout(n, arm):
    """COUNTxTHREADS of wr_iss for the arm's tpq (no arm has a wr_iss_h)."""
    c, t = formula(n, TPQ[arm])
    return f"{c}x{t}"


def plan(out=print):
    """Print the plan table and the proof; True if it holds."""
    out("| n | arm | zio_taskq_write | zio_taskq_write_tpq | "
        "zio_taskq_write_spread | spl_taskq_thread_dynamic | layout | "
        "expected | issue threads |")
    out("|---|---|---|---|---|---|---|---|---|")
    bad = []
    total = 0
    for n in POINTS:
        for a in ARMS[n]:
            total += 1
            lay = layout(n, a)
            exp = EXPECT.get((n, a), "none")
            m = re.fullmatch(r"(\d+)x(\d+)", lay)
            thr = int(m.group(1)) * int(m.group(2))
            out(f"| {n} | {a} | {WRITE_ROW} | {TPQ[a]} | {SPREAD[a]} | "
                f"{DYN[a]} | {lay} | {exp} | {thr} |")
            if lay != exp:
                bad.append(f"n={n}: {a} gives {lay}, expected {exp}")
    out("")
    for n in POINTS:
        for a, b in itertools.combinations(ARMS[n], 2):
            if (layout(n, a), TPQ[a], SPREAD[a]) == \
                    (layout(n, b), TPQ[b], SPREAD[b]):
                bad.append(f"n={n}: {a} and {b} share a layout, a tpq and a "
                           "spread")
        if BASE not in ARMS[n]:
            bad.append(f"n={n}: no {BASE} arm")
        for a in ARMS[n]:
            if WRITE_ROW != "sync null scale null":
                bad.append(f"n={n}: {a}'s row is not master's default row")
            if DYN[a] != 1:
                bad.append(f"n={n}: {a}'s spl_taskq_thread_dynamic is not 1")
        if (TPQ["base"], SPREAD["base"]) != (16, 0):
            bad.append(f"n={n}: base is not master's default (tpq 16, "
                       "spread 0)")
        if (TPQ["t12"], SPREAD["t12"]) != (12, 0):
            bad.append(f"n={n}: t12 is not tpq 12, spread 0")
        if (TPQ["r12"], SPREAD["r12"]) != (12, 1):
            bad.append(f"n={n}: r12 is not tpq 12, spread 1")
        if layout(n, "t12") != layout(n, "r12"):
            bad.append(f"n={n}: t12 ({layout(n, 't12')}) and r12 "
                       f"({layout(n, 'r12')}) have different layouts")
        if layout(n, BASE) == layout(n, "t12"):
            bad.append(f"n={n}: base and t12 have the same layout "
                       f"({layout(n, BASE)})")
    for b in bad:
        out("FAIL " + b)
    if bad:
        out(f"PLAN FAILS: {len(bad)} problems")
        return False
    out(f"PLAN OK: {total} arm-points over {len(POINTS)} points; every arm "
        "gives its expected layout (base 1x25, t12 and r12 2x12 at 32; 1x28, "
        "2x14 and 2x14 at 36), t12 and r12 differ only in "
        "zio_taskq_write_spread (0 and 1), base is master's default (tpq "
        "16, spread 0), no arm has a wr_iss_h")
    return True


def row_name(n, kind):
    return "z1" if kind == "z1" else f"{kind}{n}"


def unit(kind):
    return "IOPS" if kind == "s" else "MiB/s"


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


def pct(d, key):
    """Percentile KEY (a float) of a fio percentile dict, in us."""
    if not d:
        return None
    for k, v in d.items():
        try:
            if abs(float(k) - key) < 1e-6:
                return v / 1000.0
        except ValueError:
            pass
    return None


def load_fio(path):
    j = load_json(path)
    if not j or not j.get("jobs"):
        return None
    s = j["jobs"][0]["write"]
    lat = s.get("lat_ns", {}).get("percentile") or \
        s.get("clat_ns", {}).get("percentile")
    return {"iops": s["iops"], "bw": s["bw_bytes"],
            "p99": pct(lat, 99.0), "p999": pct(lat, 99.9)}


def load_cpu(path):
    """Busy CPU seconds, steal % and window from two /proc/stat lines."""
    try:
        with open(path) as f:
            lines = f.read().split("\n")
    except OSError:
        return None
    st = [list(map(int, ln.split()[1:9])) for ln in lines
          if ln.startswith("cpu ")]
    win = [int(ln.split()[1]) for ln in lines if ln.startswith("window ")]
    if len(st) != 2 or not win:
        return None
    d = [b - a for a, b in zip(st[0], st[1])]
    tot = sum(d) or 1
    busy = d[0] + d[1] + d[2] + d[5] + d[6]
    hz = os.sysconf("SC_CLK_TCK")
    return {"busy_s": busy / hz, "steal": 100.0 * d[7] / tot,
            "window": win[0]}


def load_pio(path):
    """MiB/s written to the pool over the CPU window, from the two lines
    "time nwritten ram0-write-sectors" of row.pio: the pool's io kstat when
    it counted something, else the RAM disk's sectors (512 B); None if
    neither moved."""
    try:
        with open(path) as f:
            ls = [ln.split() for ln in f if ln.strip()]
    except OSError:
        return None
    if len(ls) != 2 or any(len(x) != 3 for x in ls):
        return None
    dt = float(ls[1][0]) - float(ls[0][0])
    if dt <= 0:
        return None
    out = {}
    for name, i, mult in (("kstat", 1, 1), ("ram0", 2, 512)):
        try:
            d = (int(ls[1][i]) - int(ls[0][i])) * mult
        except ValueError:
            continue
        if d > 0:
            out[name] = d / dt / 2**20
    if not out:
        return None
    src = "kstat" if "kstat" in out else "ram0"
    return {"pool_mibs": out[src], "pool_src": src,
            "pool_kstat": out.get("kstat"), "pool_ram0": out.get("ram0")}


def load_snap(path):
    out = {"load1": None, "infl": None}
    try:
        with open(path) as f:
            for ln in f:
                w = ln.split()
                if not w:
                    continue
                if w[0] == "loadavg":
                    out["load1"] = float(w[1])
                elif w[0] == "spa_asize_inflation":
                    out["infl"] = w[1]
    except OSError:
        return None
    return out


def geo(xs):
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def perm_p(xs):
    """Exact two-sided sign-flip permutation p of the log ratios."""
    ls = [math.log(x) for x in xs]
    obs = abs(sum(ls))
    n = 0
    hit = 0
    for signs in itertools.product((1, -1), repeat=len(ls)):
        n += 1
        if abs(sum(s * v for s, v in zip(signs, ls))) >= obs - 1e-12:
            hit += 1
    return hit / n


def fmt(x, nd=1):
    return "n/a" if x is None else f"{x:.{nd}f}"


def passes_of(raw):
    try:
        ds = os.listdir(raw)
    except OSError:
        return []
    return sorted((d for d in ds if re.fullmatch(r"P\d+", d)),
                  key=lambda d: int(d[1:]))


def pass_order(raw, name):
    """{n: [arms in the order they ran]}, in the order of the visits."""
    out = {}
    try:
        with open(os.path.join(raw, name, "order.txt")) as f:
            for ln in f:
                w = ln.split()
                if w:
                    out[int(w[0])] = w[1:]
    except OSError:
        pass
    return out


def load_disp(path):
    """{kstat name: tasks_dispatched over the CPU window} from the lines
    "time name value" of row.disp (two reads of each wr_iss taskq: the delta
    between its first and last line); None if the file is missing or holds
    fewer than two reads of a taskq."""
    try:
        with open(path) as f:
            ls = [ln.split() for ln in f if ln.strip()]
    except OSError:
        return None
    by = {}
    for w in ls:
        if len(w) != 3:
            return None
        try:
            by.setdefault(w[1], []).append((float(w[0]), int(w[2])))
        except ValueError:
            return None
    out = {}
    for nm, xs in by.items():
        if len(xs) < 2:
            return None
        xs.sort()
        out[nm] = xs[-1][1] - xs[0][1]
    return out or None


def share_of(d):
    """Share of the busiest wr_iss taskq among the dispatches over the
    window: 1.0 for one taskq, 1 / count when they are even; None if nothing
    was dispatched."""
    if not d:
        return None
    tot = sum(d.values())
    return max(d.values()) / tot if tot > 0 else None


def collect(raw):
    passes = passes_of(raw)
    data = {}
    for pn in passes:
        for n in POINTS:
            for a in ARMS[n]:
                ad = os.path.join(raw, pn, f"n{n}", a)
                for kind in KINDS:
                    r = row_name(n, kind)
                    fio = load_fio(os.path.join(ad, r + ".json"))
                    if fio is None:
                        continue
                    cpu = load_cpu(os.path.join(ad, r + ".cpu"))
                    pio = load_pio(os.path.join(ad, r + ".pio"))
                    dsp = load_disp(os.path.join(ad, r + ".disp"))
                    s0 = load_snap(os.path.join(ad, r + ".snap0"))
                    s1 = load_snap(os.path.join(ad, r + ".snap1"))
                    v = dict(fio)
                    v["metric"] = fio["iops"] if kind == "s" else fio["bw"] / 2**20
                    v.update(pio or {"pool_mibs": None, "pool_src": None,
                                     "pool_kstat": None, "pool_ram0": None})
                    v["share"] = share_of(dsp)
                    v["disp_total"] = sum(dsp.values()) if dsp else None
                    v["disp_taskqs"] = len(dsp) if dsp else None
                    if cpu:
                        gib = fio["bw"] * cpu["window"] / 2**30
                        v["cpu_gib"] = cpu["busy_s"] / gib if gib > 0 \
                            else None
                        v["steal"] = cpu["steal"]
                    else:
                        v["cpu_gib"] = v["steal"] = None
                    v["load1"] = s1["load1"] if s1 else None
                    v["infl"] = s0["infl"] if s0 else None
                    data[(pn, n, a, kind)] = v
    return passes, data


def versus_t12(passes, data):
    """{(n, kind): figures} of r12 against t12 in the same pass: the ratio
    of the two arms' ratios to base is r12 / t12 of that pass.  Over the
    passes that hold all three arms; the verdict is the rule above with
    base's spread over the same passes."""
    res = {}
    for n in POINTS:
        for kind in KINDS:
            ps = [p for p in passes if all((p, n, a, kind) in data
                                           for a in ("base", "t12", "r12"))]
            if not ps:
                continue
            rs = [(data[(p, n, "r12", kind)]["metric"] /
                   data[(p, n, BASE, kind)]["metric"]) /
                  (data[(p, n, "t12", kind)]["metric"] /
                   data[(p, n, BASE, kind)]["metric"]) for p in ps]
            bv = [data[(p, n, BASE, kind)]["metric"] for p in ps]
            spread = (max(bv) - min(bv)) / (2 * statistics.median(bv))
            pp = perm_p(rs)
            res[(n, kind)] = {"n": len(rs), "geo": geo(rs), "p": pp,
                              "min": min(rs), "max": max(rs),
                              "verdict": classify(rs, pp, spread)}
    return res


def classify(rs, pp, spread):
    """The verdict rule on the ratios RS (over at least 3 passes)."""
    thr = max(0.03, spread)
    g = geo(rs)
    if len(rs) < 3:
        return "fewer than 3 passes"
    if g >= 1.03 and (pp <= 0.05 or min(rs) > 1 + thr):
        return "higher"
    if g <= 0.97 and (pp <= 0.05 or max(rs) < 1 - thr):
        return "lower"
    return "no difference shown"


def verdicts(passes, data):
    """{(n, kind, arm): figures} for every non-baseline arm."""
    res = {}
    for n in POINTS:
        for kind in KINDS:
            for x in ARMS[n]:
                if x == BASE:
                    continue
                ps = [p for p in passes if (p, n, x, kind) in data and
                      (p, n, BASE, kind) in data]
                if not ps:
                    continue
                rs = [data[(p, n, x, kind)]["metric"] /
                      data[(p, n, BASE, kind)]["metric"] for p in ps]
                bv = [data[(p, n, BASE, kind)]["metric"] for p in ps]
                spread = (max(bv) - min(bv)) / (2 * statistics.median(bv))
                g, pp = geo(rs), perm_p(rs)

                def ratio_of(key, x=x, ps=ps, n=n, kind=kind):
                    return [data[(p, n, x, kind)][key] /
                            data[(p, n, BASE, kind)][key]
                            for p in ps if data[(p, n, x, kind)].get(key) and
                            data[(p, n, BASE, kind)].get(key)]
                cr, p99 = ratio_of("cpu_gib"), ratio_of("p99")
                pool = ratio_of("pool_mibs")
                verdict = classify(rs, pp, spread)
                res[(n, kind, x)] = {
                    "n": len(rs), "geo": g, "p": pp, "min": min(rs),
                    "max": max(rs), "spread": spread, "verdict": verdict,
                    "cpu_geo": geo(cr) if cr else None,
                    "p99_geo": geo(p99) if p99 else None,
                    "pool_geo": geo(pool) if pool else None,
                    "ratios": rs, "passes": ps}
    return res


def table_verdicts(res):
    print("## 1. Verdicts per point, row and arm (arm / base, same pass)\n")
    print("| n | row | arm | layout | passes | geo ratio | min | max | "
          "p perm | spread | verdict | pool MiB/s ratio | "
          "CPU-s/GiB ratio | p99 ratio |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for x in ARMS[n]:
                v = res.get((n, kind, x))
                if not v:
                    continue
                print(f"| {n} | {row_name(n, kind)} | {x} | "
                      f"{layout(n, x)} | {v['n']} | "
                      f"{v['geo']:.4f} | {v['min']:.4f} | {v['max']:.4f} | "
                      f"{v['p']:.3f} | {100 * v['spread']:.2f} % | "
                      f"{v['verdict']} | {fmt(v['pool_geo'], 4)} | "
                      f"{fmt(v['cpu_geo'], 4)} | {fmt(v['p99_geo'], 4)} |")
    print()
    short = sorted({v["n"] for v in res.values() if v["n"] < 6})
    if short:
        print(f"(Comparisons over {', '.join(map(str, short))} passes: "
              "below 6 the sign-flip p cannot reach 0.05, so only the "
              "every-pass condition can give a verdict there.)\n")


def table_best(res):
    print("## 2. Best layout per point and row\n")
    print("Highest geometric mean against base (base itself is 1.0); "
          "the verdict is the best arm's.\n")
    print("| n | row | best arm | layout | geo ratio | verdict | "
          "all arms (geo) |")
    print("|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            gs = {BASE: 1.0}
            for x in ARMS[n]:
                if (n, kind, x) in res:
                    gs[x] = res[(n, kind, x)]["geo"]
            if len(gs) < 2:
                continue
            best = max(gs, key=lambda a: gs[a])
            ver = "baseline" if best == BASE else \
                res[(n, kind, best)]["verdict"]
            allg = ", ".join(f"{a} {gs[a]:.4f}" for a in ARMS[n] if a in gs)
            print(f"| {n} | {row_name(n, kind)} | {best} | "
                  f"{layout(n, best)} | {gs[best]:.4f} | {ver} | "
                  f"{allg} |")
    print()


def cellfmt(v):
    tag = {"higher": " H", "lower": " L"}.get(v["verdict"], "")
    if v["geo"] < LOSS:
        tag += " !"
    return f"{v['geo']:.4f}{tag}"


L0_RE = re.compile(r"^\s*([0-9a-f]+)\s+L0\s+(.*)$")
DVA_COMPACT = re.compile(r"^(\d+):([0-9a-f]+):([0-9a-f]+)(G?)(?:\s|$)")
DVA_LONG = re.compile(r"DVA\[0\]=<(\d+):([0-9a-f]+):([0-9a-f]+)>")


def parse_zdb(lines):
    """The L0 blocks of one `zdb -ddddd POOL/DATASET OBJECT` dump.

    A block line is "<file offset, hex> <indent>L0 <DVA[0]> <lsize>L/<psize>P
    F=.. B=../.. cksum=.." (the compact form of snprintf_blkptr_compact();
    DVA[0] is vdev:offset:asize in hex, with a G after the asize for a gang
    block header), or, in the long form (zdb -bbbbbb), the same with
    "DVA[0]=<vdev:offset:asize>" and the word "gang" for a gang block.  A
    line of level 0 with no DVA (an embedded block, a hole) or with a gang
    DVA is skipped (counted in `skipped` and `gang`): the offset of a gang
    header is not where the data is.

    Sorted by file offset, a pair of neighbours is contiguous when the vdev is
    the same and the next block's DVA offset is the previous one's plus its
    asize.  Returns a dict: blocks (L0 blocks with a data DVA), pairs
    (contiguous), fraction (pairs / (blocks - 1), None below 2 blocks), runs
    (blocks - pairs), regions (distinct (vdev, DVA offset >> 30)), skipped,
    gang."""
    blocks = []
    skipped = gang = 0
    for ln in lines:
        m = L0_RE.match(ln)
        if not m:
            continue
        foff = int(m.group(1), 16)
        rest = m.group(2)
        m = DVA_LONG.search(rest)
        if m:
            vd, off, asz = int(m.group(1)), int(m.group(2), 16), \
                int(m.group(3), 16)
            g = bool(re.search(r"\bgang\b", rest))
        else:
            m = DVA_COMPACT.match(rest)
            if not m:
                skipped += 1
                continue
            vd, off, asz = int(m.group(1)), int(m.group(2), 16), \
                int(m.group(3), 16)
            g = m.group(4) == "G"
        if g:
            gang += 1
            skipped += 1
            continue
        blocks.append((foff, vd, off, asz))
    blocks.sort()
    pairs = sum(1 for a, b in zip(blocks, blocks[1:])
                if a[1] == b[1] and b[2] == a[2] + a[3])
    n = len(blocks)
    return {"blocks": n, "pairs": pairs,
            "fraction": pairs / (n - 1) if n > 1 else None,
            "runs": n - pairs,
            "regions": len({(b[1], b[2] >> 30) for b in blocks}),
            "skipped": skipped, "gang": gang}


def parse_zdb_file(path):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt", errors="replace") as f:
        return parse_zdb(f)


def frag_print(r):
    print(f"blocks {r['blocks']}")
    print(f"pairs {r['pairs']}")
    print("fraction " + ("n/a" if r["fraction"] is None
                         else f"{r['fraction']:.6f}"))
    print(f"runs {r['runs']}")
    print(f"regions {r['regions']}")
    print(f"skipped {r['skipped']}")
    print(f"gang {r['gang']}")


def frag_collect(logdir):
    """{(round, arm, kind): figures} of frag/R<r>/<arm>/<kind>.zdb.gz, and
    {round: arm order}."""
    root = os.path.join(logdir, "frag")
    res = {}
    order = {}
    try:
        rounds = sorted((d for d in os.listdir(root)
                         if re.fullmatch(r"R\d+", d)),
                        key=lambda d: int(d[1:]))
    except OSError:
        return res, order
    for rd in rounds:
        r = int(rd[1:])
        try:
            with open(os.path.join(root, rd, "order.txt")) as f:
                order[r] = f.read().split()[1:]
        except OSError:
            pass
        for a in FRAG_ARMS:
            for k in FRAG_KINDS:
                p = os.path.join(root, rd, a, k + ".zdb.gz")
                if os.path.exists(p):
                    try:
                        res[(r, a, k)] = parse_zdb_file(p)
                    except (OSError, EOFError):
                        pass
    return res, order


def frag_means(fr):
    """{(arm, kind): {round list, mean fraction, ...}} over the rounds."""
    out = {}
    for a in FRAG_ARMS:
        for k in FRAG_KINDS:
            rs = sorted((r, v) for (r, aa, kk), v in fr.items()
                        if aa == a and kk == k)
            if not rs:
                continue

            def mean(key, rs=rs):
                xs = [v[key] for _, v in rs if v[key] is not None]
                return statistics.mean(xs) if xs else None
            out[(a, k)] = {"rounds": rs, "frac": mean("fraction"),
                           "runs": mean("runs"), "blocks": mean("blocks"),
                           "pairs": mean("pairs"), "regions": mean("regions")}
    return out


def frag_tables(fr, order):
    """Print the fragmentation tables; returns the closing sentence."""
    print("### Fragmentation of one fresh file (step 6c, n32, outside the "
          "measured data)\n")
    if not fr:
        print("Not run, or no dump could be read.\n")
        return "fragmentation: not run (n/a)."
    fm = frag_means(fr)
    rounds = sorted({r for r, _, _ in fr})
    print("Per arm, one fresh 1 GiB file written as z1 writes it (one job) "
          "and one as zJ writes it (32 jobs on regions of one file), in a "
          "fresh dataset (128K, zstd-9), `zpool sync`, then `zdb -ddddd`: "
          "the L0 blocks by file offset with their DVA[0].  A pair of "
          "neighbours is contiguous when the vdev is the same and the next "
          "DVA offset is the previous offset plus its asize.  Contiguous "
          "fraction = pairs / (blocks - 1); runs = blocks - pairs; regions = "
          "distinct 1 GiB-aligned DVA offset regions touched.  Arm order of "
          "each round: " + "; ".join(
              f"R{r} {' '.join(order.get(r, ['?']))}" for r in rounds) +
          ".\n")
    print("| file | arm | " + " | ".join(f"R{r} fraction" for r in rounds) +
          " | mean fraction | ratio to base | mean runs | runs ratio to base "
          "| mean blocks | mean regions |")
    print("|---|---|" + "---|" * len(rounds) + "---|---|---|---|---|---|")
    for k in FRAG_KINDS:
        b = fm.get((BASE, k))
        for a in FRAG_ARMS:
            m = fm.get((a, k))
            if not m:
                continue
            byr = {r: v for r, v in m["rounds"]}
            cells = [fmt(byr[r]["fraction"], 4) if r in byr else "n/a"
                     for r in rounds]
            fr_ratio = ru_ratio = None
            if a != BASE and b:
                if b["frac"] and m["frac"] is not None:
                    fr_ratio = m["frac"] / b["frac"]
                if b["runs"] and m["runs"] is not None:
                    ru_ratio = m["runs"] / b["runs"]
            print(f"| {FRAG_NAME[k]} | {a} | " + " | ".join(cells) +
                  f" | {fmt(m['frac'], 4)} | "
                  f"{'-' if a == BASE else fmt(fr_ratio, 4)} | "
                  f"{fmt(m['runs'], 1)} | "
                  f"{'-' if a == BASE else fmt(ru_ratio, 4)} | "
                  f"{fmt(m['blocks'], 1)} | {fmt(m['regions'], 1)} |")
    print()
    print("Every dump, per round:\n")
    print("| round | file | arm | L0 blocks | contiguous pairs | fraction "
          "| runs | regions | skipped (no DVA or gang) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rounds:
        for k in FRAG_KINDS:
            for a in order.get(r, FRAG_ARMS):
                v = fr.get((r, a, k))
                if v:
                    print(f"| R{r} | {FRAG_NAME[k]} | {a} | {v['blocks']} | "
                          f"{v['pairs']} | {fmt(v['fraction'], 4)} | "
                          f"{v['runs']} | {v['regions']} | "
                          f"{v['skipped']} ({v['gang']} gang) |")
    print()
    parts = []
    for k in FRAG_KINDS:
        cs = []
        for a in FRAG_ARMS:
            m = fm.get((a, k))
            cs.append(f"{a} {fmt(m['frac'], 4)} (runs {fmt(m['runs'], 0)})"
                      if m else f"{a} n/a")
        parts.append(f"{FRAG_NAME[k]} " + ", ".join(cs))
    return ("fragmentation of one fresh 1 GiB file at n32, mean over "
            f"{len(rounds)} rounds, contiguous fraction of the L0 blocks "
            "(runs): " + "; ".join(parts) + ".")


def share_table(passes, data):
    """The dispatch share per row and arm: tasks_dispatched of each wr_iss
    taskq over the CPU window, the share of the busiest one."""
    print("Dispatch share (the mechanism check): `tasks_dispatched` of each "
          "wr_iss taskq kstat read at the two ends of the CPU window of every "
          "row; share = the busiest taskq's dispatches over all wr_iss "
          "dispatches (1.000 for a single taskq; 0.5 when two taskqs get the "
          "same number).  Mean and range (min - max) over the passes, and the "
          "mean number of dispatches over the window.  Expected: t12 near 1.0 "
          "on the one-object rows z1, zJ, vJ, lJ (one object, one allocator, "
          "one taskq), r12 near 0.5 everywhere.  A measurement, not a "
          "verdict.\n")
    print("| n | row | arm | wr_iss taskqs | passes | share mean | min | max "
          "| dispatches (mean) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for a in ARMS[n]:
                vs = [data[(p, n, a, kind)] for p in passes
                      if (p, n, a, kind) in data and
                      data[(p, n, a, kind)].get("share") is not None]
                if not vs:
                    continue
                sh = [v["share"] for v in vs]
                tq = sorted({v["disp_taskqs"] for v in vs})
                print(f"| {n} | {row_name(n, kind)} | {a} | "
                      f"{'/'.join(map(str, tq))} | {len(vs)} | "
                      f"{statistics.mean(sh):.3f} | {min(sh):.3f} | "
                      f"{max(sh):.3f} | "
                      f"{statistics.mean(v['disp_total'] for v in vs):.0f} |")
    print()


def decision(res, vt, passes, data, fr, order):
    """Section 3: each of t12 and r12 against base at every (n, row), the
    dispatch shares, the fragmentation and r12 against t12; returns the
    closing lines: one sentence per arm and question (a), (b), (c), the
    r12 against t12 line and the fragmentation sentence."""
    print("## 3. Does r12 keep both? (arm / base, same pass)\n")
    print("Layouts (COUNTxTHREADS of wr_iss; no arm has a wr_iss_h), "
          "zio_taskq_write, zio_taskq_write_tpq, zio_taskq_write_spread and "
          "spl_taskq_thread_dynamic of each arm:\n")
    print("| arm | zio_taskq_write | tpq | spread | "
          "spl_taskq_thread_dynamic | " +
          " | ".join(f"layout n{n}" for n in POINTS) + " |")
    print("|---|---|---|---|---|" + "---|" * len(POINTS))
    for a in ARMS[POINTS[0]]:
        print(f"| {a} | {WRITE_ROW} | {TPQ[a]} | {SPREAD[a]} | {DYN[a]} | " +
              " | ".join(layout(n, a) for n in POINTS) + " |")
    print()
    print("Arm t12 is TQL6's tpq12: two wr_iss taskqs (z_wr_iss_0, "
          "z_wr_iss_1), a write zio with an allocator goes to the taskq "
          "`io_allocator % count`, so the zios of one object, which one sync "
          "thread allocates through one allocator, all go to one taskq, "
          "which has half the threads.  Arm r12 has the same two taskqs but "
          "`zio_taskq_write_spread=1`: the write zio goes to `gethrtime() % "
          "count` like every other taskq's zio; the allocator, and so the "
          "allocation order, is unchanged.  Issue threads in all: base 25 and "
          "28, t12 and r12 24 and 28 (n32 and n36).\n")
    print("Ratio of the arm to base of the row's metric (fio MiB/s, IOPS "
          "for sJ), geometric mean over the passes; H = higher, L = lower "
          f"verdict, ! = ratio below {LOSS}:\n")
    print("| row | workload | " + " | ".join(
        f"{x} n{n}" for x in CANDS for n in POINTS) + " |")
    print("|---|---|" + "---|" * (len(CANDS) * len(POINTS)))
    miss = 0
    for kind in KINDS:
        cs = []
        for x in CANDS:
            for n in POINTS:
                v = res.get((n, kind, x))
                if not v:
                    cs.append("n/a")
                    miss += 1
                else:
                    cs.append(cellfmt(v))
        print(f"| {KIND_NAME[kind]} | {KIND_DESC[kind]} | " +
              " | ".join(cs) + " |")
    print()
    print("(a) The one-object rows (an arm loses = a \"lower\" verdict or "
          f"a ratio below {LOSS}):\n")
    print("| arm | n | row | geo ratio | min | max | verdict | "
          "pool MiB/s ratio | loses |")
    print("|---|---|---|---|---|---|---|---|---|")
    losses = {x: [] for x in CANDS}
    cells = {x: [] for x in CANDS}
    for x in CANDS:
        for kind in ONE_OBJECT:
            for n in POINTS:
                v = res.get((n, kind, x))
                if not v:
                    continue
                cells[x].append((n, kind, v))
                loses = v["verdict"] == "lower" or v["geo"] < LOSS
                if loses:
                    losses[x].append((n, kind, v))
                print(f"| {x} | {n} | {row_name(n, kind)} | "
                      f"{v['geo']:.4f} | {v['min']:.4f} | {v['max']:.4f} | "
                      f"{v['verdict']} | {fmt(v['pool_geo'], 4)} | "
                      f"{'YES' if loses else 'no'} |")
    print()
    print("(b) sJ, 4K random O_SYNC writes, one file per job.  The last "
          "three columns are the ratios of **other runs**, quoted as "
          "cross-run references and not part of this run's comparison: "
          "TQL6's tpq12 (2 x 12 at n32, 2 x 14 at n36) to tpq16, TQL8's f2 "
          "(2 x 25, 2 x 28) to base and TQL9B's h (one wr_iss_h) to "
          "base.\n")
    print("| arm | n | geo ratio | min | max | p perm | spread | verdict | "
          "TQL6 tpq12 (another run) | TQL8 f2 (another run) | "
          "TQL9B h (another run) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for x in CANDS:
        for n in POINTS:
            v = res.get((n, "s", x))
            ref = (f"x{TQL6_SJ[n]:.4f} | x{TQL8_SJ[n]:.4f} | "
                   f"x{TQL9B_SJ[n]:.4f}")
            if v:
                print(f"| {x} | {n} | {v['geo']:.4f} | {v['min']:.4f} | "
                      f"{v['max']:.4f} | {v['p']:.3f} | "
                      f"{100 * v['spread']:.2f} % | {v['verdict']} | "
                      f"{ref} |")
            else:
                print(f"| {x} | {n} | n/a | | | | | | {ref} |")
    print()
    print("(c) wiJ, with the CPU-seconds per GiB and p99 ratios of the arm "
          "to base (above 1 = the arm costs more CPU per byte, its latency "
          "is higher), every row:\n")
    print("| arm | n | row | geo ratio | verdict | CPU-s/GiB ratio | "
          "p99 ratio |")
    print("|---|---|---|---|---|---|---|")
    for x in CANDS:
        for kind in ("wi",) + tuple(k for k in KINDS if k != "wi"):
            for n in POINTS:
                v = res.get((n, kind, x))
                if v:
                    print(f"| {x} | {n} | {row_name(n, kind)} | "
                          f"{v['geo']:.4f} | {v['verdict']} | "
                          f"{fmt(v['cpu_geo'], 4)} | "
                          f"{fmt(v['p99_geo'], 4)} |")
    print()
    share_table(passes, data)
    fsent = frag_tables(fr, order)
    print("r12 against t12, row by row (the ratio of r12's ratio to base "
          "over t12's ratio to base, passes that hold the three arms, so "
          "r12 / t12 of the same pass; the verdict is the rule above with "
          "base's spread over the same passes):\n")
    print("| n | row | passes | r12 / t12 geo ratio | min | max | p perm | "
          "verdict |")
    print("|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            v = vt.get((n, kind))
            if v:
                print(f"| {n} | {row_name(n, kind)} | {v['n']} | "
                      f"{v['geo']:.4f} | {v['min']:.4f} | {v['max']:.4f} | "
                      f"{v['p']:.3f} | {v['verdict']} |")
    print()
    note = f" ({miss} cells not measured)" if miss else ""
    closing = []

    def one(x, kind, n, with_cost=False):
        v = res.get((n, kind, x))
        if not v:
            return f"n{n} n/a"
        t = f"n{n} x{v['geo']:.4f} ({v['verdict']}, p {v['p']:.3f})"
        if with_cost:
            t += (f", CPU-s/GiB x{fmt(v['cpu_geo'], 4)}, "
                  f"p99 x{fmt(v['p99_geo'], 4)}")
        return t
    for x in CANDS:
        sent = []
        ls, cs = losses[x], cells[x]
        if ls:
            parts = [f"{row_name(n, k)} x{v['geo']:.4f} "
                     f"({(1 - v['geo']) * 100:.1f} % lower, verdict "
                     f"{v['verdict']}, p {v['p']:.3f})"
                     for (n, k, v) in sorted(ls, key=lambda t: t[2]["geo"])]
            a = (f"{x}: (a) it loses on {len(ls)} of {len(cs)} one-object "
                 "rows measured: " + "; ".join(parts))
        else:
            w = min(cs, key=lambda t: t[2]["geo"]) if cs else None
            a = (f"{x}: (a) it loses on no one-object row (z1, zJ, vJ, lJ: "
                 f"no 'lower' verdict, every ratio >= {LOSS}), the lowest "
                 "ratio " + (f"being {row_name(w[0], w[1])} "
                             f"x{w[2]['geo']:.4f}" if w else "n/a"))
        sent.append(a)
        sent.append("(b) on sJ it is " + "; ".join(
            one(x, "s", n) for n in POINTS) + " (other runs: TQL6's tpq12 " +
            ", ".join(f"n{n} x{TQL6_SJ[n]:.4f}" for n in POINTS) +
            "; TQL8's f2 " +
            ", ".join(f"n{n} x{TQL8_SJ[n]:.4f}" for n in POINTS) +
            "; TQL9B's h " +
            ", ".join(f"n{n} x{TQL9B_SJ[n]:.4f}" for n in POINTS) + ")")
        sent.append("(c) on wiJ it is " + "; ".join(
            one(x, "wi", n, True) for n in POINTS) + (
                note if x == CANDS[-1] else ""))
        closing.append("; ".join(sent) + ".")
    parts = []
    for kind in KINDS:
        cs = [f"n{n} x{vt[(n, kind)]['geo']:.4f}"
              f" ({vt[(n, kind)]['verdict']})" if (n, kind) in vt
              else f"n{n} n/a" for n in POINTS]
        parts.append(f"{KIND_NAME[kind]} " + ", ".join(cs))
    closing.append("r12 against t12, per row (the ratio of the two arms' "
                   "ratios to base, same pass pairing): " +
                   "; ".join(parts) + ".")
    return closing, fsent


def layouts_table(raw, passes):
    print("## Taskq layout per point and arm (layout.txt)\n")
    print("The write issue taskqs the imported pool had, against the arm's "
          "expected layout (spa_taskqs_init()'s formula for 'sync' at the "
          "arm's zio_taskq_write_tpq), the parameters read back from "
          "/sys/module/zfs/parameters after the import, the spl parameter "
          "and the number of wr_iss_h taskqs (none in any arm); the driver "
          "stops on a mismatch, so a mismatch here is a bug.  A count above "
          "one is several taskqs (z_wr_iss_0, z_wr_iss_1 in t12 and r12): "
          "the observed layout is their count and threads_max.\n")
    print("| n | arm | expected | observed (every pass) | tpq | spread | "
          "spl dynamic | wr_iss_h taskqs | CPU set | ok |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for a in ARMS[n]:
            obs = set()
            cpus = set()
            dyn = set()
            tpq = set()
            spr = set()
            hq = set()
            for p in passes:
                try:
                    with open(os.path.join(raw, p, f"n{n}", a,
                                           "layout.txt")) as fh:
                        for ln in fh:
                            m = re.match(
                                r"wr_iss taskqs (\d+) \(expected \d+\) "
                                r"threads_max ([\d ]+)\(expected", ln)
                            if m:
                                th = sorted(set(m.group(2).split()))
                                obs.add(f"{m.group(1)}x{'/'.join(th)}")
                            m = re.match(r"wr_iss_h taskqs (\d+)", ln)
                            if m:
                                hq.add(m.group(1))
                            if ln.startswith("cpus online"):
                                cpus.add(ln.split(None, 2)[2].strip())
                            if ln.startswith("spl_taskq_thread_dynamic "):
                                dyn.add(ln.split()[1])
                            if ln.startswith("zio_taskq_write_tpq "):
                                tpq.add(ln.split()[1])
                            if ln.startswith("zio_taskq_write_spread "):
                                spr.add(ln.split()[1])
                except OSError:
                    pass
            if not obs:
                continue
            ok = (obs == {layout(n, a)} and dyn == {str(DYN[a])} and
                  tpq == {str(TPQ[a])} and spr == {str(SPREAD[a])} and
                  hq == {"0"})
            print(f"| {n} | {a} | {layout(n, a)} | "
                  f"{', '.join(sorted(obs))} | {', '.join(sorted(tpq))} | "
                  f"{', '.join(sorted(spr))} | {', '.join(sorted(dyn))} | "
                  f"{', '.join(sorted(hq))} | "
                  f"{'; '.join(sorted(cpus))} | {'yes' if ok else 'NO'} |")
    print()


def pool_table(passes, data):
    print("## Bytes written to the pool\n")
    print("Throughput at the pool over the CPU window (the pool's io "
          "kstat, else the RAM disk's write sectors), against fio's MiB/s "
          "over the same row; the ratio is the pool's bytes per fio byte "
          "(compression, metadata, ramp excluded).  Means over the "
          "passes; `src` is the counter used.\n")
    print("| n | row | arm | passes | fio MiB/s | pool MiB/s | pool/fio "
          "| kstat MiB/s | ram0 MiB/s | src |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for a in ARMS[n]:
                vs = [data[(p, n, a, kind)] for p in passes
                      if (p, n, a, kind) in data]
                if not vs:
                    continue

                def mean(key, vs=vs):
                    xs = [v[key] for v in vs if v.get(key) is not None]
                    return statistics.mean(xs) if xs else None
                fm, pm = mean("metric"), mean("pool_mibs")
                src = sorted({v["pool_src"] for v in vs if v["pool_src"]})
                print(f"| {n} | {row_name(n, kind)} | {a} | {len(vs)} | "
                      f"{fmt(fm)} | {fmt(pm)} | "
                      f"{fmt(pm / fm if pm and fm else None, 3)} | "
                      f"{fmt(mean('pool_kstat'))} | "
                      f"{fmt(mean('pool_ram0'))} | "
                      f"{','.join(src) or 'n/a'} |")
    print()


def means_table(passes, data):
    print("## Per point, row and arm: means over the passes\n")
    print("| n | row | arm | passes | metric | CPU-s/GiB | p99 us | "
          "p99.9 us | infl |")
    print("|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for a in ARMS[n]:
                vs = [data[(p, n, a, kind)] for p in passes
                      if (p, n, a, kind) in data]
                if not vs:
                    continue

                def mean(key, vs=vs):
                    xs = [v[key] for v in vs if v.get(key) is not None]
                    return statistics.mean(xs) if xs else None
                infl = sorted({v["infl"] for v in vs if v.get("infl")})
                print(f"| {n} | {row_name(n, kind)} | {a} | {len(vs)} | "
                      f"{fmt(mean('metric'))} {unit(kind)} | "
                      f"{fmt(mean('cpu_gib'), 3)} | {fmt(mean('p99'))} | "
                      f"{fmt(mean('p999'))} | "
                      f"{','.join(infl) or 'n/a'} |")
    print()


def per_pass(raw, passes, data):
    print("## Appendix: the metric per pass and the ratios against "
          "base\n")
    for n in POINTS:
        for kind in KINDS:
            ps = [p for p in passes if (p, n, BASE, kind) in data]
            if not ps:
                continue
            arms = [a for a in ARMS[n]
                    if any((p, n, a, kind) in data for p in ps)]
            print(f"### {row_name(n, kind)} ({unit(kind)})\n")
            print("| pass | order | " + " | ".join(arms) + " | " +
                  " | ".join(f"{a}/{BASE}" for a in arms[1:]) + " |")
            print("|---|---|" + "---|" * (2 * len(arms) - 1))
            for p in ps:
                b = data[(p, n, BASE, kind)]["metric"]
                ms = [data[(p, n, a, kind)]["metric"]
                      if (p, n, a, kind) in data else None for a in arms]
                print(f"| {p} | {' '.join(pass_order(raw, p).get(n, []))} "
                      "| " + " | ".join(fmt(m) for m in ms) + " | " +
                      " | ".join(fmt(m / b if m else None, 4)
                                 for m in ms[1:]) + " |")
            print()


def noise(raw, passes, data):
    print("## 4. Noise\n")
    print("| pass | start-end (UTC) | s | highest steal % | load1 range "
          "| rows with steal > 1 % |")
    print("|---|---|---|---|---|---|")
    for p in passes:
        vs = [(n, a, k, data[(p, n, a, k)]) for n in POINTS
              for a in ARMS[n] for k in KINDS if (p, n, a, k) in data]
        st = [v["steal"] for *_, v in vs if v["steal"] is not None]
        ld = [v["load1"] for *_, v in vs if v["load1"] is not None]
        hi = [f"n{n}/{a}/{row_name(n, k)} {v['steal']:.2f}"
              for n, a, k, v in vs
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
        print(f"| {p} | {tm} | {dur} | {fmt(max(st) if st else None, 2)} "
              f"| {fmt(min(ld) if ld else None, 2)}-"
              f"{fmt(max(ld) if ld else None, 2)} | "
              f"{', '.join(hi) or 'none'} |")
    print()
    print("Arm position: geometric mean of an arm's metric over base's in "
          "the same pass, by the position the arm ran in at its point "
          "(1 = first); in brackets the number of passes.\n")
    npos = max(len(ARMS[n]) for n in POINTS)
    print("| n | row | arm | " +
          " | ".join(f"position {i + 1}" for i in range(npos)) + " |")
    print("|---|---|---|" + "---|" * npos)
    for n in POINTS:
        for kind in KINDS:
            for x in ARMS[n]:
                if x == BASE:
                    continue
                cols = []
                for pos in range(npos):
                    xs = [data[(p, n, x, kind)]["metric"] /
                          data[(p, n, BASE, kind)]["metric"]
                          for p in passes
                          if len(pass_order(raw, p).get(n, [])) > pos and
                          pass_order(raw, p)[n][pos] == x and
                          (p, n, x, kind) in data and
                          (p, n, BASE, kind) in data]
                    cols.append(f"{geo(xs):.4f} ({len(xs)})" if xs else "")
                if any(cols):
                    print(f"| {n} | {row_name(n, kind)} | {x} | " +
                          " | ".join(cols) + " |")
    print()
    print("Baseline position: base's metric (geometric mean over the "
          "passes, as a share of its mean over all positions), by the "
          "position it ran in.\n")
    print("| n | row | " + " | ".join(f"position {i + 1}"
                                      for i in range(npos)) + " |")
    print("|---|---|" + "---|" * npos)
    for n in POINTS:
        for kind in KINDS:
            allv = [data[(p, n, BASE, kind)]["metric"] for p in passes
                    if (p, n, BASE, kind) in data]
            if not allv:
                continue
            gm = geo(allv)
            cols = []
            for pos in range(len(ARMS[n])):
                xs = [data[(p, n, BASE, kind)]["metric"] / gm
                      for p in passes
                      if (p, n, BASE, kind) in data and
                      len(pass_order(raw, p).get(n, [])) > pos and
                      pass_order(raw, p)[n][pos] == BASE]
                cols.append(f"{geo(xs):.4f} ({len(xs)})" if xs else "")
            print(f"| {n} | {row_name(n, kind)} | " + " | ".join(cols) +
                  " |")
    print()


def read_lock_tsv(path):
    """(span s, CPUs, [(taskq, class, wait s)]) of one tql4-lock.py
    .agg.tsv, or None."""
    try:
        with open(path) as f:
            ls = [ln.rstrip("\n").split("\t") for ln in f]
    except OSError:
        return None
    span = ncpu = None
    tq = []
    for w in ls:
        if w[0] == "#span" and len(w) >= 3:
            span, ncpu = float(w[1]), int(w[2])
        elif w[0] == "tq" and len(w) >= 7:
            tq.append((w[1], w[2], float(w[5])))
    if not span or not ncpu:
        return None
    return span, ncpu, tq


TQ_CLS = ("tq_lock: worker (taskq_thread)",
          "tq_lock: dispatch (taskq_dispatch*)",
          "tq_lock: other taskq_*/task_*")


def lock_figures(logdir):
    """{arm: figures} of the lock captures of sJ at n32 (None for an arm
    with no readable capture).  The wait of a taskq family is charged to
    z_wr_iss (wr_iss, one or several taskqs: z_wr_iss_0, z_wr_iss_1 are
    summed into it)."""
    out = {}
    for a in ARMS[32]:
        g = read_lock_tsv(os.path.join(
            logdir, "lock", "n32", a, "sJ.agg.tsv"))
        if not g:
            out[a] = None
            continue
        span, ncpu, tq = g
        f = {"span": span, "cs": span * ncpu, "fam": {}, "wr": 0.0,
             "all": 0.0, "wq_wr": 0.0, "wq_all": 0.0, "un": 0.0}
        for nm, cl, tot in tq:
            fam = re.sub(r"_\d+$", "", nm)
            if cl in TQ_CLS:
                f["all"] += tot
                f["fam"][fam] = f["fam"].get(fam, 0.0) + tot
                if fam == "z_wr_iss":
                    f["wr"] += tot
                if nm == "unmapped":
                    f["un"] += tot
            else:
                f["wq_all"] += tot
                if fam == "z_wr_iss":
                    f["wq_wr"] += tot
        out[a] = f
    return out


def lock_sentence(figs):
    """The closing line's lock sentence: the z_wr_iss tq_lock % of CPU time
    per arm, summed over the arm's taskqs."""
    parts = []
    for a in ARMS[32]:
        f = figs.get(a)
        if not f:
            parts.append(f"{a} n/a")
            continue
        parts.append(f"{a} z_wr_iss {100 * f['wr'] / f['cs']:.2f} % (all "
                     f"taskq locks {100 * f['all'] / f['cs']:.2f} %)")
    return ("tq_lock wait, % of CPU time, z_wr_iss summed over its taskqs, "
            "sJ at n32, one capture per arm (a figure, not a verdict): " +
            "; ".join(parts) + ".")


def lock_section(figs):
    """Section 5: the lock captures of sJ at n32 (outside the measured
    data): CPU time spent waiting on tq_lock, per arm."""
    print("## 5. Lock capture: sJ at n32, one capture per arm "
          "(outside the measured data)\n")
    if not any(figs.values()):
        print("Not run, or no capture could be read (see driver.log and "
              "the report's setup notes for the reason).\n")
        return
    print("`perf` lock:contention events with call chains over about 10 s "
          "of sJ, charged by tql4-lock.py to the taskq whose lock was "
          "waited for (the three tq_lock classes: workers, dispatchers, "
          "other; the wait-queue lock is listed apart).  % of CPU time = "
          "wait / (capture span x CPUs); a spinlock's wait bounds the CPU "
          "burnt from above.  z_wr_iss is the wr_iss taskqs of the arm "
          "(one in base, z_wr_iss_0 and z_wr_iss_1, summed, in t12 and "
          "r12).  One capture per arm: a figure, not a verdict.\n")
    print("| arm | layout | span s | z_wr_iss tq_lock % | all taskq tq_lock "
          "% | z_wr_iss share of all | wait-queue lock % (z_wr_iss / all) | "
          "unmapped tq_lock % |")
    print("|---|---|---|---|---|---|---|---|")
    for a in ARMS[32]:
        f = figs[a]
        if not f:
            print(f"| {a} | {layout(32, a)} | n/a | n/a | n/a | n/a | n/a "
                  "| n/a |")
            continue
        cs = f["cs"]
        print(f"| {a} | {layout(32, a)} | {f['span']:.1f} | "
              f"{100 * f['wr'] / cs:.2f} | {100 * f['all'] / cs:.2f} | "
              f"{fmt(100 * f['wr'] / f['all'] if f['all'] else None, 1)} % "
              f"| {100 * f['wq_wr'] / cs:.2f} / "
              f"{100 * f['wq_all'] / cs:.2f} | {100 * f['un'] / cs:.2f} |")
    print()
    print("tq_lock wait by taskq family, % of CPU time:\n")
    detail = {a: f for a, f in figs.items() if f}
    fams = sorted({fam for f in detail.values() for fam in f["fam"]})
    print("| family | " + " | ".join(ARMS[32]) + " |")
    print("|---|" + "---|" * len(ARMS[32]))
    for fam in sorted(fams, key=lambda x: -max(
            f["fam"].get(x, 0.0) / f["cs"] for f in detail.values())):
        print(f"| {fam} | " + " | ".join(
            f"{100 * detail[a]['fam'].get(fam, 0.0) / detail[a]['cs']:.2f}"
            if a in detail else "n/a" for a in ARMS[32]) + " |")
    print()


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--plan":
        sys.exit(0 if plan() else 1)
    if len(sys.argv) == 3 and sys.argv[1] == "--frag-parse":
        frag_print(parse_zdb_file(sys.argv[2]))
        return
    if len(sys.argv) != 2:
        sys.exit("usage: tql11-report.py LOGDIR | --plan | --frag-parse FILE")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1207-TQL11 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}.\n")
    for p in passes:
        print(f"- {p}: " + "; ".join(
            f"n{n} {' '.join(a)}" for n, a in
            pass_order(raw, p).items()))
    print()
    res = verdicts(passes, data)
    table_verdicts(res)
    table_best(res)
    fr, order = frag_collect(logdir)
    closing, fsent = decision(res, versus_t12(passes, data), passes, data,
                              fr, order)
    noise(raw, passes, data)
    layouts_table(raw, passes)
    means_table(passes, data)
    pool_table(passes, data)
    figs = lock_figures(logdir)
    lock_section(figs)
    per_pass(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(closing + [lock_sentence(figs), fsent]) + "\n")


if __name__ == "__main__":
    main()
