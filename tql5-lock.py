#!/usr/bin/env python3
"""TASK-1130-TQL5 lock contention tables, from lock:contention_begin and
lock:contention_end samples with kernel call chains.

    perf script -i DATA --kallsyms=FILE \
        -F comm,tid,cpu,time,event,trace,ip,sym,symoff |
        tql5-lock.py agg NCPU OUT.md OUT.tsv

agg pairs each contention_begin with the contention_end of the same
thread and lock address (a second begin before the end, as a mutex gives
when its optimistic spin turns into a sleep, continues the first) and
charges the wait, as TASK-1120-TQL2's tql2-lock.py did, to:

- the taker: the first frame of the call chain that is not a lock or
  scheduler function, i.e. the function that called the lock primitive;
- a class, from the taker and the two frames above it (CLASS_ORDER,
  TQL2's classes unchanged).

New here, the taskq of each wait in the four taskq classes (the three
tq_lock classes and the taskq wait-queue lock).  A taskq's worker
threads carry its name (spl_kthread_create(taskq_thread, tqt, "%s",
tq->tq_name), cut to 15 characters), and taskq_thread() takes only its
own taskq's tq_lock and wait-queue locks.  So the lock address of every
wait whose taker is taskq_thread, or a wait-queue function that
taskq_thread called, is named after the waiting thread; every other wait
in those classes on that address (dispatchers included) takes that name.
An address no worker waited on in the capture stays "unmapped".  Lock
addresses change with each module load, so the map is per capture.  For
the waits taken in taskq_dispatch*, the dispatch caller is the first
frame above taskq_dispatch*, spa_taskq_dispatch and zio_taskq_dispatch*.

New in TASK-1130-TQL5, a check of the frame names: a function called
directly by kthread is a thread's main function, and taskq_thread is the
one that takes tq_lock there.  So of the spinlock wait whose taker is
called directly by kthread, taskq_thread's share is printed; TASK-1129-
TQL4's misnamed tql captures gave that wait to functions such as
param_set_taskq_kick instead.
"""

import collections
import re
import sys

HDR = re.compile(
    r"^\s*(?P<comm>.*?)\s+(?P<tid>\d+)\s+\[(?P<cpu>\d+)\]\s+"
    r"(?P<time>\d+\.\d+):\s+lock:contention_(?P<ev>begin|end):\s+"
    r"(?P<addr>0x[0-9a-f]+)\s+\((?P<rest>[^)]*)\)")
FRAME = re.compile(r"^\s+([0-9a-f]+)\s+(\S+)")
MAXFRAMES = 16

# Lock primitives and scheduler functions (perf's "lock functions" are
# the kernel's lock and sched text sections; these are their members
# that appear in contention call chains).
LOCKFN = re.compile(
    r"^(native_queued_spin_lock_slowpath|__pv_queued_spin_lock_slowpath"
    r"|queued_spin_lock_slowpath|pv_queued_spin_lock_slowpath"
    r"|_raw_(spin|read|write)_(try)?lock\w*|queued_(read|write)_lock_slowpath"
    r"|__mutex_lock\w*|mutex_lock\w*|__mutex_unlock_slowpath|mutex_unlock"
    r"|__ww_mutex_lock\w*|ww_mutex_lock\w*|mutex_spin_on_owner|osq_lock"
    r"|rwsem_down_(read|write)_slowpath|rwsem_optimistic_spin"
    r"|down_(read|write)\w*|__down_(read|write)\w*|down|__down\w*"
    r"|__percpu_down_\w+|percpu_down_\w+|percpu_rwsem_\w+"
    r"|rt_mutex\w*|__rt_mutex\w*|rtlock_\w+|rt_spin_lock\w*"
    r"|schedule|__schedule|schedule_preempt_disabled|io_schedule\w*"
    r"|schedule_timeout\w*|preempt_schedule\w*|__cond_resched"
    r"|wait_for_completion\w*)$")
WQFN = re.compile(
    r"^(__wake_up\w*|add_wait_queue\w*|remove_wait_queue|prepare_to_wait"
    r"\w*|finish_wait|init_wait_entry|__wake_up_common\w*)$")
WAKEFN = re.compile(r"^(try_to_wake_up|ttwu_\w+|wake_up_\w+|"
                    r"autoremove_wake_function|default_wake_function)$")
TQFN = re.compile(r"^(taskq_\w+|task_\w+)$")
DISPFN = re.compile(r"^(taskq_dispatch\w*|spa_taskq_dispatch"
                    r"|zio_taskq_dispatch\w*)$")

CLASS_ORDER = (
    "tq_lock: worker (taskq_thread)",
    "tq_lock: dispatch (taskq_dispatch*)",
    "tq_lock: other taskq_*/task_*",
    "taskq wait-queue lock (__wake_up etc. from taskq_*)",
    "taskq wake-up, scheduler locks (from taskq_*)",
    "tx_sync_lock: re-acquired after a txg wait (cv_wait_common)",
    "tx_sync_lock: entered (txg_wait_*, txg_kick, txg threads)",
    "tx_cpu locks: txg_hold_open",
    "tx_cpu locks: txg_rele_to_*",
    "tx_cpu locks: txg_quiesce",
    "dn_mtx: re-acquired after dn_notxholds wait (dmu_tx_wait)",
    "dmu_tx_* taker (dn_mtx, dp_lock, m_lock of a kmutex)",
    "zil itxg_lock (zil_itx_assign)",
    "other",
)
WORKER, DISPATCH, TQOTHER, WAITQ = CLASS_ORDER[0:4]
TQ_CLASSES = CLASS_ORDER[0:4]


def base(sym):
    """Function name without +offset and without .part.N-like suffixes."""
    s = sym.split("+", 1)[0]
    return s.split(".", 1)[0]


def lock_type(flags):
    f = set(flags.replace("flags=", "").split("|")) - {""}
    if "MUTEX" in f:
        return "mutex"
    if "PERCPU" in f:
        return "percpu-rwsem"
    if "RT" in f:
        return "rtmutex"
    if "SPIN" in f:
        if "READ" in f or "WRITE" in f:
            return "rwlock"
        return "spinlock"
    if "READ" in f or "WRITE" in f:
        return "rwsem"
    return "+".join(sorted(f)) or "unknown"


def taker_index(frames):
    for i, (_, sym) in enumerate(frames):
        if not LOCKFN.match(base(sym)):
            return i
    return None


def classify(ltype, frames, ti):
    if ti is None:
        return "other"
    names = [base(s) for _, s in frames[ti:ti + 4]] + ["", "", "", ""]
    t, p, g = names[0], names[1], names[2]
    if ltype == "spinlock":
        if t == "taskq_thread":
            return CLASS_ORDER[0]
        if t.startswith("taskq_dispatch"):
            return CLASS_ORDER[1]
        if TQFN.match(t):
            return CLASS_ORDER[2]
        if WQFN.match(t) and (TQFN.match(p) or TQFN.match(g)):
            return CLASS_ORDER[3]
        if WAKEFN.match(t) or WQFN.match(t):
            if any(TQFN.match(x) for x in names[1:4]):
                return CLASS_ORDER[4]
    if ltype == "mutex":
        if t == "cv_wait_common" and p.startswith("txg_wait"):
            return CLASS_ORDER[5]
        if t.startswith("txg_wait") or t in ("txg_kick", "txg_sync_thread",
                                             "txg_quiesce_thread",
                                             "txg_delay"):
            return CLASS_ORDER[6]
        if t == "txg_hold_open":
            return CLASS_ORDER[7]
        if t.startswith("txg_rele_to"):
            return CLASS_ORDER[8]
        if t == "txg_quiesce" or (t == "cv_wait_common" and
                                  p == "txg_quiesce"):
            return CLASS_ORDER[9]
        if t == "cv_wait_common" and p == "dmu_tx_wait":
            return CLASS_ORDER[10]
        if t == "zil_itx_assign":
            return CLASS_ORDER[12]
    if t.startswith("dmu_tx_"):
        return CLASS_ORDER[11]
    return "other"


def worker_side(cl, frames, ti):
    """True if the wait is a worker's in taskq_thread() itself: its lock
    is its own taskq's."""
    if cl == WORKER:
        return True
    if cl == WAITQ and ti + 1 < len(frames):
        return base(frames[ti + 1][1]) == "taskq_thread"
    return False


def dispatch_caller(frames, ti):
    """The first frame above taskq_dispatch* and its ZFS wrappers, if
    the taker or one of the two frames above it is taskq_dispatch*."""
    k = None
    for i in range(ti, min(ti + 3, len(frames))):
        if base(frames[i][1]).startswith("taskq_dispatch"):
            k = i
            break
    if k is None:
        return None
    j = k + 1
    while j < len(frames) and DISPFN.match(base(frames[j][1])):
        j += 1
    return base(frames[j][1]) if j < len(frames) else "?"


def family(name):
    """z_wr_iss_3 -> z_wr_iss: the taskqs one zio_taskqs entry makes."""
    return re.sub(r"_\d+$", "", name)


class Stat:
    __slots__ = ("n", "tot", "mx")

    def __init__(self):
        self.n = 0
        self.tot = 0.0
        self.mx = 0.0

    def add(self, w):
        self.n += 1
        self.tot += w
        if w > self.mx:
            self.mx = w

    def merge(self, o):
        self.n += o.n
        self.tot += o.tot
        if o.mx > self.mx:
            self.mx = o.mx


def parse(stream, bad):
    """Yield (ev, comm, tid, addr, time, rest, frames) per sample.  Only
    a contention_begin keeps its call chain (an end's is not used); bad
    counts event lines that do not parse."""
    cur = None
    frames = []
    keep = False
    for ln in stream:
        if "lock:contention_" in ln:
            if cur:
                yield cur + (frames,)
            m = HDR.match(ln)
            if not m:
                bad[0] += 1
                cur = None
                keep = False
                continue
            ev = m.group("ev")
            cur = (ev, m.group("comm"), int(m.group("tid")),
                   m.group("addr"), float(m.group("time")), m.group("rest"))
            frames = []
            keep = ev == "begin"
            continue
        if keep and len(frames) < MAXFRAMES:
            f = FRAME.match(ln)
            if f:
                frames.append((f.group(1), f.group(2)))
    if cur:
        yield cur + (frames,)


def agg(ncpu, out_md, out_tsv):
    pending = {}
    nb = ne = unmatched_end = cont = 0
    bad = [0]
    t0 = t1 = None
    by_class = collections.defaultdict(Stat)
    by_taker = collections.defaultdict(Stat)
    by_addr = collections.defaultdict(Stat)       # (addr, class, type)
    by_addr_disp = collections.defaultdict(Stat)  # (addr, caller, type)
    addr_comm = collections.defaultdict(collections.Counter)
    kt_by = collections.defaultdict(float)
    stacks = {}
    for ev, comm, tid, addr, t, rest, frames in parse(sys.stdin, bad):
        t0 = t if t0 is None else t0
        t1 = t
        key = (tid, addr)
        if ev == "begin":
            nb += 1
            if key in pending:
                cont += 1
                continue
            pending[key] = (t, rest, frames, comm)
            continue
        ne += 1
        b = pending.pop(key, None)
        if b is None:
            unmatched_end += 1
            continue
        w = t - b[0]
        ltype = lock_type(b[1])
        fr = b[2]
        ti = taker_index(fr)
        cl = classify(ltype, fr, ti)
        tk = tuple(s for _, s in fr[ti:ti + 3]) if ti is not None else ("?",)
        by_class[(cl, ltype)].add(w)
        if ltype == "spinlock" and ti is not None and ti + 1 < len(fr) and \
                base(fr[ti + 1][1]) == "kthread":
            kt_by[base(fr[ti][1])] += w
        k2 = (ltype,) + tk + (cl,)
        by_taker[k2].add(w)
        if k2 not in stacks:
            stacks[k2] = [s for _, s in fr[:16]]
        if cl in TQ_CLASSES:
            by_addr[(addr, cl, ltype)].add(w)
            if worker_side(cl, fr, ti):
                addr_comm[addr][b[3].strip()] += 1
            dc = dispatch_caller(fr, ti)
            if dc is not None:
                by_addr_disp[(addr, dc, ltype)].add(w)

    names = {}
    conflicts = 0
    for addr, cnt in addr_comm.items():
        names[addr] = cnt.most_common(1)[0][0]
        if len(cnt) > 1:
            conflicts += 1
    by_tq = collections.defaultdict(Stat)
    tq_tot = mapped = 0.0
    addr_tot = collections.defaultdict(float)
    for (addr, cl, lt), s in by_addr.items():
        by_tq[(names.get(addr, "unmapped"), cl, lt)].merge(s)
        addr_tot[addr] += s.tot
        if cl != WAITQ:
            tq_tot += s.tot
            if addr in names:
                mapped += s.tot
    by_disp = collections.defaultdict(Stat)
    for (addr, dc, lt), s in by_addr_disp.items():
        by_disp[(names.get(addr, "unmapped"), dc, lt)].merge(s)

    span = (t1 - t0) if t0 is not None and t1 is not None else 0.0
    cpu_s = span * ncpu if span > 0 else 1.0
    kt_tot = sum(kt_by.values())
    kt_tq = kt_by.get("taskq_thread", 0.0)
    with open(out_md, "w") as f:
        f.write(f"capture {span:.2f} s, {ncpu} CPUs; contention_begin "
                f"{nb} (continued {cont}), contention_end {ne}, "
                f"end without begin {unmatched_end}, begin without end "
                f"{len(pending)}, event lines not parsed {bad[0]}; taskq "
                f"map: {len(names)} addresses named, {conflicts} named by "
                f"more than one thread name, tq_lock wait named "
                f"{100 * mapped / tq_tot if tq_tot else 0:.1f} %; symbol "
                f"check: spinlock wait taken directly under kthread "
                f"{kt_tot:.3f} s, taskq_thread "
                f"{100 * kt_tq / kt_tot if kt_tot else 0:.1f} % of it\n\n")
        f.write("### Spinlock takers called directly by kthread (the "
                "symbol check)\n\n| taker | wait s | share % |\n"
                "|---|---|---|\n")
        for tb, x in sorted(kt_by.items(), key=lambda kv: -kv[1])[:8]:
            f.write(f"| {tb} | {x:.3f} | "
                    f"{100 * x / kt_tot if kt_tot else 0:.1f} |\n")
        f.write("\n")
        f.write("### By class\n\n| class | type | contended | wait s | "
                "% of CPU time | avg us | max ms |\n|---|---|---|---|---|"
                "---|---|\n")
        for (cl, lt), s in sorted(by_class.items(),
                                  key=lambda kv: -kv[1].tot):
            f.write(f"| {cl} | {lt} | {s.n} | {s.tot:.3f} | "
                    f"{100 * s.tot / cpu_s:.3f} | "
                    f"{1e6 * s.tot / s.n:.1f} | {1e3 * s.mx:.2f} |\n")
        f.write("\n### By taskq (the four taskq classes; the taskq named "
                "by the lock address)\n\n| taskq | class | type | "
                "contended | wait s | % of CPU time | avg us | max ms |\n"
                "|---|---|---|---|---|---|---|---|\n")
        for (nm, cl, lt), s in sorted(by_tq.items(),
                                      key=lambda kv: -kv[1].tot)[:40]:
            f.write(f"| {nm} | {cl} | {lt} | {s.n} | {s.tot:.3f} | "
                    f"{100 * s.tot / cpu_s:.3f} | "
                    f"{1e6 * s.tot / s.n:.1f} | {1e3 * s.mx:.2f} |\n")
        f.write("\n### Dispatch callers by taskq (waits taken in "
                "taskq_dispatch* or a wait-queue function it called)\n\n"
                "| taskq | dispatch caller | type | contended | wait s | "
                "% of CPU time |\n|---|---|---|---|---|---|\n")
        for (nm, dc, lt), s in sorted(by_disp.items(),
                                      key=lambda kv: -kv[1].tot)[:30]:
            f.write(f"| {nm} | {dc} | {lt} | {s.n} | {s.tot:.3f} | "
                    f"{100 * s.tot / cpu_s:.3f} |\n")
        f.write("\n### Taskq lock addresses (top 30 by wait; thread names "
                "of the worker-side waits on each)\n\n| address | taskq | "
                "wait s | worker-side waits by thread name |\n"
                "|---|---|---|---|\n")
        for addr, tot in sorted(addr_tot.items(),
                                key=lambda kv: -kv[1])[:30]:
            cs = ", ".join(f"{c} {n}" for c, n in
                           addr_comm[addr].most_common(4)) or "none"
            f.write(f"| {addr} | {names.get(addr, 'unmapped')} | "
                    f"{tot:.3f} | {cs} |\n")
        top = sorted(by_taker.items(), key=lambda kv: -kv[1].tot)[:30]
        f.write("\n### Top 30 takers (taker, its caller, the caller's "
                "caller)\n\n| type | taker | caller | caller's caller | "
                "class | contended | wait s | avg us | max ms |\n"
                "|---|---|---|---|---|---|---|---|---|\n")
        for k, s in top:
            tk = list(k[1:-1]) + ["", "", ""]
            f.write(f"| {k[0]} | {tk[0]} | {tk[1]} | {tk[2]} | {k[-1]} | "
                    f"{s.n} | {s.tot:.3f} | {1e6 * s.tot / s.n:.1f} | "
                    f"{1e3 * s.mx:.2f} |\n")
        f.write("\n### Call chains of the top 10 takers (first sample, "
                "innermost first)\n\n")
        for k, s in top[:10]:
            f.write(f"- {k[0]} {k[1]} [{k[-1]}], {s.tot:.3f} s: "
                    + " <- ".join(stacks.get(k, [])) + "\n")
    with open(out_tsv, "w") as f:
        f.write(f"#span\t{span:.3f}\t{ncpu}\t{nb}\t{ne}\t{unmatched_end}"
                f"\t{len(pending)}\t{bad[0]}\n")
        f.write(f"#map\t{len(names)}\t{conflicts}\t{mapped:.6f}\t"
                f"{tq_tot:.6f}\n")
        f.write(f"#sym\t{kt_tot:.6f}\t{kt_tq:.6f}\n")
        for (cl, lt), s in by_class.items():
            f.write(f"class\t{cl}\t{lt}\t{s.n}\t{s.tot:.6f}\t{s.mx:.6f}\n")
        for (nm, cl, lt), s in by_tq.items():
            f.write(f"tq\t{nm}\t{cl}\t{lt}\t{s.n}\t{s.tot:.6f}\t"
                    f"{s.mx:.6f}\n")
        for (nm, dc, lt), s in by_disp.items():
            f.write(f"tqd\t{nm}\t{dc}\t{lt}\t{s.n}\t{s.tot:.6f}\t"
                    f"{s.mx:.6f}\n")
        for k, s in sorted(by_taker.items(), key=lambda kv: -kv[1].tot)[:40]:
            f.write(f"taker\t{'/'.join(k[1:-1])}\t{k[0]}\t{s.n}\t"
                    f"{s.tot:.6f}\t{s.mx:.6f}\t{k[-1]}\n")


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "agg":
        agg(int(sys.argv[2]), sys.argv[3], sys.argv[4])
    else:
        sys.exit("usage: tql5-lock.py agg NCPU OUT.md OUT.tsv")


if __name__ == "__main__":
    main()
