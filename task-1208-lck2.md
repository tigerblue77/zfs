TASK-1208-LCK2 (from the coordinator session "main"): performance capture and analysis, VM 107 only, at 40 vCPUs (2 sockets of 20) and 32 GiB, as for TASK-1207-RZW2. Day run: it must end by 21:30Z, and the kit refuses a capture when now + 15 min is after 21:45Z. About 40 minutes. Main sends this only when VMs 105 and 106 are idle, and starts nothing on them until your report: you never check the other VMs yourself.

The question is the one TASK-1208-LCK1 could not settle, because RZW2's driver deleted its perf.data files. Which lock does `__pv_queued_spin_lock_slowpath` spin on in RZW2's rows? It took 50.96 % of the self time in w3-32K-auto, 26.93 % in w3-32K-on and 8.88 % in w11-32K-auto, while w11-32K-on showed `osq_lock` 9.6 % and `mutex_spin_on_owner` 4.4 %. The hypothesis, from reading null_blk 6.12 (your LCK1 disassembly): `null_process_cmd()` takes `spin_lock_irq()` on the device's lock (`nullb+0x130`) across `__null_lookup_page()` and the memcpy, so 40 CPUs reading 3 devices contend on 3 locks. Confirm or refute it; do not assume it. If it holds, RZW2's w3 `auto` throughput is a limit of the test device, not of ZFS. That is a fact the discussion's reporter needs before reading the w3 numbers.

Nothing is published on GitHub, no credential files are touched, and nothing under /var/log/task-1207-rzw2 or /var/log/task-1208-lck1 is changed. Report: /var/log/task-1208-lck2/report.md and the same text as your final message, last line `TASK-1208-LCK2 DONE`.

## Sources (verify every value with the program, not by eye; on any mismatch stop and report the outputs as they are)

| What | Source | Commit | Tree |
|---|---|---|---|
| master (upstream), as in RZW2 | https://github.com/openzfs/zfs, by commit | `17d376863dfa66061ee6e0fa9c57ab6948eef47e` | `c97825e5ebccba992d0855652aa07bd9e203f3b4` |
| kit | fork https://github.com/tigerblue77/zfs, branch `vm-kit-lck2` | `5b850d0e4bd0e1da41aeacec426d1afe263925cb` (no parent) | `829d6cbeb5d5db63e63aae1403011924a6ea00a4` |

The kit holds exactly two files. `lck2-bench.sh` has mode 100755 and sha256 `b90d49e2275140d8459b8478baa0f6c22ef02087c9c6fb69b0482786f91c2389`. `rzw2-report.py` has mode 100644 and sha256 `32175d6c26b9388758aabd77f1c075eccbce1b57f61051ddebdd8be580fe89ba`, unchanged from RZW2.

`lck2-bench.sh` is RZW2's `rzw2-bench.sh` with three changes. Check them with `diff` against `rzw2-bench.sh` of `vm-kit-rzw2` (`9cc87c80110394eca367721c275a2a1c4db4776b`) and quote the diff. Any other difference is a stop.
- A three-line header comment.
- Its own paths: T=/var/tmp/task-1208-lck2, L=/var/log/task-1208-lck2.
- In the perf capture: right after `perf record`, while the row's modules are still loaded, it saves `/proc/kallsyms` and `/proc/modules` into `$L/perf/<row>/`. It keeps the capture as `$L/perf/<row>/perf.data` instead of deleting it.

## Steps

0. **Preflight.**
   - Quote `date -u`, `uname -r`, `nproc` (40 expected), `lscpu | grep -E 'Socket|NUMA node'`, `free -m` (about 32 GiB) and `df -h /var/tmp /var/log`.
   - Nothing may be loaded: no zfs, spl, null_blk or brd module, no pool, no /dev/nullb0 or /dev/ram0.
   - `/var/tmp/task-1208-lck2` and `/var/log/task-1208-lck2` must be absent.
   - `/var/log/task-1208-lck1/slowpath-callers.py` must be present: quote its sha256.
   - Quote `command -v perf fio` and `perf --version`. fio may be installed if missing: keep the apt output in $L/apt-install.log and purge at the end exactly the packages it lists as NEW. Nothing else is installed.
   - If the VM is not at 40 vCPUs and about 32 GiB, stop and report: main asks the owner.
1. **Fetch and check** the two sources. If a fetch fails, wait 1 minute and try once more, then stop and report.
2. **Build** the tree at /var/tmp/task-1208-lck2/master exactly as RZW2's step 2 built its own: a release build, the same configure line. Quote the configure line, the rc and every `warning:` line.
3. **Run** `lck2-bench.sh setup`, then `lck2-bench.sh check 3:32K 11:32K`, then `lck2-bench.sh perfprobe` (it must exit 0). Quote the device type and its parameters (null_blk with memory_backed=1, as in RZW2, or say what it chose instead). Quote the rotational flag ZFS sees, and `zfs_arc_max`.
4. **Quiet, then capture**, alone on the VM.
   - `lck2-bench.sh quiet 60`: quote idle, iowait, steal and load1.
   - `lck2-bench.sh perf`: four visits (w3-32K-on, w3-32K-auto, w11-32K-on, w11-32K-auto), one 15 s `perf record -a -g -F 499` each.
   - Per row, quote the fio throughput (MiB/s) from `read.json` next to RZW2's median for that row. A row more than 20 % off RZW2's median is a finding: say so, and do not rerun.
5. **Analysis**, on the four kept captures, with `--kallsyms $L/perf/<row>/kallsyms.txt` on every `perf report` and `perf script`. The modules are unloaded by then, and this is what resolves their symbols.
   - a. Top 15 by self time: `--no-children --stdio --sort dso,sym --percent-limit 0.5 -g none`.
   - b. The callers of the lock: `--no-children --stdio -S __pv_queued_spin_lock_slowpath -g graph,0.5,callee`. Quote at most the first 60 lines.
   - c. The authoritative count, with `/var/log/task-1208-lck1/slowpath-callers.py` on `perf script -F sym` exactly as LCK1 step 2c defined it.
     - Give the total samples and the slowpath samples.
     - Give the top 10 first callers and the top 10 four-frame chains, with counts and shares of the slowpath samples.
   - d. The same count for `osq_lock` and `mutex_spin_on_owner` where either exceeds 1 % of a capture. For each, name the mutex's owner function: the first frame after the mutex wrappers.
   - e. The paravirt cost: the self % of every symbol matching `kvm|pv_|halt` above 0.1 %.
   - f. Any address that does not resolve: in which capture and dso it appears, and what `kallsyms.txt` gives for it.
6. **Report.**
   - Preflight, the source checks, the build, setup and the device line.
   - Per row: the throughput against RZW2, then the tables of 5a to 5e, then 5f.
   - Then four lines:
     - Which lock (function and object) takes the slowpath time in w3-32K-auto, and its share of the slowpath samples.
     - Whether the same lock dominates w3-32K-on and w11-32K-auto.
     - Which mutex `osq_lock` and `mutex_spin_on_owner` wait on in w11-32K-on (function and object).
     - Whether any ZFS or SPL lock appears among the slowpath callers above 2 % of the slowpath samples: name it.
   - Say plainly if the hypothesis is refuted.
7. **Cleanup.**
   - `lck2-bench.sh teardown`. Nothing may be loaded.
   - Remove /var/tmp/task-1208-lck2.
   - Keep /var/log/task-1208-lck2, the four perf.data files included, and quote their sizes.
   - Purge fio if this task installed it, then `fstrim -av`.
   - Leave the VM idle. Main asks the owner to put it back at 8 vCPUs.

Shell variables do not survive from one of your commands to the next: start each command with the assignments it needs. If your shell tool cannot wait for a long command in the foreground, start it with the tool's own background mode and wait until it exits (no `&`, no `nohup`). Reboot only to recover from a hang once its diagnostics are saved, and say so in the report. The transport may show the characters greater-than, less-than and ampersand as HTML entities: read them as the characters.
