#!/usr/bin/env python3
"""TASK-1205-TQL6 report: the default of zio_taskq_write_tpq on upstream
master at nine CPU counts, from the raw data of tql6-bench.sh.  An arm is
a value of zio_taskq_write_tpq ("tpqV") at a point n (n online CPUs of one
40 vCPU VM); tpq16, master's default, is the baseline of every point.

    tql6-report.py LOGDIR      the summary, on stdout
    tql6-report.py --plan      the arms of each point and the proof that
                               they cover every candidate's layout once
                               (no data needed)

LOGDIR holds raw/ and check/.  The throughput passes are raw/P<k>, each
with order.txt (one line per point visited: n, then its arms in the order
they ran) and raw/P<k>/n<N>/<arm>/<row>.* ; the warm-up raw/W1 is not
reported.  The rules are those of TASK-1205-TQL6, written before the run:

- per point n, row and non-baseline arm X, over the passes that hold X and
  tpq16 at n: ratio = X / tpq16 of the row's metric (IOPS for sJ, MiB/s for
  wiJ and wi1) in that pass; the geometric mean of the ratios and the exact
  sign-flip permutation p (two-sided) of their logarithms;
- spread = (max - min) / (2 x median) of tpq16's metric over the same
  passes;
- verdict, over at least 3 passes: "higher" if geo >= 1.03 and (p <= 0.05
  or every ratio above 1 + max(0.03, spread)); "lower" if geo <= 0.97 and
  (p <= 0.05 or every ratio below 1 - max(0.03, spread)); otherwise "no
  difference shown";
- p99 latency (sJ rows) and CPU-seconds per GiB: listed as ratios, not
  part of the decision;
- the best layout of a point and row: the arm with the highest geometric
  mean (tpq16 is 1.0);
- the decision table: for each candidate default tpq in {32, 24, 16, 12, 8,
  6, 4}, spa_taskqs_init()'s formula gives its layout at each n, and that
  layout is the layout of exactly one arm of the point (`--plan` proves
  it), so the candidate's ratio at (n, row) is that arm's geometric mean
  (1.0 where the arm is tpq16).  Per row (sJ, wiJ, wi1) the geometric mean
  over the points, and the worst (n, row) ratio.  N holds for a candidate
  if at no (n, row) its arm has a "lower" verdict and every ratio is >=
  0.97;
- the closing line: the candidates that hold N, ranked by the geometric
  mean of their sJ ratios over all the points; and plainly whether 8 holds
  N.
"""

import itertools
import json
import math
import os
import re
import statistics
import sys
import time

BASE = "tpq16"
POINTS = (8, 12, 16, 20, 24, 28, 32, 36, 40)
ARMS = {8: ("tpq16", "tpq3"), 12: ("tpq16", "tpq3"),
        16: ("tpq16", "tpq6", "tpq3"), 20: ("tpq16", "tpq8", "tpq4"),
        24: ("tpq16", "tpq8", "tpq4"), 28: ("tpq16", "tpq8", "tpq4"),
        32: ("tpq16", "tpq8", "tpq6"), 36: ("tpq16", "tpq8", "tpq6"),
        40: ("tpq16", "tpq32", "tpq8")}
PLAN_CANDS = (32, 24, 16, 12, 8, 6, 4, 3, 2, 1)
CANDS = (32, 24, 16, 12, 8, 6, 4)
KINDS = ("s", "wi", "wi1")
KIND_NAME = {"s": "sJ", "wi": "wiJ", "wi1": "wi1"}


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


def layout(n, tpq):
    c, t = formula(n, tpq)
    return f"{c}x{t}"


def arm_tpq(arm):
    return int(arm[3:])


def arm_for(n, tpq):
    """The arm of point n whose layout is the one tpq gives, or None."""
    hit = [a for a in ARMS[n] if layout(n, arm_tpq(a)) == layout(n, tpq)]
    return hit[0] if len(hit) == 1 else None


def plan(out=print):
    """Print the plan table and the coverage proof; True if it holds."""
    out("| n | arm | layout | candidates giving it |")
    out("|---|---|---|---|")
    bad = []
    total = 0
    for n in POINTS:
        for a in ARMS[n]:
            total += 1
            lay = layout(n, arm_tpq(a))
            cs = [str(c) for c in PLAN_CANDS if layout(n, c) == lay]
            out(f"| {n} | {a} | {lay} | {' '.join(cs)} |")
    out("")
    for n in POINTS:
        lays = [layout(n, arm_tpq(a)) for a in ARMS[n]]
        for c in PLAN_CANDS:
            k = lays.count(layout(n, c))
            if k != 1:
                bad.append(f"n={n}: candidate tpq{c} (layout "
                           f"{layout(n, c)}) is covered by {k} arms")
        for a, b in itertools.combinations(ARMS[n], 2):
            if layout(n, arm_tpq(a)) == layout(n, arm_tpq(b)):
                bad.append(f"n={n}: {a} and {b} share a layout")
        for a in ARMS[n]:
            if layout(n, arm_tpq(a)) not in {layout(n, c)
                                             for c in PLAN_CANDS}:
                bad.append(f"n={n}: {a} gives a layout no candidate gives")
        if BASE not in ARMS[n]:
            bad.append(f"n={n}: no {BASE} baseline")
    for b in bad:
        out("FAIL " + b)
    if bad:
        out(f"PLAN FAILS: {len(bad)} problems")
        return False
    out(f"PLAN OK: {total} arm-points over {len(POINTS)} points; "
        "candidates {" + " ".join(map(str, PLAN_CANDS)) + "}: every "
        "distinct layout of every point is covered by exactly one arm, no "
        "two arms of a point share a layout, no arm is useless")
    return True


def kind_of(row):
    if row == "wi1":
        return "wi1"
    return "wi" if row.startswith("wi") else "s"


def row_name(n, kind):
    return {"s": f"s{n}", "wi": f"wi{n}", "wi1": "wi1"}[kind]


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
                    s0 = load_snap(os.path.join(ad, r + ".snap0"))
                    s1 = load_snap(os.path.join(ad, r + ".snap1"))
                    v = dict(fio)
                    v["metric"] = fio["iops"] if kind == "s" else \
                        fio["bw"] / 2**20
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
                    "p99_geo": geo(p99) if p99 else None}
    return res


def table_verdicts(res):
    print("## 1. Verdicts per point, row and arm (arm / tpq16, same pass)\n")
    print("| n | row | arm | layout | passes | geo ratio | min | max | "
          "p perm | spread | verdict | CPU-s/GiB ratio | p99 ratio |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for n in POINTS:
        for kind in KINDS:
            for x in ARMS[n]:
                v = res.get((n, kind, x))
                if not v:
                    continue
                print(f"| {n} | {row_name(n, kind)} | {x} | "
                      f"{layout(n, arm_tpq(x))} | {v['n']} | "
                      f"{v['geo']:.4f} | {v['min']:.4f} | {v['max']:.4f} | "
                      f"{v['p']:.3f} | {100 * v['spread']:.2f} % | "
                      f"{v['verdict']} | {fmt(v['cpu_geo'], 4)} | "
                      f"{fmt(v['p99_geo'], 4) if kind == 's' else '-'} |")
    print()
    short = sorted({v["n"] for v in res.values() if v["n"] < 6})
    if short:
        print(f"(Comparisons over {', '.join(map(str, short))} passes: "
              "below 6 the sign-flip p cannot reach 0.05, so only the "
              "every-pass condition can give a verdict there.)\n")


def table_best(res):
    print("## 2. Best layout per point and row\n")
    print("Highest geometric mean against tpq16 (tpq16 itself is 1.0); "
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
                  f"{layout(n, arm_tpq(best))} | {gs[best]:.4f} | {ver} | "
                  f"{allg} |")
    print()


def cell(res, n, kind, c):
    """(ratio, verdict) of candidate c at (n, kind): the covering arm's
    geometric mean, 1.0 on tpq16's layout; None when not measured."""
    a = arm_for(n, c)
    if a is None:
        return None, "uncovered"
    if a == BASE:
        return 1.0, "baseline"
    v = res.get((n, kind, a))
    if not v:
        return None, "not measured"
    return v["geo"], v["verdict"]


def decision(res):
    print("## 3. Decision table: each candidate default of "
          "zio_taskq_write_tpq\n")
    print("Layouts from spa_taskqs_init()'s formula (COUNTxTHREADS, the "
          "arm that measures it).\n")
    print("| tpq | " + " | ".join(f"n{n}" for n in POINTS) + " |")
    print("|---|" + "---|" * len(POINTS))
    for c in CANDS:
        print(f"| {c} | " + " | ".join(
            f"{layout(n, c)} ({arm_for(n, c)})" for n in POINTS) + " |")
    print()
    summ = {}
    for kind in KINDS:
        print(f"Ratios against tpq16, row {KIND_NAME[kind]} "
              "(H = higher, L = lower verdict, - = tpq16's layout):\n")
        print("| tpq | " + " | ".join(f"n{n}" for n in POINTS) + " |")
        print("|---|" + "---|" * len(POINTS))
        for c in CANDS:
            cs = []
            for n in POINTS:
                g, ver = cell(res, n, kind, c)
                if g is None:
                    cs.append("n/a")
                    continue
                tag = {"higher": " H", "lower": " L",
                       "baseline": " -"}.get(ver, "")
                cs.append(f"{g:.4f}{tag}")
                summ.setdefault(c, {}).setdefault(kind, []).append(
                    (n, g, ver))
            print(f"| {c} | " + " | ".join(cs) + " |")
        print()
    print("| tpq | geo sJ | geo wiJ | geo wi1 | worst (n, row) ratio | "
          "'lower' verdicts | ratios < 0.97 | missing cells | N |")
    print("|---|---|---|---|---|---|---|---|---|")
    holds = []
    n_of = {}
    for c in CANDS:
        gm = {}
        cells = [(n, k, g, v) for k in KINDS
                 for (n, g, v) in summ.get(c, {}).get(k, [])]
        for k in KINDS:
            xs = [g for (_, g, _) in summ.get(c, {}).get(k, [])]
            gm[k] = geo(xs) if xs else None
        missing = len(POINTS) * len(KINDS) - len(cells)
        worst = min(cells, key=lambda t: t[2]) if cells else None
        lows = [f"{row_name(n, k)}" for (n, k, g, v) in cells
                if v == "lower"]
        below = [f"{row_name(n, k)} {g:.4f}" for (n, k, g, v) in cells
                 if g < 0.97]
        ok = not lows and not below
        if missing:
            nstate = f"incomplete ({'holds' if ok else 'fails'} on the rest)"
        else:
            nstate = "holds" if ok else "fails"
        n_of[c] = nstate
        if ok and not missing:
            holds.append(c)
        print(f"| {c} | {fmt(gm['s'], 4)} | {fmt(gm['wi'], 4)} | "
              f"{fmt(gm['wi1'], 4)} | " +
              (f"{worst[2]:.4f} ({row_name(worst[0], worst[1])})"
               if worst else "n/a") +
              f" | {', '.join(lows) or 'none'} | "
              f"{', '.join(below) or 'none'} | {missing} | {nstate} |")
    print()
    sg = {}
    for c in holds:
        sg[c] = geo([g for (_, g, _) in summ[c]["s"]])
    ranked = sorted(holds, key=lambda c: -sg[c])
    closing = []
    if ranked:
        closing.append("**Candidates that hold N (no 'lower' verdict at any "
              "(n, row), every ratio >= 0.97), ranked by the geometric "
              "mean of their sJ ratios over all points: " +
              "; ".join(f"tpq{c} (" + ("baseline, " if c == 16 else "") +
                      f"{sg[c]:.4f})" for c in ranked) + ".**")
    else:
        closing.append("**No candidate holds N.**")
    if 8 in holds:
        closing.append("**tpq8 holds N.**")
    else:
        why = []
        cells = [(n, k, g, v) for k in KINDS
                 for (n, g, v) in summ.get(8, {}).get(k, [])]
        for (n, k, g, v) in cells:
            if v == "lower" or g < 0.97:
                why.append(f"{row_name(n, k)} {g:.4f} ({v})")
        miss = len(POINTS) * len(KINDS) - len(cells)
        extra = f"; {miss} cells not measured" if miss else ""
        closing.append("**tpq8 does not hold N: " + (
            ", ".join(why) or "no cell below 0.97 or 'lower'") +
            extra + ".**")
    return closing


def layouts_table(raw, passes):
    print("## Taskq layout per point and arm (layout.txt)\n")
    print("The write issue taskqs the imported pool had, against "
          "spa_taskqs_init()'s formula; the driver stops on a mismatch, "
          "so a mismatch here is a bug.\n")
    print("| n | arm | formula | observed (every pass) | CPU set | ok |")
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
            ok = obs == {layout(n, arm_tpq(a))}
            print(f"| {n} | {a} | {layout(n, arm_tpq(a))} | "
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
          "tpq16\n")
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
    print("Arm position: geometric mean of an arm's metric over tpq16's in "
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
    print("Baseline position: tpq16's metric (geometric mean over the "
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


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--plan":
        sys.exit(0 if plan() else 1)
    if len(sys.argv) != 2:
        sys.exit("usage: tql6-report.py LOGDIR | --plan")
    logdir = sys.argv[1]
    raw = os.path.join(logdir, "raw")
    passes, data = collect(raw)
    print("# TASK-1205-TQL6 summary\n")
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
    per_pass(raw, passes, data)
    print("## Closing line\n")
    print("\n\n".join(closing) + "\n")


if __name__ == "__main__":
    main()
