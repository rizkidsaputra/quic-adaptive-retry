"""Per-run summary; timeouts stay in the success denominator."""
import csv
import json
import sys
from pathlib import Path

def quantile(values, p):
    if not values: return None
    values=sorted(values); i=(len(values)-1)*p; lo=int(i); hi=min(lo+1,len(values)-1)
    return values[lo]+(values[hi]-values[lo])*(i-lo)

root=Path(sys.argv[1] if len(sys.argv)>1 else 'results')
output=[]
for f in sorted(root.rglob('legit.csv')):
    rows=list(csv.DictReader(f.open(encoding='utf-8')))
    load=f.parent/'load.csv'
    if load.exists():
        rows += [r for r in csv.DictReader(load.open(encoding='utf-8')) if r['kind']=='legit']
    good=[r for r in rows if r['success']=='True']
    lat=[float(r['handshake_ms']) for r in good if r.get('handshake_ms')]
    server=list(csv.DictReader((f.parent/'server.csv').open())) if (f.parent/'server.csv').exists() else []
    proc=list(csv.DictReader((f.parent/'process.csv').open())) if (f.parent/'process.csv').exists() else []
    output.append({'run':str(f.parent),'attempted':len(rows),'success':len(good),'success_rate':len(good)/len(rows) if rows else None,'p50_handshake_ms_success_only':quantile(lat,.5),'p95_handshake_ms_success_only':quantile(lat,.95),'p99_handshake_ms_success_only':quantile(lat,.99),'p99_low_sample_warning':len(lat)<1000,'peak_pending':max((int(r['pending']) for r in server),default=None),'peak_rss_bytes':max((int(r['rss_bytes']) for r in proc),default=None),'p95_cpu_percent_one_core':quantile([float(r['cpu_percent_one_core']) for r in proc[1:]],.95),'retry_decisions':int(server[-1]['retry_decisions_total']) if server else None,'mode_switches':int(server[-1]['mode_switches']) if server else None})
print(json.dumps(output,indent=2))
