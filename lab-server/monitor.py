#!/usr/bin/env python3
"""Lightweight Linux process CPU/RSS sampler for quic-server (/proc/<pid>/stat, 250 ms)."""
import os
import sys
import time

CLK_TCK = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def read_proc(pid):
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8") as f:
            s = f.read()
        rparen = s.rfind(")")
        parts = s[rparen + 2:].split()
        utime = int(parts[11])
        stime = int(parts[12])
        rss_pages = int(parts[21])
        cpu_s = (utime + stime) / CLK_TCK
        rss_mib = (rss_pages * PAGE_SIZE) / (1024 * 1024)
        return cpu_s, rss_mib
    except FileNotFoundError:
        return None


def main():
    pid = int(sys.argv[1])
    duration = float(sys.argv[2])
    print("elapsed_s,cpu_s,rss_mib", flush=True)
    t0 = time.monotonic()
    while True:
        elapsed = time.monotonic() - t0
        res = read_proc(pid)
        if res is None:
            break
        cpu_s, rss_mib = res
        print(f"{elapsed:.3f},{cpu_s:.6f},{rss_mib:.3f}", flush=True)
        if elapsed >= duration:
            break
        time.sleep(0.25)


if __name__ == "__main__":
    main()
