"""Check instrumentation invariants and A2 smoke evidence; not a statistical test."""
import csv
import json
from pathlib import Path
import sys
root=Path(sys.argv[1]);checked=0
for path in root.rglob('status.json'):
    status=json.loads(path.read_text());assert status['complete'],str(path)
    rows=list(csv.DictReader((path.parent/'server.csv').open()))
    assert rows, str(path)
    for r in rows:
        p=int(r['pending']);a=int(r['admitted_total']);c=int(r['completed_total']);f=int(r['failed_before_completion_total'])
        assert p>=0 and c>=0 and f>=0,str(path)
        # Counters are read independently while callbacks run: tolerate one
        # transient event between individual atomic loads, not gross drift.
        assert abs(a-p-c-f)<=2,(str(path),r)
    load=path.parent/'load.json'
    if status['scenario']=='s4' and status['policy']=='always' and load.exists():
        data=json.loads(load.read_text())
        assert data['retry_seen']>0 and data['token_initial_sent']>0,str(path)
        assert max(int(r['pending']) for r in rows)>0,str(path)
    checked+=1
assert checked,'No completed runs found'
print(f'PASS: {checked} completed runs; counters and applicable A2 checks')
