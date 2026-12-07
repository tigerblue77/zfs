#!/usr/bin/env python3
"""TASK-1207-TQL12 report: can the single write issue taskq's tq_lock be
made cheaper without splitting the taskq, by skipping the wake-ups nobody
needs?  From the raw data of tql12-bench.sh.  The tree is the fork branch
spl-taskq-wake-bench (upstream master plus the spl module parameter
spl_taskq_wake_mode, int, default 0, in module/os/linux/spl/spl-taskq.c).
Master wakes a worker under tq_lock at every dispatch and calls
wake_up_all() on the taskq's wait queue under tq_lock after every task,
even when no worker sleeps and nobody waits.  An arm is a value of
spl_taskq_wake_mode at a point n (n online CPUs of one 40 vCPU VM); in every
arm zio_taskq_write is master's default 'sync null scale null' (no
wr_iss_h), zio_taskq_write_tpq is 16 (one z_wr_iss taskq: 1x25 at 32 CPUs,
1x28 at 36) and spl_taskq_thread_dynamic is 1:

    base  spl_taskq_wake_mode=0: master's behaviour; the baseline of every
          point
    k     spl_taskq_wake_mode=1: wake_up() of the dispatch only when
          waitqueue_active() (no worker sleeps: nothing to wake), and
          wake_up_all() on the wait queue after a task only when
          wq_has_sleeper()
    u     spl_taskq_wake_mode=2: as k, but the dispatch wake-up is done
          after tq_lock is dropped (a measurement of the remaining wake-up
          cost, not a candidate change: a wake-up after the unlock touches
          the taskq after its lock is dropped)

    tql12-report.py LOGDIR      the summary, on stdout
    tql12-report.py --plan      the arms of each point, their expected
                               layouts and the proof that they differ only in
                               the wake mode (no data needed)

LOGDIR holds raw/, check/ and, if it ran, lock/.  The throughput passes are
raw/P<k>, each with order.txt (one line per point visited: n, then its arms
in the order they ran) and raw/P<k>/n<N>/<arm>/<row>.* ; the warm-up raw/W1
is not reported.  Rows (J = n): z1 (one job, one file, zstd-9), zJ (J jobs,
regions of ONE file, zstd-9), vJ (J jobs, regions of ONE zvol, zstd-9) and
lJ (J jobs, regions of ONE file, lz4), all 128K sequential buffered writes of
half compressible data; sJ (4K random O_SYNC writes, one 32M file per job;
the metric is fio's IOPS) and wiJ (128K sequential buffered writes of half
compressible data, one 32M file per job, lz4).  The metric of every other
row is fio's MiB/s.  The rules are those of TASK-1207-TQL12, written before
the run, and TQL7's:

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
- section 3, "Does k keep both?", per arm (k and u): (a) whether it loses on
  any one-object row z1, zJ, vJ, lJ (a "lower" verdict or a ratio below
  0.97); (b) its ratio and verdict on sJ, with the ratios of other runs
  (TQL6's tpq12, TQL8's f2, TQL9B's h, TQL11's t12 and r12) quoted beside
  it; (c) wiJ and every row with CPU-s/GiB and p99; then the mechanism
  counters (the deltas of tasks_dispatched, thread_sleeps, thread_wakeups
  and thread_wakeups_nowork of the z_wr_iss taskq over the CPU window, per
  1000 tasks dispatched: a measurement, not a verdict); and per row u
  against k (u / k of the same pass, same verdict rule);
- the lock capture (section 5, outside the measured data): the share of CPU
  time spent waiting on the z_wr_iss taskq's tq_lock, split into the worker
  (taskq_thread) and the dispatch (taskq_dispatch*) class, and on all taskq
  locks, for sJ at n32, per arm.
"""

import itertools
import json
import math
import os
import re
import statistics
import sys
import time

BASE = "base"
CANDS = ("k", "u")
POINTS = (32, 36)
ARMS = {32: ("base", "k", "u"), 36: ("base", "k", "u")}
# by hand: wr_iss COUNTxTHREADS, from the derivation in formula() below:
# tpq 16 gives one taskq of 80 % of the CPUs (25 at 32, 28 at 36) in every
# arm; the arms differ only in spl_taskq_wake_mode.
EXPECT = {(32, "base"): "1x25", (32, "k"): "1x25", (32, "u"): "1x25",
          (36, "base"): "1x28", (36, "k"): "1x28", (36, "u"): "1x28"}
# zio_taskq_write of every arm (master's default: ISSUE sync, no ISSUE_HIGH),
# zio_taskq_write_tpq and spl_taskq_wake_mode of each, written by hand
WRITE_ROW = "sync null scale null"
TPQ = {"base": 16, "k": 16, "u": 16}
WAKE = {"base": 0, "k": 1, "u": 2}
# spl_taskq_thread_dynamic of each arm, by hand (spl is loaded with no
# parameter but spl_taskq_wake_mode)
DYN = {"base": 1, "k": 1, "u": 1}
KINDS = ("z1", "z", "v", "l", "s", "wi")
ONE_OBJECT = ("z1", "z", "v", "l")
KIND_NAME = {"z1": "z1", "z": "zJ", "v": "vJ", "l": "lJ", "s": "sJ",
             "wi": "wiJ"}
KIND_DESC = {"z1": "1 job, 1 file, zstd-9", "z": "J jobs, 1 file, zstd-9",
             "v": "J jobs, 1 zvol, zstd-9", "l": "J jobs, 1 file, lz4",
             "s": "4K random O_SYNC, 1 file per job (IOPS)",
             "wi": "128K seq buffered, 1 file per job, lz4"}
LOSS = 0.97
# Cross-run references on sJ, quoted only, never compared: ratios of other
# runs to their own baseline, (n32, n36).  TQL6's tpq12 against tpq16 (2 x
# 12 taskqs at 32 CPUs, 2 x 14 at 36), TQL8's f2 (fixed,2,25 / fixed,2,28),
# TQL9B's h (one wr_iss_h), TQL11's t12 (tpq 12, taskq by allocator) and r12
# (tpq 12, taskq per zio).
OTHER_SJ = (
    ("TQL6 tpq12", "TQL6's tpq12", {32: 1.1478, 36: 1.1275}),
    ("TQL8 f2", "TQL8's f2", {32: 1.0638, 36: 1.0488}),
    ("TQL9B h", "TQL9B's h", {32: 1.0263, 36: 1.0449}),
    ("TQL11 t12", "TQL11's t12", {32: 1.0916, 36: 1.1304}),
    ("TQL11 r12", "TQL11's r12", {32: 1.1101, 36: 1.0898}),
)
# the kstat counters of the wr_iss taskq that row.disp holds
COUNTERS = ("tasks_dispatched", "thread_sleeps", "thread_wakeups",
            "thread_wakeups_nowork")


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
        "spl_taskq_wake_mode | spl_taskq_thread_dynamic | layout | "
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
            out(f"| {n} | {a} | {WRITE_ROW} | {TPQ[a]} | {WAKE[a]} | "
                f"{DYN[a]} | {lay} | {exp} | {thr} |")
            if lay != exp:
                bad.append(f"n={n}: {a} gives {lay}, expected {exp}")
    out("")
    for n in POINTS:
        for a, b in itertools.combinations(ARMS[n], 2):
            if WAKE[a] == WAKE[b]:
                bad.append(f"n={n}: {a} and {b} share a wake mode "
                           f"({WAKE[a]})")
        if BASE not in ARMS[n]:
            bad.append(f"n={n}: no {BASE} arm")
        for a in ARMS[n]:
            if WRITE_ROW != "sync null scale null":
                bad.append(f"n={n}: {a}'s row is not master's default row")
            if DYN[a] != 1:
                bad.append(f"n={n}: {a}'s spl_taskq_thread_dynamic is not 1")
            if TPQ[a] != 16:
                bad.append(f"n={n}: {a}'s zio_taskq_write_tpq is not "
                           "master's 16")
            if layout(n, a) != layout(n, BASE):
                bad.append(f"n={n}: {a}'s layout ({layout(n, a)}) differs "
                           f"from base's ({layout(n, BASE)})")
            if WAKE[a] not in (0, 1, 2):
                bad.append(f"n={n}: {a}'s wake mode is not 0, 1 or 2")
        if (TPQ[BASE], WAKE[BASE]) != (16, 0):
            bad.append(f"n={n}: base is not master's behaviour (tpq 16, "
                       "wake mode 0)")
        if WAKE["k"] != 1:
            bad.append(f"n={n}: k is not wake mode 1")
        if WAKE["u"] != 2:
            bad.append(f"n={n}: u is not wake mode 2")
    for b in bad:
        out("FAIL " + b)
    if bad:
        out(f"PLAN FAILS: {len(bad)} problems")
        return False
    out(f"PLAN OK: {total} arm-points over {len(POINTS)} points; every arm "
        "gives its expected layout (1x25 at 32, 1x28 at 36, the same in "
        "base, k and u), the arms differ only in spl_taskq_wake_mode (0, 1, "
        "2), base is master's behaviour (tpq 16, wake mode 0), no arm has a "
        "wr_iss_h")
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
    """{counter: its delta over the CPU window, summed over the wr_iss
    taskqs, "taskqs": their number} from the lines "time kstat-name counter
    value" of row.disp (two reads of each counter of each taskq: the delta
    between its first and last line); None if the file is missing, a line
    is not of that form (a value "-" is a counter the kstat did not have),
    or a counter of a taskq has fewer than two reads."""
    try:
        with open(path) as f:
            ls = [ln.split() for ln in f if ln.strip()]
    except OSError:
        return None
    by = {}
    for w in ls:
        if len(w) != 4 or w[2] not in COUNTERS:
            return None
        try:
            by.setdefault((w[1], w[2]), []).append((float(w[0]), int(w[3])))
        except ValueError:
            return None
    names = sorted({nm for nm, _ in by})
    if not names:
        return None
    out = {c: 0 for c in COUNTERS}
    for nm in names:
        for c in COUNTERS:
            xs = by.get((nm, c))
            if not xs or len(xs) < 2:
                return None
            xs.sort()
            out[c] += xs[-1][1] - xs[0][1]
    out["taskqs"] = len(names)
    return out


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
                    v["tasks"] = v["sleeps_k"] = v["wakeups_k"] = None
                    v["nowork_k"] = v["disp_taskqs"] = None
                    if dsp:
                        v["disp_taskqs"] = dsp["taskqs"]
                        tk = dsp["tasks_dispatched"]
                        if tk > 0:
                            v["tasks"] = tk
                            v["sleeps_k"] = 1000.0 * dsp["thread_sleeps"] / tk
                            v["wakeups_k"] = \
                                1000.0 * dsp["thread_wakeups"] / tk
                            v["nowork_k"] = \
                                1000.0 * dsp["thread_wakeups_nowork"] / tk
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


def versus_k(passes, data):
    """{(n, kind): figures} of u against k in the same pass: the ratio of
    the two arms' ratios to base is u / k of that pass.  Over the passes
    that hold all three arms; the verdict is the rule above with base's
    spread over the same passes."""
    res = {}
    for n in POINTS:
        for kind in KINDS:
            ps = [p for p in passes if all((p, n, a, kind) in data
                                           for a in ("base", "k", "u"))]
            if not ps:
                continue
            rs = [(data[(p, n, "u", kind)]["metric"] /
                   data[(p, n, BASE, kind)]["metric"]) /
                  (data[(p, n, "k", kind)]["metric"] /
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


def mean_range(vs, key, nd):
    """"mean (min-max)" of the figures KEY of the rows VS."""
    xs = [v[key] for v in vs if v.get(key) is not None]
    if not xs:
        return "n/a"
    return (f"{statistics.mean(xs):.{nd}f} ({min(xs):.{nd}f}-"
            f"{max(xs):.{nd}f})")


def counter_table(passes, data):
    """The mechanism counters per row and arm: the deltas of the wr_iss
    taskq's counters over the CPU window, tasks dispatched and the others
    per 1000 tasks dispatched, mean and range over the passes."""
    print("Mechanism counters: `tasks_dispatched`, `thread_sleeps`, "
          "`thread_wakeups` and `thread_wakeups_nowork` of the `z_wr_iss` "
          "taskq kstat read at the two ends of the CPU window of every row; "
          "the table gives the tasks dispatched over the window and the "
          "other three per 1000 tasks dispatched, as mean (min-max) over the "
          "passes.  A worker goes to sleep (`thread_sleeps`) when the queue "
          "is empty and is woken (`thread_wakeups`) by a dispatch; a wake-up "
          "that finds no task is `thread_wakeups_nowork`.  k and u skip the "
          "wake-up of a dispatch when no worker sleeps, which should leave "
          "the sleeps and wake-ups per task near base's; a clear change "
          "would mean that the wake mode changes how often the workers "
          "sleep.  A measurement, not a verdict.\n")
    print("| n | row | arm | z_wr_iss taskqs | passes | tasks dispatched | "
          "thread_sleeps per 1000 tasks | thread_wakeups per 1000 tasks | "
          "thread_wakeups_nowork per 1000 tasks |")
    print("|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for a in ARMS[n]:
                vs = [data[(p, n, a, kind)] for p in passes
                      if (p, n, a, kind) in data and
                      data[(p, n, a, kind)].get("tasks") is not None]
                if not vs:
                    continue
                tq = sorted({v["disp_taskqs"] for v in vs})
                print(f"| {n} | {row_name(n, kind)} | {a} | "
                      f"{'/'.join(map(str, tq))} | {len(vs)} | "
                      f"{mean_range(vs, 'tasks', 0)} | "
                      f"{mean_range(vs, 'sleeps_k', 1)} | "
                      f"{mean_range(vs, 'wakeups_k', 1)} | "
                      f"{mean_range(vs, 'nowork_k', 1)} |")
    print()


def other_cols(n):
    return " | ".join(f"x{d[n]:.4f}" for _, _, d in OTHER_SJ)


def other_text():
    return "; ".join(f"{pos} " + ", ".join(f"n{n} x{d[n]:.4f}"
                                           for n in POINTS)
                     for _, pos, d in OTHER_SJ)


def decision(res, vk, passes, data):
    """Section 3: each of k and u against base at every (n, row), the
    mechanism counters and u against k; returns the closing lines: one
    sentence per arm and question (a), (b), (c), and the u against k
    line."""
    print("## 3. Does k keep both? (arm / base, same pass)\n")
    print("Layouts (COUNTxTHREADS of wr_iss; no arm has a wr_iss_h), "
          "zio_taskq_write, zio_taskq_write_tpq, spl_taskq_wake_mode and "
          "spl_taskq_thread_dynamic of each arm:\n")
    print("| arm | zio_taskq_write | tpq | spl_taskq_wake_mode | "
          "spl_taskq_thread_dynamic | " +
          " | ".join(f"layout n{n}" for n in POINTS) + " |")
    print("|---|---|---|---|---|" + "---|" * len(POINTS))
    for a in ARMS[POINTS[0]]:
        print(f"| {a} | {WRITE_ROW} | {TPQ[a]} | {WAKE[a]} | {DYN[a]} | " +
              " | ".join(layout(n, a) for n in POINTS) + " |")
    print()
    print("Master wakes a worker under `tq_lock` at every dispatch and calls "
          "`wake_up_all()` on the taskq's wait queue under `tq_lock` after "
          "every task, even when no worker sleeps and nobody waits.  Arm k "
          "(`spl_taskq_wake_mode=1`) skips those wake-ups when nobody is "
          "there to wake (`waitqueue_active()` for the dispatch, "
          "`wq_has_sleeper()` for the wait queue).  Arm u "
          "(`spl_taskq_wake_mode=2`) is k with the dispatch wake-up done "
          "after `tq_lock` is dropped: a measurement of the remaining "
          "wake-up cost, not a candidate change, since a wake-up after the "
          "unlock touches the taskq after its lock is dropped.  The taskq "
          "layout is master's in every arm (one `z_wr_iss` taskq of 25 and "
          "28 threads at n32 and n36), so the dispatch order and the "
          "allocation order are unchanged.\n")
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
          "five columns are the ratios of **other runs**, quoted as "
          "cross-run references and not part of this run's comparison: "
          "TQL6's tpq12 (2 x 12 at n32, 2 x 14 at n36) to tpq16, TQL8's f2 "
          "(2 x 25, 2 x 28) to base, TQL9B's h (one wr_iss_h) to base and "
          "TQL11's t12 (tpq 12, the taskq picked by allocator) and r12 "
          "(tpq 12, the taskq picked per zio) to base.\n")
    print("| arm | n | geo ratio | min | max | p perm | spread | verdict | " +
          " | ".join(f"{lab} (another run)" for lab, _, _ in OTHER_SJ) +
          " |")
    print("|---|---|---|---|---|---|---|---|" + "---|" * len(OTHER_SJ))
    for x in CANDS:
        for n in POINTS:
            v = res.get((n, "s", x))
            if v:
                print(f"| {x} | {n} | {v['geo']:.4f} | {v['min']:.4f} | "
                      f"{v['max']:.4f} | {v['p']:.3f} | "
                      f"{100 * v['spread']:.2f} % | {v['verdict']} | "
                      f"{other_cols(n)} |")
            else:
                print(f"| {x} | {n} | n/a | | | | | | {other_cols(n)} |")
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
    counter_table(passes, data)
    print("u against k, row by row (the ratio of u's ratio to base over "
          "k's ratio to base, passes that hold the three arms, so u / k of "
          "the same pass; the verdict is the rule above with base's spread "
          "over the same passes):\n")
    print("| n | row | passes | u / k geo ratio | min | max | p perm | "
          "verdict |")
    print("|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            v = vk.get((n, kind))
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
            one(x, "s", n) for n in POINTS) + " (other runs: " +
            other_text() + ")")
        sent.append("(c) on wiJ it is " + "; ".join(
            one(x, "wi", n, True) for n in POINTS) + (
                note if x == CANDS[-1] else ""))
        closing.append("; ".join(sent) + ".")
    parts = []
    for kind in KINDS:
        cs = [f"n{n} x{vk[(n, kind)]['geo']:.4f}"
              f" ({vk[(n, kind)]['verdict']})" if (n, kind) in vk
              else f"n{n} n/a" for n in POINTS]
        parts.append(f"{KIND_NAME[kind]} " + ", ".join(cs))
    closing.append("u against k, per row (the ratio of the two arms' "
                   "ratios to base, same pass pairing): " +
                   "; ".join(parts) + ".")
    return closing


def layouts_table(raw, passes):
    print("## Taskq layout per point and arm (layout.txt)\n")
    print("The write issue taskqs the imported pool had, against the arm's "
          "expected layout (spa_taskqs_init()'s formula for 'sync' at the "
          "arm's zio_taskq_write_tpq), the parameters read back from "
          "/sys/module after the import (zio_taskq_write_tpq, "
          "spl_taskq_wake_mode, spl_taskq_thread_dynamic) and the number of "
          "wr_iss_h taskqs (none in any arm); the driver stops on a "
          "mismatch, so a mismatch here is a bug.  The observed layout is "
          "the count and threads_max of the wr_iss taskqs (one z_wr_iss in "
          "every arm).\n")
    print("| n | arm | expected | observed (every pass) | tpq | "
          "wake mode | spl dynamic | wr_iss_h taskqs | CPU set | ok |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for a in ARMS[n]:
            obs = set()
            cpus = set()
            dyn = set()
            tpq = set()
            wak = set()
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
                            if ln.startswith("spl_taskq_wake_mode "):
                                wak.add(ln.split()[1])
                except OSError:
                    pass
            if not obs:
                continue
            ok = (obs == {layout(n, a)} and dyn == {str(DYN[a])} and
                  tpq == {str(TPQ[a])} and wak == {str(WAKE[a])} and
                  hq == {"0"})
            print(f"| {n} | {a} | {layout(n, a)} | "
                  f"{', '.join(sorted(obs))} | {', '.join(sorted(tpq))} | "
                  f"{', '.join(sorted(wak))} | {', '.join(sorted(dyn))} | "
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
    z_wr_iss (wr_iss: one taskq in every arm; a numbered suffix is
    stripped), split into the worker, dispatch and other classes of
    tq_lock."""
    out = {}
    for a in ARMS[32]:
        g = read_lock_tsv(os.path.join(
            logdir, "lock", "n32", a, "sJ.agg.tsv"))
        if not g:
            out[a] = None
            continue
        span, ncpu, tq = g
        f = {"span": span, "cs": span * ncpu, "fam": {}, "wr": 0.0,
             "wr_cls": [0.0, 0.0, 0.0], "all": 0.0, "wq_wr": 0.0,
             "wq_all": 0.0, "un": 0.0}
        for nm, cl, tot in tq:
            fam = re.sub(r"_\d+$", "", nm)
            if cl in TQ_CLS:
                f["all"] += tot
                f["fam"][fam] = f["fam"].get(fam, 0.0) + tot
                if fam == "z_wr_iss":
                    f["wr"] += tot
                    f["wr_cls"][TQ_CLS.index(cl)] += tot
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
    per arm, split into the worker and the dispatch class, and all taskq
    locks."""
    parts = []
    for a in ARMS[32]:
        f = figs.get(a)
        if not f:
            parts.append(f"{a} n/a")
            continue
        cs = f["cs"]
        parts.append(f"{a} z_wr_iss {100 * f['wr'] / cs:.2f} % (worker "
                     f"{100 * f['wr_cls'][0] / cs:.2f} %, dispatch "
                     f"{100 * f['wr_cls'][1] / cs:.2f} %; all taskq locks "
                     f"{100 * f['all'] / cs:.2f} %)")
    return ("tq_lock wait, % of CPU time, z_wr_iss split into the worker "
            "(taskq_thread) and dispatch (taskq_dispatch*) classes, sJ at "
            "n32, one capture per arm (a figure, not a verdict): " +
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
          "burnt from above.  z_wr_iss is the arm's one wr_iss taskq.  One "
          "capture per arm: a figure, not a verdict.\n")
    print("| arm | layout | span s | z_wr_iss tq_lock % | worker "
          "(taskq_thread) % | dispatch (taskq_dispatch*) % | other % | all "
          "taskq tq_lock % | z_wr_iss share of all | wait-queue lock % "
          "(z_wr_iss / all) | unmapped tq_lock % |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for a in ARMS[32]:
        f = figs[a]
        if not f:
            print(f"| {a} | {layout(32, a)} | n/a | n/a | n/a | n/a | n/a "
                  "| n/a | n/a | n/a | n/a |")
            continue
        cs = f["cs"]
        w, d, o = (100 * x / cs for x in f["wr_cls"])
        print(f"| {a} | {layout(32, a)} | {f['span']:.1f} | "
              f"{100 * f['wr'] / cs:.2f} | {w:.2f} | {d:.2f} | {o:.2f} | "
              f"{100 * f['all'] / cs:.2f} | "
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
    if len(sys.argv) != 2:
        sys.exit("usage: tql12-report.py LOGDIR | --plan")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1207-TQL12 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}.\n")
    for p in passes:
        print(f"- {p}: " + "; ".join(
            f"n{n} {' '.join(a)}" for n, a in
            pass_order(raw, p).items()))
    print()
    res = verdicts(passes, data)
    table_verdicts(res)
    table_best(res)
    closing = decision(res, versus_k(passes, data), passes, data)
    noise(raw, passes, data)
    layouts_table(raw, passes)
    means_table(passes, data)
    pool_table(passes, data)
    figs = lock_figures(logdir)
    lock_section(figs)
    per_pass(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(closing + [lock_sentence(figs)]) + "\n")


if __name__ == "__main__":
    main()
