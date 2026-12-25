"""Analyze and quality-gate-validate HTTP/3 QUIC experiment runs."""
import csv
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

DEADLINES = [100, 250, 500, 1000, 3000]


def pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] + (s[c] - s[f]) * (k - f)


def parse_capture(log_path):
    if not log_path.exists():
        return {"received": None, "dropped_kernel": None, "dropped_iface": None}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    rec = re.search(r"(\d+)\s+packets received by filter", txt)
    dk = re.search(r"(\d+)\s+packets dropped by kernel", txt)
    di = re.search(r"(\d+)\s+packets dropped by interface", txt)
    return {
        "received": int(rec.group(1)) if rec else None,
        "dropped_kernel": int(dk.group(1)) if dk else None,
        "dropped_iface": int(di.group(1)) if di else None,
    }


def parse_resources(csv_path):
    if not csv_path.exists():
        return {"cpu_s": None, "cpu_total_s": None, "rss_peak_mib": None, "samples": 0}
    cpus, rsses = [], []
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                cpus.append(float(row["cpu_s"]))
                rsses.append(float(row["rss_mib"]))
            except Exception:
                pass
    if not cpus:
        return {"cpu_s": None, "cpu_total_s": None, "rss_peak_mib": None, "samples": 0}
    return {
        "cpu_s": round(max(cpus) - min(cpus), 4) if len(cpus) > 1 else round(cpus[0], 4),
        "cpu_total_s": round(max(cpus), 4),
        "rss_peak_mib": round(max(rsses), 3),
        "samples": len(cpus),
    }


def summarize_phase_rows(rows):
    out = {}
    for kind in ("h3", "h2", "fallback", "a1", "a2"):
        sub = [r for r in rows if r["kind"] == kind]
        if not sub:
            continue
        n = len(sub)
        skips = sum(1 for r in sub if r.get("error") == "generator_skip")
        errs = sum(1 for r in sub if r.get("error") and r.get("error") != "generator_skip")
        if kind in ("h3", "h2", "fallback"):
            ok_ms = []
            for r in sub:
                if not r.get("error") and r.get("response_ms"):
                    ok_ms.append(float(r["response_ms"]))
            d_rates = {
                f"le_{d}ms_pct": round(100.0 * sum(1 for x in ok_ms if x <= d) / n, 4)
                for d in DEADLINES
            }
            out[kind] = {
                "n": n,
                "ok": len(ok_ms),
                "errors": errs,
                "skips": skips,
                "p50_ms": round(pct(ok_ms, 50), 2) if ok_ms else None,
                "p95_ms": round(pct(ok_ms, 95), 2) if ok_ms else None,
                **d_rates,
            }
        else:
            retry_seen = sum(1 for r in sub if r.get("first_reply") == "RETRY")
            tok_sent = sum(int(r.get("token_initial") or 0) for r in sub)
            out[kind] = {
                "n": n,
                "errors": errs,
                "skips": skips,
                "first_retry": retry_seen,
                "token_initial_sent": tok_sent,
            }
    return out


def analyze_run(run_dir: Path):
    spec = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    with (run_dir / "requests.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    lags = [float(r["lag_ms"]) for r in rows if r.get("lag_ms")]
    skips = sum(1 for r in rows if r.get("error") == "generator_skip")
    p95_lag = round(pct(lags, 95), 3) if lags else None
    cap = parse_capture(run_dir / "capture.log")
    res = parse_resources(run_dir / "resources.csv")
    adm = {}
    if (run_dir / "admission.json").exists():
        adm = json.loads((run_dir / "admission.json").read_text(encoding="utf-8"))

    by_phase = defaultdict(list)
    for r in rows:
        by_phase[r["phase"]].append(r)

    phase_summary = {ph: summarize_phase_rows(ph_rows) for ph, ph_rows in by_phase.items()}
    active_rows = [r for r in rows if r["phase"] in ("active", "p_a1", "p_a2", "p_flash")]
    overall_active = summarize_phase_rows(active_rows)

    gate_reasons = []
    if skips > 0:
        gate_reasons.append(f"skips={skips}")
    if p95_lag is None or p95_lag > 25.0:
        gate_reasons.append(f"p95_lag={p95_lag}")
    if cap["dropped_kernel"] is None or cap["dropped_kernel"] > 0:
        gate_reasons.append(f"kernel_drop={cap['dropped_kernel']}")
    if not adm:
        gate_reasons.append("missing_admission_json")
    if res["samples"] < 5:
        gate_reasons.append(f"resource_samples={res['samples']}")

    return {
        "id": spec["id"],
        "scenario": spec["scenario"],
        "policy": spec["policy"],
        "rate": spec["rate"],
        "block": spec.get("block"),
        "valid": len(gate_reasons) == 0,
        "gate_reasons": gate_reasons,
        "total_rows": len(rows),
        "skips": skips,
        "p95_lag_ms": p95_lag,
        "capture": cap,
        "resources": res,
        "admission": {k: v for k, v in adm.items() if k != "telemetry"},
        "active": overall_active,
        "phases": phase_summary,
    }


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python experiments/analyze_http3.py <stage_dir>")
    stage_dir = Path(sys.argv[1])
    results = []
    for d in sorted(p for p in stage_dir.iterdir() if p.is_dir() and (p / "run.json").exists()):
        results.append(analyze_run(d))
    out_path = stage_dir / "stage-summary.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    n_valid = sum(1 for r in results if r["valid"])
    print(f"Stage {stage_dir.name}: {n_valid}/{len(results)} valid")
    for r in results:
        h3 = r["active"].get("h3", {})
        fb = r["active"].get("fallback", {})
        adm = r["admission"]
        print(
            f"  {r['id']:24s} valid={str(r['valid']):5s} lag95={str(r['p95_lag_ms']):6s} "
            f"skip={r['skips']:2d} kdrop={str(r['capture']['dropped_kernel']):4s} "
            f"h3<=250={str(h3.get('le_250ms_pct')):7s}% h3<=500={str(h3.get('le_500ms_pct')):7s}% "
            f"fb<=250={str(fb.get('le_250ms_pct')):7s}% cpu={str(r['resources']['cpu_total_s']):6s}s "
            f"rss={str(r['resources']['rss_peak_mib']):6s}MiB retries={adm.get('retry_decisions', '-')}"
            f"{' ' + ','.join(r['gate_reasons']) if r['gate_reasons'] else ''}"
        )


if __name__ == "__main__":
    main()
