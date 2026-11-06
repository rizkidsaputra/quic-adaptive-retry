"""Linux per-process monitor; CPU 100% means one logical CPU."""
import csv
import os
from pathlib import Path
import sys
import time
pid=int(sys.argv[1]);ticks=os.sysconf('SC_CLK_TCK');last=None
with open(sys.argv[2],'w',newline='') as f:
 w=csv.writer(f);w.writerow(['unix_time','cpu_percent_one_core','rss_bytes','threads','voluntary_context_switches','nonvoluntary_context_switches'])
 while True:
  try:
   # comm may contain spaces; stat field 3 starts after the final ')'.
   fields=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()
   cpu=(int(fields[11])+int(fields[12]))/ticks;now=time.monotonic()
   status={x.split(':',1)[0]:x.split(':',1)[1].strip() for x in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in x}
   percent=0 if last is None else 100*(cpu-last[0])/(now-last[1]);last=(cpu,now)
   w.writerow([time.time(),percent,int(status.get('VmRSS','0 kB').split()[0])*1024,status.get('Threads'),status.get('voluntary_ctxt_switches'),status.get('nonvoluntary_ctxt_switches')]);f.flush();time.sleep(1)
  except FileNotFoundError:break
