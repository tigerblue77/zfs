#!/usr/bin/env python3
"""TASK-1130-TQL5 report: SPL taskq settings on upstream master against
the defaults (tpq16, the baseline), from the raw data of tql5-bench.sh.
Arms: tpq8 (zio_taskq_write_tpq=8), pct40 (zio_taskq_batch_pct=40), fx1x12
and fx1x16 (zio_taskq_write="fixed,1,N null scale null"), tql (master plus
the SPL change that does less wake-up work under tq_lock) and bind1
(spl_taskq_thread_bind=1).

    tql5-report.py LOGDIR

LOGDIR holds raw/ and check/.  Throughput passes are raw/A<n> (all rows)
and raw/B<n> (s32 and wi1), lock passes raw/LA<n> and raw/LB<n> (their
.agg.tsv files, written by tql5-lock.py agg).  The rules are those of
TASK-1130-TQL5, written before the run:

- per row, arm X and pass holding both X and tpq16, ratio = X / tpq16 of
  the row's metric (IOPS for sJ, MiB/s for wJ and wiJ) in that pass; per
  row and X, the geometric mean of the ratios and the exact sign-flip
  permutation p (two-sided) of their logarithms;
- spread of a row and X = (max - min) / (2 x median) of tpq16's metric
  over the same passes;
- verdict, over at least 3 passes: "higher" if geo >= 1.03 and
  (p <= 0.05 or every ratio above 1 + max(0.03, spread)); "lower" if
  geo <= 0.97 and (p <= 0.05 or every ratio below 1 - max(0.03,
  spread)); otherwise "no difference shown";
- p99 latency (sJ rows): listed, "worse" if geo >= 1.05, "better" if
  geo <= 0.95, not part of the decision;
- N (no loss on any row), per arm: on every row the arm ran, geo >= 0.97
  and no "lower" verdict;
- the closing line: the arms with s32 "higher" and N holding on all four
  rows keep s32's gain with no loss (wi1 "higher" is named with them);
  an arm that ran on s32 and wi1 only cannot qualify;
- lock passes, means over the lock passes holding the row and arm, % of
  CPU time = wait / (capture s x CPUs): TQ = the three tq_lock classes;
  per taskq family (the taskqs one zio_taskqs entry makes, z_wr_iss_0..3
  -> z_wr_iss); WI = TQ of the write issue taskqs, z_wr_iss and
  z_wr_iss_h;
  S (symbols): in every s32 capture, taskq_thread holds >= 80 % of the
  spinlock wait taken directly under kthread; a capture that fails it is
  named, and its arm's lock figures are void;
  Q0 (the premise): s32 tpq16 TQ >= 10 %;
  Q1 (attribution): on s32 tpq16, the share of TQ that the address map
  names >= 90 %;
  Q2 (where it is): on s32 tpq16, WI's share of TQ >= 50 %;
  Q3 (the lever acts), per X: s32's WI at X <= 0.5 x tpq16's.
"""

import collections
import itertools
import json
import math
import os
import re
import statistics
import sys

ARMS = ("tpq16", "tpq8", "pct40", "fx1x12", "fx1x16", "tql", "bind1")
BASE = "tpq16"
OTHERS = ARMS[1:]
TQ_CLASSES = ("tq_lock: worker (taskq_thread)",
              "tq_lock: dispatch (taskq_dispatch*)",
              "tq_lock: other taskq_*/task_*")
WAITQ = "taskq wait-queue lock (__wake_up etc. from taskq_*)"
WAKE = "taskq wake-up, scheduler locks (from taskq_*)"
DMU_TX = ("dmu_tx_quota", "dmu_tx_dirty_throttle", "dmu_tx_dirty_delay",
          "dmu_tx_dirty_over_max", "dmu_tx_memory_reserve")
WI = ("z_wr_iss", "z_wr_iss_h")


def unit(r):
    return "IOPS" if r.startswith("s") else "MiB/s"


def row_key(r):
    m = re.fullmatch(r"([a-z]+)(\d+)", r)
    order = {"s": 0, "w": 1, "wi": 2}
    return (order.get(m.group(1), 9), -int(m.group(2))) if m else (9, 0)


def family(name):
    return re.sub(r"_\d+$", "", name)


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


def load_snap(path):
    out = {"dmu_tx": {}, "tq": {}, "load1": None, "time": None,
           "infl": None}
    try:
        with open(path) as f:
            for ln in f:
                w = ln.split()
                if not w:
                    continue
                if w[0] == "time":
                    out["time"] = float(w[1])
                elif w[0] == "loadavg":
                    out["load1"] = float(w[1])
                elif w[0] == "spa_asize_inflation":
                    out["infl"] = w[1]
                elif w[0] == "dmu_tx" and len(w) == 3:
                    out["dmu_tx"][w[1]] = int(w[2])
                elif w[0] == "tq" and len(w) == 4:
                    name = re.sub(r"\.\d+$", "", w[1])
                    t = out["tq"].setdefault(name, {})
                    t[w[2]] = t.get(w[2], 0) + int(w[3])
    except OSError:
        return None
    return out


def load_agg(path):
    """Span, CPUs, map figures, classes, taskqs and dispatch callers of
    one tql5-lock.py .agg.tsv."""
    d = {"span": None, "ncpu": None, "map": None, "head": [], "class": {},
         "tq": {}, "tqd": {}, "sym": None}
    with open(path) as f:
        for ln in f:
            w = ln.rstrip("\n").split("\t")
            if w[0] == "#span":
                d["span"], d["ncpu"] = float(w[1]), int(w[2])
                d["head"] = w[3:]
            elif w[0] == "#map":
                d["map"] = (int(w[1]), int(w[2]), float(w[3]), float(w[4]))
            elif w[0] == "#sym":
                kt, kq = float(w[1]), float(w[2])
                d["sym"] = 100.0 * kq / kt if kt > 0 else None
            elif w[0] == "class" and len(w) >= 6:
                d["class"][(w[1], w[2])] = float(w[4])
            elif w[0] == "tq" and len(w) >= 7:
                d["tq"][(w[1], w[2], w[3])] = float(w[5])
            elif w[0] == "tqd" and len(w) >= 7:
                d["tqd"][(w[1], w[2], w[3])] = float(w[5])
    return d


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


def pass_order(raw, name):
    try:
        with open(os.path.join(raw, name, "order.txt")) as f:
            return f.read().split()
    except OSError:
        return []


def passes_of(raw, prefix):
    try:
        ds = os.listdir(raw)
    except OSError:
        return []
    return sorted((d for d in ds
                   if re.fullmatch(re.escape(prefix) + r"\d+", d)),
                  key=lambda d: int(d[len(prefix):]))


def rows_in(raw, passes, suffix):
    rs = set()
    for p in passes:
        for a in ARMS:
            try:
                for fn in os.listdir(os.path.join(raw, p, a)):
                    if fn.endswith(suffix):
                        rs.add(fn[:-len(suffix)])
            except OSError:
                pass
    return sorted(rs, key=row_key)


def collect(raw):
    groups = [g for g in (passes_of(raw, "A"), passes_of(raw, "B")) if g]
    passes = [p for g in groups for p in g]
    rows = rows_in(raw, passes, ".json")
    data = {}
    for pn in passes:
        for a in ARMS:
            ad = os.path.join(raw, pn, a)
            for r in rows:
                fio = load_fio(os.path.join(ad, r + ".json"))
                if fio is None:
                    continue
                cpu = load_cpu(os.path.join(ad, r + ".cpu"))
                s0 = load_snap(os.path.join(ad, r + ".snap0"))
                s1 = load_snap(os.path.join(ad, r + ".snap1"))
                v = dict(fio)
                v["metric"] = fio["iops"] if unit(r) == "IOPS" else \
                    fio["bw"] / 2**20
                if cpu:
                    gib = fio["bw"] * cpu["window"] / 2**30
                    v["cpu_gib"] = cpu["busy_s"] / gib if gib > 0 else None
                    v["steal"] = cpu["steal"]
                else:
                    v["cpu_gib"] = v["steal"] = None
                v["load1"] = s1["load1"] if s1 else None
                v["infl"] = s0["infl"] if s0 else None
                if s0 and s1:
                    v["dmu_tx"] = {k: s1["dmu_tx"].get(k, 0) -
                                   s0["dmu_tx"].get(k, 0) for k in DMU_TX}
                    if s0["time"] and s1["time"]:
                        v["span"] = s1["time"] - s0["time"]
                    v["tq"] = {}
                    for name, t1 in s1["tq"].items():
                        t0 = s0["tq"].get(name, {})
                        v["tq"][name] = {k: t1.get(k, 0) - t0.get(k, 0)
                                         for k in t1}
                data[(pn, a, r)] = v
    return groups, passes, rows, data


def throughput(raw, groups, passes, rows, data):
    res = {}
    print("## Throughput per pass\n")
    for r in rows:
        for g in groups:
            arms = [a for a in ARMS
                    if any((p, a, r) in data for p in g)]
            if BASE not in arms or len(arms) < 2:
                continue
            ps = [p for p in g if (p, BASE, r) in data]
            print(f"### {r} ({unit(r)}), passes {g[0][0]}\n")
            print("| pass | order | " + " | ".join(arms) + " | " +
                  " | ".join(f"{a}/{BASE}" for a in arms[1:]) + " |")
            print("|---|---|" + "---|" * (2 * len(arms) - 1))
            for p in ps:
                b = data[(p, BASE, r)]["metric"]
                ms = [data[(p, a, r)]["metric"] if (p, a, r) in data
                      else None for a in arms]
                print(f"| {p} | {' '.join(pass_order(raw, p))} | " +
                      " | ".join(fmt(m) for m in ms) + " | " +
                      " | ".join(fmt(m / b if m else None, 4)
                                 for m in ms[1:]) + " |")
            print()
    for r in rows:
        for x in OTHERS:
            ps = [p for p in passes
                  if (p, x, r) in data and (p, BASE, r) in data]
            if not ps:
                continue
            rs = [data[(p, x, r)]["metric"] / data[(p, BASE, r)]["metric"]
                  for p in ps]
            bv = [data[(p, BASE, r)]["metric"] for p in ps]
            spread = (max(bv) - min(bv)) / (2 * statistics.median(bv))
            g, pp = geo(rs), perm_p(rs)

            def ratio_of(key, x=x, ps=ps, r=r):
                return [data[(p, x, r)][key] / data[(p, BASE, r)][key]
                        for p in ps if data[(p, x, r)].get(key) and
                        data[(p, BASE, r)].get(key)]
            cr, p99 = ratio_of("cpu_gib"), ratio_of("p99")
            thr = max(0.03, spread)
            if len(rs) < 3:
                verdict = "fewer than 3 passes"
            elif g >= 1.03 and (pp <= 0.05 or min(rs) > 1 + thr):
                verdict = "higher"
            elif g <= 0.97 and (pp <= 0.05 or max(rs) < 1 - thr):
                verdict = "lower"
            else:
                verdict = "no difference shown"
            v = {"n": len(rs), "geo": g, "p": pp, "min": min(rs),
                 "max": max(rs), "spread": spread, "verdict": verdict,
                 "cpu_geo": geo(cr) if cr else None,
                 "cpu_p": perm_p(cr) if cr else None,
                 "p99_geo": geo(p99) if p99 else None,
                 "p99_p": perm_p(p99) if p99 else None}
            if v["p99_geo"] is None:
                v["lat"] = "n/a"
            elif v["p99_geo"] >= 1.05:
                v["lat"] = "worse"
            elif v["p99_geo"] <= 0.95:
                v["lat"] = "better"
            else:
                v["lat"] = "no difference shown"
            res[(r, x)] = v

    print("## Verdicts (arm / tpq16, same pass)\n")
    print("| row | arm | passes | geo ratio | min | max | p perm | "
          "spread | verdict | CPU-s/GiB geo | p | p99 geo | p | p99 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        for x in OTHERS:
            v = res.get((r, x))
            if not v:
                continue
            print(f"| {r} | {x} | {v['n']} | {v['geo']:.4f} | "
                  f"{v['min']:.4f} | {v['max']:.4f} | {v['p']:.3f} | "
                  f"{100 * v['spread']:.2f} % | {v['verdict']} | "
                  f"{fmt(v['cpu_geo'], 4)} | {fmt(v['cpu_p'], 3)} | "
                  f"{fmt(v['p99_geo'], 4)} | {fmt(v['p99_p'], 3)} | "
                  f"{v['lat'] if unit(r) == 'IOPS' else 'not judged'} |")
    print()
    short = sorted({v["n"] for v in res.values() if v["n"] < 6})
    if short:
        print(f"(Comparisons over {', '.join(map(str, short))} passes: "
              "below 6 the sign-flip p cannot reach 0.05, so only the "
              "every-pass condition can give a verdict there.)\n")
    return res


def means_table(passes, rows, data):
    print("## Per row and arm, means over the throughput passes\n")
    print("| row | arm | passes | metric | CPU-s/GiB | p99 us | p99.9 us | "
          "infl | " + " | ".join(k[7:] for k in DMU_TX) + " |")
    print("|---|---|---|---|---|---|---|---|" + "---|" * len(DMU_TX))
    for r in rows:
        for a in ARMS:
            vs = [data[(p, a, r)] for p in passes if (p, a, r) in data]
            if not vs:
                continue

            def mean(key, vs=vs):
                xs = [v[key] for v in vs if v.get(key) is not None]
                return statistics.mean(xs) if xs else None
            dt = [statistics.mean(v["dmu_tx"][k] for v in vs
                                  if "dmu_tx" in v) if any(
                "dmu_tx" in v for v in vs) else None for k in DMU_TX]
            infl = sorted({v["infl"] for v in vs if v.get("infl")})
            print(f"| {r} | {a} | {len(vs)} | {fmt(mean('metric'))} | "
                  f"{fmt(mean('cpu_gib'), 3)} | {fmt(mean('p99'))} | "
                  f"{fmt(mean('p999'))} | {','.join(infl) or 'n/a'} | " +
                  " | ".join(fmt(x, 0) for x in dt) + " |")
    print()

    print("## Write taskqs per row and arm (means over the throughput "
          "passes)\n")
    print("Tasks executed per second of the run (snapshot to snapshot, "
          "ramp included), each taskq's share of its family's tasks, "
          "sleeps and wakeups per task; the z_wr_int taskqs summed.\n")
    print("| row | arm | taskq | tasks/s | share of family % | "
          "sleeps/task | wakeups/task |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        for a in ARMS:
            vs = [data[(p, a, r)] for p in passes
                  if (p, a, r) in data and "tq" in data[(p, a, r)]]
            if not vs:
                continue
            span = sum(v["span"] for v in vs if v.get("span")) or None
            tot = collections.defaultdict(collections.Counter)
            for v in vs:
                for n, t in v["tq"].items():
                    tot[n].update(t)
            fam = collections.Counter()
            for n, t in tot.items():
                fam[family(n)] += t.get("tasks_executed", 0)
            nint = sum(1 for n in tot if family(n) == "z_wr_int")
            lbl = "z_wr_int (%d summed)" % nint
            for n in [x for x in tot if family(x) == "z_wr_int"]:
                tot[lbl].update(tot.pop(n))
            fam[lbl] = fam["z_wr_int"]
            for n in sorted(tot):
                if not n.startswith(("z_wr_iss", "z_wr_int")):
                    continue
                ex = tot[n].get("tasks_executed", 0)
                if ex <= 0:
                    continue
                print(f"| {r} | {a} | {n} | "
                      f"{fmt(ex / span if span else None, 0)} | "
                      f"{100.0 * ex / (fam[family(n)] or ex):.1f} | "
                      f"{tot[n].get('thread_sleeps', 0) / ex:.3f} | "
                      f"{tot[n].get('thread_wakeups', 0) / ex:.3f} |")
    print()


def layouts(logdir, raw):
    print("## Taskq layout per pass and arm (layout.txt)\n")
    print("| pass | arm | tpq | batch_pct | zio_taskq_write | spl bind "
          "| write issue taskqs | high-priority | write issue threads |")
    print("|---|---|---|---|---|---|---|---|---|")
    dirs = [("check", os.path.join(logdir, "check"))]
    for pre in ("W", "LA", "LB", "A", "B"):
        dirs += [(p, os.path.join(raw, p)) for p in passes_of(raw, pre)]
    for p, d in dirs:
        for a in ARMS:
            f = {}
            try:
                with open(os.path.join(d, a, "layout.txt")) as fh:
                    for ln in fh:
                        ln = ln.strip()
                        for k in ("zio_taskq_write_tpq",
                                  "zio_taskq_batch_pct", "zio_taskq_write",
                                  "spl_taskq_thread_bind"):
                            if ln.startswith(k + "="):
                                f[k] = ln.split("=", 1)[1]
                        for k in ("wr_iss taskqs", "wr_iss_h taskqs",
                                  "wr_iss threads"):
                            if ln.startswith(k):
                                f[k] = ln[len(k):].strip()
            except OSError:
                continue
            print(f"| {p} | {a} | {f.get('zio_taskq_write_tpq', '?')} | "
                  f"{f.get('zio_taskq_batch_pct', '?')} | "
                  f"{f.get('zio_taskq_write', '?')} | "
                  f"{f.get('spl_taskq_thread_bind', '?')} | "
                  f"{f.get('wr_iss taskqs', 'missing')} | "
                  f"{f.get('wr_iss_h taskqs', 'missing')} | "
                  f"{f.get('wr_iss threads', '')} |")
    print()


def locks(raw):
    """Lock pass tables; returns {(arm, row): figures}."""
    lp = passes_of(raw, "LA") + passes_of(raw, "LB")
    out = {}
    print("## Lock passes\n")
    if not lp:
        print("No lock pass.\n")
        return out
    print("Passes: " + "; ".join(f"{p} {' '.join(pass_order(raw, p))}"
                                 for p in lp) + "\n")
    rows = rows_in(raw, lp, ".agg.tsv")
    print("Means over the lock passes holding the row and arm, % of CPU "
          "time.  TQ = the three tq_lock classes; named = the share of TQ "
          "whose lock address the workers' thread names map to a taskq; "
          "the taskq columns are TQ by family; WI = z_wr_iss + "
          "z_wr_iss_h; top wr_iss = the share of z_wr_iss's TQ held by "
          "its busiest taskq.\n")
    print("| row | arm | passes | TQ | worker | dispatch | other "
          "tq_lock | wait-queue | wake-up | named % | z_wr_iss | "
          "z_wr_iss_h | WI | z_wr_int | other named | unmapped | "
          "top wr_iss % (taskq) | symbol check % (lowest) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
          "---|---|---|")
    pertq = {}
    perdc = {}
    for r in rows:
        for a in ARMS:
            fs = [os.path.join(raw, p, a, r + ".agg.tsv") for p in lp]
            ds = [load_agg(f) for f in fs if os.path.exists(f)]
            ds = [d for d in ds if d["span"]]
            if not ds:
                continue
            k = len(ds)
            acc = collections.defaultdict(float)
            fam = collections.defaultdict(float)
            tq = collections.defaultdict(float)
            dc = collections.defaultdict(float)
            named = tot = 0.0
            for d in ds:
                cpu_s = d["span"] * d["ncpu"]
                for (cl, lt), w in d["class"].items():
                    acc[cl] += 100.0 * w / cpu_s / k
                for (nm, cl, lt), w in d["tq"].items():
                    if cl not in TQ_CLASSES:
                        continue
                    x = 100.0 * w / cpu_s / k
                    tq[nm] += x
                    fam[family(nm)] += x
                    tot += x
                    if nm != "unmapped":
                        named += x
                for (nm, c, lt), w in d["tqd"].items():
                    dc[(family(nm), c)] += 100.0 * w / cpu_s / k
            tqs = sum(acc[c] for c in TQ_CLASSES)
            wr = {n: x for n, x in tq.items() if family(n) == "z_wr_iss"}
            wrt = sum(wr.values())
            wi = sum(fam.get(f, 0.0) for f in WI)
            topn, topx = (max(wr.items(), key=lambda kv: kv[1])
                          if wr else ("none", 0.0))
            other = sum(x for f, x in fam.items()
                        if f not in WI + ("z_wr_int", "unmapped"))
            syms = [d["sym"] for d in ds if d["sym"] is not None]
            out[(a, r)] = {"tq": tqs, "named": 100.0 * named / tot
                           if tot else None, "wi": wi, "wr_iss": wrt,
                           "top": topn, "top_share": 100.0 * topx / wrt
                           if wrt else None, "fam": dict(fam), "n": k,
                           "sym": min(syms) if syms else None}
            pertq[(r, a)] = tq
            perdc[(r, a)] = dc
            print(f"| {r} | {a} | {k} | {tqs:.3f} | {acc[TQ_CLASSES[0]]:.3f}"
                  f" | {acc[TQ_CLASSES[1]]:.3f} | {acc[TQ_CLASSES[2]]:.3f} | "
                  f"{acc[WAITQ]:.3f} | {acc[WAKE]:.3f} | "
                  f"{fmt(out[(a, r)]['named'])} | {wrt:.3f} | "
                  f"{fam.get('z_wr_iss_h', 0.0):.3f} | {wi:.3f} | "
                  f"{fam.get('z_wr_int', 0.0):.3f} | {other:.3f} | "
                  f"{fam.get('unmapped', 0.0):.3f} | "
                  f"{fmt(out[(a, r)]['top_share'])} ({topn}) | "
                  f"{fmt(out[(a, r)]['sym'])} |")
    print()

    def by_row_arm(kv):
        return (row_key(kv[0][0]), ARMS.index(kv[0][1]))

    print("### TQ by taskq (top 6 per row and arm, % of CPU time)\n")
    print("| row | arm | taskq | TQ % |\n|---|---|---|---|")
    for (r, a), tq in sorted(pertq.items(), key=by_row_arm):
        for nm, x in sorted(tq.items(), key=lambda kv: -kv[1])[:6]:
            print(f"| {r} | {a} | {nm} | {x:.3f} |")
    print()

    print("### Dispatch callers (top 6 per row and arm, by taskq family, "
          "% of CPU time)\n")
    print("| row | arm | taskq family | dispatch caller | % |\n"
          "|---|---|---|---|---|")
    for (r, a), dc in sorted(perdc.items(), key=by_row_arm):
        for (fm, c), x in sorted(dc.items(), key=lambda kv: -kv[1])[:6]:
            print(f"| {r} | {a} | {fm} | {c} | {x:.3f} |")
    print()

    print("### Capture heads (begin/end without a match, event lines not "
          "parsed, addresses named, conflicts, symbol check)\n")
    print("| pass | arm | row | end without begin | begin without end | "
          "not parsed | named addresses | conflicts | symbol check % |\n"
          "|---|---|---|---|---|---|---|---|---|")
    for p in lp:
        for a in ARMS:
            for r in rows:
                f = os.path.join(raw, p, a, r + ".agg.tsv")
                if not os.path.exists(f):
                    continue
                d = load_agg(f)
                h = d["head"]
                mp = d["map"] or (0, 0, 0.0, 0.0)
                print(f"| {p} | {a} | {r} | "
                      f"{h[2] if len(h) > 2 else 'n/a'} | "
                      f"{h[3] if len(h) > 3 else 'n/a'} | "
                      f"{h[4] if len(h) > 4 else 'n/a'} | {mp[0]} | "
                      f"{mp[1]} | {fmt(d['sym'])} |")
    print()
    return out


def decide(res, lk, rows, raw):
    print("## Decision rules\n")
    print("| rule | row | figures | result |")
    print("|---|---|---|---|")

    def rule(name, row, fig, ok):
        print(f"| {name} | {row} | {fig} | " + ("not evaluated" if ok is None
              else ("holds" if ok else "fails")) + " |")
        return ok
    void = set()
    for p in passes_of(raw, "LA") + passes_of(raw, "LB"):
        for a in ARMS:
            f = os.path.join(raw, p, a, "s32.agg.tsv")
            if not os.path.exists(f):
                continue
            sy = load_agg(f)["sym"]
            ok = None if sy is None else sy >= 80.0
            rule("S", f"s32 {a} ({p})", f"taskq_thread {fmt(sy)} % of the "
                 "spinlock wait directly under kthread, against 80 %", ok)
            if not ok:
                void.add(a)
    b = lk.get((BASE, "s32"))
    if b:
        rule("Q0", "s32", f"tpq16 TQ {b['tq']:.3f} % against 10 %",
             b["tq"] >= 10.0)
        rule("Q1", "s32", f"tpq16 named {fmt(b['named'])} % of TQ against "
             "90 %", None if b["named"] is None else b["named"] >= 90.0)
        fams = sorted(b["fam"].items(), key=lambda kv: -kv[1])[:3]
        share = 100.0 * b["wi"] / b["tq"] if b["tq"] else None
        rule("Q2", "s32", f"tpq16 WI {b['wi']:.3f} % = {fmt(share)} % of "
             "TQ against 50 % (top families: " +
             ", ".join(f"{f} {x:.3f} %" for f, x in fams) + ")",
             None if share is None else share >= 50.0)
    else:
        for q in ("Q0", "Q1", "Q2"):
            rule(q, "s32", "no lock data", None)
    for x in OTHERS:
        t = lk.get((x, "s32"))
        if x in void:
            rule("Q3", f"s32 {x}", "void: symbol check failed", None)
        elif b and t:
            rule("Q3", f"s32 {x}", f"WI {t['wi']:.3f} % / tpq16 "
                 f"{b['wi']:.3f} % against 0.5; TQ {t['tq']:.3f} / "
                 f"{b['tq']:.3f} %; top wr_iss taskq {t['top']} "
                 f"{fmt(t['top_share'])} % of z_wr_iss",
                 t["wi"] <= 0.5 * b["wi"])
        elif t or any(r[1] == x for r in res):
            rule("Q3", f"s32 {x}", "no lock data", None)
    for r in rows:
        if r == "s32":
            continue
        bb = lk.get((BASE, r))
        for x in OTHERS:
            t = lk.get((x, r))
            if bb and t:
                print(f"| (Q3 listed) | {r} {x} | WI {t['wi']:.3f} / "
                      f"{bb['wi']:.3f} %; TQ {t['tq']:.3f} / "
                      f"{bb['tq']:.3f} % | not judged |")
    keep = []
    for x in OTHERS:
        rr = [r for r in rows if (r, x) in res]
        if not rr:
            continue
        lowest = min(rr, key=lambda r: res[(r, x)]["geo"])
        lows = [r for r in rr if res[(r, x)]["verdict"] == "lower"]
        ok = all(res[(r, x)]["geo"] >= 0.97 for r in rr) and not lows
        rule("N", x, f"rows {', '.join(rr)}; lowest geo "
             f"{res[(lowest, x)]['geo']:.4f} ({lowest}); 'lower' on "
             f"{', '.join(lows) or 'none'}", ok)
        if ok and len(rr) == 4 and \
                res.get(("s32", x), {}).get("verdict") == "higher":
            keep.append(x + (" (wi1 higher too)" if res.get(("wi1", x), {})
                             .get("verdict") == "higher" else ""))
    if void:
        print(f"\n(Lock figures void for: {', '.join(sorted(void))}.)")
    print()
    lines = []
    for x in OTHERS:
        if not any((r, x) in res for r in rows):
            continue
        g = [r for r in rows if res.get((r, x), {}).get("verdict") ==
             "higher"]
        c = [r for r in rows if res.get((r, x), {}).get("verdict") ==
             "lower"]
        if g and not c:
            d = f"gain on {', '.join(g)}, no cost shown"
        elif g and c:
            d = f"trade-off: gain on {', '.join(g)}, cost on {', '.join(c)}"
        elif c:
            d = f"cost only, on {', '.join(c)}"
        else:
            d = "no effect shown"
        rs = ", ".join(r for r in rows if (r, x) in res)
        lines.append(f"**{x}: {d}** (rows {rs})")
    print("Decision: " + "; ".join(lines) + ".\n")
    if keep:
        print("**Keeps s32's gain with no loss on any of the four rows: "
              f"{'; '.join(keep)}.**\n")
    else:
        print("**No arm measured on the four rows keeps s32's gain with no "
              "loss on any row.**\n")


def noise(raw, groups, rows, data):
    print("## Noise\n")
    print("| pass | highest steal % | load1 range | rows with steal > 1 % |")
    print("|---|---|---|---|")
    for g in groups:
        for p in g:
            vs = [(a, r, data[(p, a, r)]) for a in ARMS for r in rows
                  if (p, a, r) in data]
            st = [v["steal"] for _, _, v in vs if v["steal"] is not None]
            ld = [v["load1"] for _, _, v in vs if v["load1"] is not None]
            hi = [f"{a}/{r} {v['steal']:.2f}" for a, r, v in vs
                  if v["steal"] is not None and v["steal"] > 1.0]
            print(f"| {p} | {fmt(max(st) if st else None, 2)} | "
                  f"{fmt(min(ld) if ld else None, 2)}-"
                  f"{fmt(max(ld) if ld else None, 2)} | "
                  f"{', '.join(hi) or 'none'} |")
    print()
    print("Arm position: geometric mean of an arm's metric over tpq16's "
          "in the same pass, by the position the arm ran in (1 = "
          "first).\n")
    npos = max((len(pass_order(raw, p)) for g in groups for p in g),
               default=0)
    print("| row | arm | " + " | ".join(f"position {i + 1}"
                                         for i in range(npos)) + " |")
    print("|---|---|" + "---|" * npos)
    for r in rows:
        for x in OTHERS:
            cols = []
            for pos in range(npos):
                xs = [data[(p, x, r)]["metric"] /
                      data[(p, BASE, r)]["metric"]
                      for g in groups for p in g
                      if len(pass_order(raw, p)) > pos and
                      pass_order(raw, p)[pos] == x and
                      (p, x, r) in data and (p, BASE, r) in data]
                cols.append(f"{geo(xs):.4f} ({len(xs)})" if xs else "")
            if any(cols):
                print(f"| {r} | {x} | " + " | ".join(cols) + " |")
    print()


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: tql5-report.py LOGDIR")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    groups, passes, rows, data = collect(raw)
    print("# TASK-1130-TQL5 summary\n")
    print(f"Throughput passes: {' '.join(passes) or 'none'}; order per "
          "pass: " + "; ".join(f"{p} {' '.join(pass_order(raw, p))}"
                               for p in passes))
    print()
    res = throughput(raw, groups, passes, rows, data)
    means_table(passes, rows, data)
    layouts(logdir, raw)
    lk = locks(raw)
    decide(res, lk, rows, raw)
    noise(raw, groups, rows, data)


if __name__ == "__main__":
    main()
