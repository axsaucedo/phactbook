"""Spike 05: time of one search, a new process each time, one after another. python3 timing.py FIND BASE"""
import os, statistics, subprocess, sys, time

find, base = sys.argv[1:]
rg = ["rg", "--no-config", "--no-ignore-dot", "--text", "-l", "-i", "-F", "-e", "agent", "."]
for name, cmd, cwd in (("ours", [find, base], None), ("rg", rg, base), ("git ls-files", ["git", "ls-files", "-z", "-co", "--exclude-standard"], base)):
    wall, cpu = [], []
    for _ in range(15):
        a, t = os.times(), time.perf_counter()
        subprocess.run(cmd, cwd=cwd, input=b"agent", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        b = os.times()
        wall.append((time.perf_counter() - t) * 1000)
        cpu.append((b.children_user + b.children_system - a.children_user - a.children_system) * 1000)
    print(f"{name}: wall ms best {min(wall):.0f} median {statistics.median(wall):.0f} worst {max(wall):.0f}; cpu ms median {statistics.median(cpu):.0f}")
