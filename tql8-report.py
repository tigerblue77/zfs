#!/usr/bin/env python3
"""TASK-1206-TQL8 report: does a second write issue taskq that keeps the
thread count of the default's one (zio_taskq_write='fixed,2,T null scale
null', T = 25 at 32 online CPUs, 28 at 36) keep both the single-object
throughput and the gain on 4K random O_SYNC writes?  From the raw data of
tql8-bench.sh.  An arm is a value of zio_taskq_write at a point n (n online
CPUs of one 40 vCPU VM): "base" is master's default ('sync null scale
null', tpq 16: one taskq, the baseline of every point) and "f2" the fixed
row (two taskqs of the same threads).

    tql8-report.py LOGDIR      the summary, on stdout
    tql8-report.py --plan      the arms of each point, their expected
                               layouts and the proof that they differ
                               (no data needed)

LOGDIR holds raw/, check/ and, if the lock captures ran, lock/.  The
throughput passes are raw/P<k>, each with order.txt (one line per point
visited: n, then its arms in the order they ran) and
raw/P<k>/n<N>/<arm>/<row>.* ; the warm-up raw/W1 is not reported.  Rows
(J = n): z1 (one job, one file, zstd-9), zJ (J jobs, regions of ONE file,
zstd-9), vJ (J jobs, regions of ONE zvol, zstd-9) and lJ (J jobs, regions
of ONE file, lz4), all 128K sequential buffered writes of half
compressible data; sJ (4K random O_SYNC writes, one 32M file per job; the
metric is fio's IOPS) and wiJ (128K sequential buffered writes of half
compressible data, one 32M file per job, lz4).  The metric of every other
row is fio's MiB/s.  The rules are those of TASK-1206-TQL8, written before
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
- section 3, "Does f2 keep both?": (a) whether f2 loses on any one-object
  row z1, zJ, vJ, lJ (a "lower" verdict or a ratio below 0.97); (b) f2's
  ratio and verdict on sJ, with TQL6's tpq12 ratios on sJ (another run)
  quoted beside it; (c) wiJ, CPU-s/GiB and p99 for f2;
- the lock capture (section 5, outside the measured data): the share of
  CPU time spent waiting on the z_wr_iss taskqs' tq_lock and on all taskq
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
CAND = "f2"
POINTS = (32, 36)
ARMS = {32: ("base", "f2"), 36: ("base", "f2")}
EXPECT = {(32, "base"): "1x25", (32, "f2"): "2x25",
          (36, "base"): "1x28", (36, "f2"): "2x28"}
# zio_taskq_write of each arm, written by hand, as the parameter reads back
WRITE_ROW = {(32, "base"): "sync null scale null",
             (32, "f2"): "fixed,2,25 null scale null",
             (36, "base"): "sync null scale null",
             (36, "f2"): "fixed,2,28 null scale null"}
TPQ = 16
KINDS = ("z1", "z", "v", "l", "s", "wi")
ONE_OBJECT = ("z1", "z", "v", "l")
KIND_NAME = {"z1": "z1", "z": "zJ", "v": "vJ", "l": "lJ", "s": "sJ",
             "wi": "wiJ"}
KIND_DESC = {"z1": "1 job, 1 file, zstd-9", "z": "J jobs, 1 file, zstd-9",
             "v": "J jobs, 1 zvol, zstd-9", "l": "J jobs, 1 file, lz4",
             "s": "4K random O_SYNC, 1 file per job (IOPS)",
             "wi": "128K seq buffered, 1 file per job, lz4"}
LOSS = 0.97
# TQL6's tpq12 against tpq16 on sJ (another run, 2 x 12 taskqs at 32 CPUs,
# 2 x 14 at 36), quoted as a cross-run reference only.
TQL6_SJ = {32: 1.1478, 36: 1.1275}


def formula(n, tpq, pct=80, na=4, cpa=4):
    """(count, threads_max) of the write issue taskqs of spa_taskqs_init()
    (ZTI_MODE_SYNC) at n online CPUs."""
    thr = max(1, n * pct // 100)
    count = max(1, thr // max(1, tpq))
    count = max(count, (pct + 99) // 100)
    alloc = max(min(na, n // max(cpa, 1)), 1)
    count = min(count, alloc)
    while alloc % count != 0 and alloc < count * 2:
        count -= 1
    value = min((pct + count // 2) // count, 100)
    return count, max(1, n * value // 100)


def fixed_of(row):
    m = re.match(r"fixed,(\d+),(\d+)( |$)", row)
    return (int(m.group(1)), int(m.group(2))) if m else None


def layout(n, arm):
    """COUNTxTHREADS the arm gives: spa_taskqs_init()'s formula for base,
    the fixed row's own numbers for f2."""
    fx = fixed_of(WRITE_ROW[(n, arm)])
    c, t = fx if fx else formula(n, TPQ)
    return f"{c}x{t}"


def plan(out=print):
    """Print the plan table and the proof; True if it holds."""
    out("| n | arm | zio_taskq_write | layout | expected | issue threads |")
    out("|---|---|---|---|---|---|")
    bad = []
    total = 0
    for n in POINTS:
        for a in ARMS[n]:
            total += 1
            lay = layout(n, a)
            exp = EXPECT.get((n, a), "none")
            c, t = lay.split("x")
            out(f"| {n} | {a} | {WRITE_ROW[(n, a)]} | {lay} | {exp} | "
                f"{int(c) * int(t)} |")
            if lay != exp:
                bad.append(f"n={n}: {a} gives {lay}, expected {exp}")
    out("")
    for n in POINTS:
        for a, b in itertools.combinations(ARMS[n], 2):
            if layout(n, a) == layout(n, b):
                bad.append(f"n={n}: {a} and {b} share a layout")
        if BASE not in ARMS[n]:
            bad.append(f"n={n}: no {BASE} arm")
        if WRITE_ROW[(n, BASE)] != "sync null scale null":
            bad.append(f"n={n}: base is not master's default row")
        c, t = map(int, layout(n, BASE).split("x"))
        fx = fixed_of(WRITE_ROW[(n, CAND)])
        if not fx:
            bad.append(f"n={n}: f2's row is not a fixed row")
        elif fx[1] != c * t or fx[0] < 2:
            bad.append(f"n={n}: f2 ({layout(n, CAND)}) does not keep "
                       f"base's ({layout(n, BASE)}) threads in each of at "
                       "least 2 taskqs")
    for b in bad:
        out("FAIL " + b)
    if bad:
        out(f"PLAN FAILS: {len(bad)} problems")
        return False
    out(f"PLAN OK: {total} arm-points over {len(POINTS)} points; every arm "
        "gives its expected layout, the two arms of a point differ (1x25 vs "
        "2x25 at 32, 1x28 vs 2x28 at 36), f2 keeps base's threads in each "
        "of its taskqs")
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
                    s0 = load_snap(os.path.join(ad, r + ".snap0"))
                    s1 = load_snap(os.path.join(ad, r + ".snap1"))
                    v = dict(fio)
                    v["metric"] = fio["iops"] if kind == "s" else fio["bw"] / 2**20
                    v.update(pio or {"pool_mibs": None, "pool_src": None,
                                     "pool_kstat": None, "pool_ram0": None})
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
                thr = max(0.03, spread)
                if len(rs) < 3:
                    verdict = "fewer than 3 passes"
                elif g >= 1.03 and (pp <= 0.05 or min(rs) > 1 + thr):
                    verdict = "higher"
                elif g <= 0.97 and (pp <= 0.05 or max(rs) < 1 - thr):
                    verdict = "lower"
                else:
                    verdict = "no difference shown"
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


def decision(res):
    """Section 3: f2 against base at every (n, row); returns the closing
    lines (a), (b), (c)."""
    print("## 3. Does f2 keep both? (f2 / base, same pass)\n")
    print("Layouts (COUNTxTHREADS) and zio_taskq_write of each arm:\n")
    print("| arm | zio_taskq_write at n32 | " + " | ".join(
        f"layout n{n}" for n in POINTS) + " |")
    print("|---|---|" + "---|" * len(POINTS))
    for a in ("base", "f2"):
        print(f"| {a} | {WRITE_ROW[(POINTS[0], a)]} | " + " | ".join(
            layout(n, a) for n in POINTS) + " |")
    print()
    print("Ratio of f2 to base of the row's metric (fio MiB/s, IOPS for "
          "sJ), geometric mean over the passes; H = higher, L = lower "
          f"verdict, ! = ratio below {LOSS}:\n")
    print("| row | workload | " + " | ".join(f"n{n}" for n in POINTS) +
          " |")
    print("|---|---|" + "---|" * len(POINTS))
    miss = 0
    for kind in KINDS:
        cs = []
        for n in POINTS:
            v = res.get((n, kind, CAND))
            if not v:
                cs.append("n/a")
                miss += 1
            else:
                cs.append(cellfmt(v))
        print(f"| {KIND_NAME[kind]} | {KIND_DESC[kind]} | " +
              " | ".join(cs) + " |")
    print()
    print("(a) The one-object rows (f2 loses = a \"lower\" verdict or a "
          f"ratio below {LOSS}):\n")
    print("| n | row | geo ratio | min | max | verdict | pool MiB/s ratio "
          "| loses |")
    print("|---|---|---|---|---|---|---|---|")
    losses = []
    cells = []
    for kind in ONE_OBJECT:
        for n in POINTS:
            v = res.get((n, kind, CAND))
            if not v:
                continue
            cells.append((n, kind, v))
            loses = v["verdict"] == "lower" or v["geo"] < LOSS
            if loses:
                losses.append((n, kind, v))
            print(f"| {n} | {row_name(n, kind)} | {v['geo']:.4f} | "
                  f"{v['min']:.4f} | {v['max']:.4f} | {v['verdict']} | "
                  f"{fmt(v['pool_geo'], 4)} | {'YES' if loses else 'no'} |")
    print()
    print("(b) sJ, 4K random O_SYNC writes, one file per job.  The last "
          "column is TQL6's ratio of tpq12 (2 x 12 at n32, 2 x 14 at n36) "
          "to tpq16 on its sJ row: **another run**, a cross-run "
          "reference and not part of this run's comparison.\n")
    print("| n | geo ratio (f2 / base) | min | max | p perm | spread | "
          "verdict | TQL6 tpq12 ratio (another run) |")
    print("|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        v = res.get((n, "s", CAND))
        if v:
            print(f"| {n} | {v['geo']:.4f} | {v['min']:.4f} | "
                  f"{v['max']:.4f} | {v['p']:.3f} | "
                  f"{100 * v['spread']:.2f} % | {v['verdict']} | "
                  f"x{TQL6_SJ[n]:.4f} |")
        else:
            print(f"| {n} | n/a | | | | | | x{TQL6_SJ[n]:.4f} |")
    print()
    print("(c) wiJ, with the CPU-seconds per GiB and p99 ratios of f2 to "
          "base (above 1 = f2 costs more CPU per byte, f2's latency is "
          "higher), every row:\n")
    print("| n | row | geo ratio | verdict | CPU-s/GiB ratio | p99 ratio |")
    print("|---|---|---|---|---|---|")
    for kind in ("wi",) + tuple(k for k in KINDS if k != "wi"):
        for n in POINTS:
            v = res.get((n, kind, CAND))
            if v:
                print(f"| {n} | {row_name(n, kind)} | {v['geo']:.4f} | "
                      f"{v['verdict']} | {fmt(v['cpu_geo'], 4)} | "
                      f"{fmt(v['p99_geo'], 4)} |")
    print()
    note = f" ({miss} cells not measured)" if miss else ""
    closing = []
    if losses:
        parts = [f"{row_name(n, k)} x{v['geo']:.4f} "
                 f"({(1 - v['geo']) * 100:.1f} % lower, verdict "
                 f"{v['verdict']}, p {v['p']:.3f})"
                 for (n, k, v) in sorted(losses, key=lambda t: t[2]["geo"])]
        closing.append("(a) f2 loses on " + str(len(losses)) + " of " +
                       str(len(cells)) + " one-object rows measured: " +
                       "; ".join(parts) + ".")
    else:
        w = min(cells, key=lambda t: t[2]["geo"]) if cells else None
        closing.append("(a) f2 loses on no one-object row (z1, zJ, vJ, lJ: "
                       f"no 'lower' verdict, every ratio >= {LOSS}); the "
                       "lowest ratio " + (
                           f"is {row_name(w[0], w[1])} x{w[2]['geo']:.4f}"
                           if w else "is n/a") + ".")

    def one(kind, n, with_cost=False):
        v = res.get((n, kind, CAND))
        if not v:
            return f"n{n} n/a"
        t = f"n{n} x{v['geo']:.4f} ({v['verdict']}, p {v['p']:.3f})"
        if with_cost:
            t += (f", CPU-s/GiB x{fmt(v['cpu_geo'], 4)}, "
                  f"p99 x{fmt(v['p99_geo'], 4)}")
        return t
    closing.append("(b) on sJ f2 is " + "; ".join(
        one("s", n) for n in POINTS) + " (TQL6's tpq12, another run: " +
        ", ".join(f"n{n} x{TQL6_SJ[n]:.4f}" for n in POINTS) + ").")
    closing.append("(c) on wiJ f2 is " + "; ".join(
        one("wi", n, True) for n in POINTS) + "." + note)
    return closing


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


def layouts_table(raw, passes):
    print("## Taskq layout per point and arm (layout.txt)\n")
    print("The write issue taskqs the imported pool had, against the "
          "arm's expected layout (spa_taskqs_init()'s formula for base, "
          "the fixed row's own count and threads for f2); the driver "
          "stops on a mismatch, so a mismatch here is a bug.\n")
    print("| n | arm | expected | observed (every pass) | CPU set | ok |")
    print("|---|---|---|---|---|---|")
    for n in POINTS:
        for a in ARMS[n]:
            obs = set()
            cpus = set()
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
                                obs.add(f"{m.group(1)}x"
                                        f"{'/'.join(th)}")
                            if ln.startswith("cpus online"):
                                cpus.add(ln.split(None, 2)[2].strip())
                except OSError:
                    pass
            if not obs:
                continue
            ok = obs == {layout(n, a)}
            print(f"| {n} | {a} | {layout(n, a)} | "
                  f"{', '.join(sorted(obs))} | {'; '.join(sorted(cpus))} | "
                  f"{'yes' if ok else 'NO'} |")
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


TQ_CLS = ("tq_lock: worker (taskq_thread)",
          "tq_lock: dispatch (taskq_dispatch*)",
          "tq_lock: other taskq_*/task_*")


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


def lock_section(logdir):
    """Section 5: the lock captures of sJ at n32 (outside the measured
    data): CPU time spent waiting on tq_lock, per arm."""
    print("## 5. Lock capture: sJ at n32, one capture per arm "
          "(outside the measured data)\n")
    got = {}
    for a in ARMS[32]:
        got[a] = read_lock_tsv(os.path.join(
            logdir, "lock", "n32", a, "sJ.agg.tsv"))
    if not any(got.values()):
        print("Not run, or no capture could be read (see driver.log and "
              "the report's setup notes for the reason).\n")
        return
    print("`perf` lock:contention events with call chains over about 10 s "
          "of sJ, charged by tql4-lock.py to the taskq whose lock was "
          "waited for (the three tq_lock classes: workers, dispatchers, "
          "other; the wait-queue lock is listed apart).  % of CPU time = "
          "wait / (capture span x CPUs); a spinlock's wait bounds the CPU "
          "burnt from above.  One capture per arm: a figure, not a "
          "verdict.  Compare with the figures in the pull request body "
          "(27.4 % against 3.3 %).\n")
    print("| arm | layout | span s | z_wr_iss tq_lock % | all taskq "
          "tq_lock % | z_wr_iss share of all | wait-queue lock % "
          "(z_wr_iss / all) | unmapped tq_lock % |")
    print("|---|---|---|---|---|---|---|---|")
    detail = {}
    for a in ARMS[32]:
        g = got[a]
        if not g:
            print(f"| {a} | {layout(32, a)} | n/a | n/a | n/a | n/a | n/a "
                  "| n/a |")
            continue
        span, ncpu, tq = g
        cs = span * ncpu
        fam = {}
        wr = al = wq_wr = wq_all = un = 0.0
        for nm, cl, tot in tq:
            f = re.sub(r"_\d+$", "", nm)
            if cl in TQ_CLS:
                al += tot
                fam[f] = fam.get(f, 0.0) + tot
                if f == "z_wr_iss":
                    wr += tot
                if nm == "unmapped":
                    un += tot
            else:
                wq_all += tot
                if f == "z_wr_iss":
                    wq_wr += tot
        detail[a] = (fam, cs)
        print(f"| {a} | {layout(32, a)} | {span:.1f} | {100 * wr / cs:.2f} "
              f"| {100 * al / cs:.2f} | "
              f"{fmt(100 * wr / al if al else None, 1)} % | "
              f"{100 * wq_wr / cs:.2f} / {100 * wq_all / cs:.2f} | "
              f"{100 * un / cs:.2f} |")
    print()
    print("tq_lock wait by taskq family, % of CPU time:\n")
    fams = sorted({f for fam, _ in detail.values() for f in fam})
    print("| family | " + " | ".join(ARMS[32]) + " |")
    print("|---|" + "---|" * len(ARMS[32]))
    for f in sorted(fams, key=lambda f: -max(
            d[0].get(f, 0.0) / d[1] for d in detail.values())):
        print(f"| {f} | " + " | ".join(
            f"{100 * detail[a][0].get(f, 0.0) / detail[a][1]:.2f}"
            if a in detail else "n/a" for a in ARMS[32]) + " |")
    print()


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--plan":
        sys.exit(0 if plan() else 1)
    if len(sys.argv) != 2:
        sys.exit("usage: tql8-report.py LOGDIR | --plan")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1206-TQL8 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}.\n")
    for p in passes:
        print(f"- {p}: " + "; ".join(
            f"n{n} {' '.join(a)}" for n, a in
            pass_order(raw, p).items()))
    print()
    res = verdicts(passes, data)
    table_verdicts(res)
    table_best(res)
    closing = decision(res)
    noise(raw, passes, data)
    layouts_table(raw, passes)
    means_table(passes, data)
    pool_table(passes, data)
    lock_section(logdir)
    per_pass(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(closing) + "\n")


if __name__ == "__main__":
    main()
