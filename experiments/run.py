"""Run a randomized Windows-generator / Ubuntu-server pilot matrix."""
import argparse
import csv
import getpass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import random
import re
import shlex
import subprocess
import sys
import time
import paramiko

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--host',default='192.168.56.108');p.add_argument('--user',default='quic')
p.add_argument('--scenarios',default='s0,s1,s2,s3,s4');p.add_argument('--policies',default='never,always,static,adaptive')
p.add_argument('--repeats',type=int,default=1);p.add_argument('--seconds',type=int,default=20)
p.add_argument('--cooldown',type=int,default=6);p.add_argument('--seed',type=int,default=42)
p.add_argument('--rate-threshold',type=float,default=30);p.add_argument('--pending-high',type=int,default=30)
p.add_argument('--load-rate',type=float,default=60);p.add_argument('--legit-rate',type=float,default=5)
p.add_argument('--output',default='results/pilot')
a=p.parse_args()
ip=ipaddress.ip_address(a.host)
if ip.version!=4 or not (ip.is_private or ip.is_loopback):p.error('Use a private IPv4 lab address')
if not re.fullmatch(r'[a-z_][a-z0-9_-]*',a.user):p.error('Invalid Linux account name')
if a.seconds<8 or a.repeats<1: p.error('seconds >=8, repeats >=1')
scenarios={'s0':None,'s1':'flash','s2':'a1','s3':'a3','s4':'a2'}
if any(s not in scenarios for s in a.scenarios.split(',')):p.error('supported: s0..s4; S5 uses documented network impairment setup')
if any(s not in ['never','always','static','adaptive'] for s in a.policies.split(',')):p.error('invalid policy')
password=os.environ.get('QUIC_LAB_PASSWORD') or getpass.getpass('VM SSH password: ')
c=paramiko.SSHClient();c.load_system_host_keys()
known=Path.home()/'.ssh'/'quic-lab-known-hosts'
if known.exists(): c.load_host_keys(str(known))
# Establish and record first-use host key through tools/vm.py before running.
c.set_missing_host_key_policy(paramiko.RejectPolicy())
c.connect(a.host,username=a.user,password=password,timeout=20)
remote=f'/home/{a.user}/quic-adaptive-retry'
outdir=ROOT/a.output/time.strftime('%Y%m%d-%H%M%S');outdir.mkdir(parents=True)
def remote_run(command):
    _,o,e=c.exec_command(command);text=o.read().decode();err=e.read().decode()
    if o.channel.recv_exit_status():raise RuntimeError(err or text)
    return text.strip()
def traffic(path, kind, rate, duration, hold=.1):
    return subprocess.Popen([sys.executable,str(ROOT/'traffic-builder'/'traffic.py'),'--host',a.host,'--kind',kind,'--rate',str(rate),'--duration',str(duration),'--hold',str(hold),'--output',str(path)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
matrix=[(s,policy,r+1) for s in a.scenarios.split(',') for policy in a.policies.split(',') for r in range(a.repeats)]
random.Random(a.seed).shuffle(matrix)
commit=subprocess.run(['git','rev-parse','--verify','HEAD'],cwd=ROOT,capture_output=True,text=True)
(outdir/'manifest.json').write_text(json.dumps({'parameters':vars(a),'run_order':matrix,'generator_platform':sys.platform,'python':sys.version,'git_commit':commit.stdout.strip() if commit.returncode==0 else None,'git_status':subprocess.run(['git','status','--porcelain'],cwd=ROOT,capture_output=True,text=True).stdout,'source_sha256':{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for folder in ['lab-server','traffic-builder','experiments','tools'] for f in (ROOT/folder).rglob('*') if f.is_file() and f.suffix in ['.go','.py'] and '.venv' not in f.parts and '__pycache__' not in f.parts},'vm_binary':remote_run(f'sha256sum {remote}/lab-server/bin/quic-server; ~/opt/go/bin/go version -m {remote}/lab-server/bin/quic-server'),'vm':remote_run('uname -a; nproc; free -b; df -h /; ~/opt/go/bin/go version; sysctl net.core.rmem_max net.core.wmem_max; tc qdisc show'),'pip_freeze':subprocess.run([sys.executable,'-m','pip','freeze'],capture_output=True,text=True).stdout},indent=2))
try:
 for scenario,policy,rep in matrix:
    name=f'{scenario}-{policy}-r{rep:02d}';d=outdir/name;d.mkdir();rp=remote+'/results/'+outdir.name+'/'+name
    remote_run('mkdir -p '+shlex.quote(rp))
    pid=None;monitor=None;children=[]
    try:
        # Run shell explicitly: pid belongs to exec-ed server, not an intermediate shell.
        cmd=f'nohup sh -c '+shlex.quote(f'cd {remote}; exec ./lab-server/bin/quic-server -listen {a.host}:4433 -policy {policy} -rate {a.rate_threshold} -pending-high {a.pending_high} -metrics {rp}/server.csv')+f' >{rp}/server.log 2>&1 </dev/null & echo $!'
        pid=int(remote_run(cmd));time.sleep(1.5)
        remote_run(f'kill -0 {pid}; grep ready {rp}/server.log')
        monitor=int(remote_run(f'nohup python3 {remote}/lab-server/monitor.py {pid} {rp}/process.csv >{rp}/monitor.log 2>&1 </dev/null & echo $!'))
        print(f'Running {name}',flush=True)
        legit=traffic(d/'legit.csv','legit',a.legit_rate,a.seconds);children.append(legit)
        time.sleep(a.seconds*.25)
        kind=scenarios[scenario]
        if kind:
            rate=a.load_rate if kind!='a3' else max(1,a.load_rate/10)
            load=traffic(d/'load.csv','legit' if kind=='flash' else kind,rate,a.seconds*.5,hold=5 if kind=='a3' else .1);children.append(load)
        for child in children:
            stdout,stderr=child.communicate(timeout=a.seconds+40)
            if child.returncode:raise RuntimeError(stderr)
            with (d/'generator.log').open('a',encoding='utf-8') as f:f.write(stdout+stderr)
        time.sleep(1)
        (d/'status.json').write_text(json.dumps({'complete':True,'scenario':scenario,'policy':policy,'replicate':rep}))
    finally:
        for child in children:
            if child.poll() is None:child.terminate();child.wait(timeout=10)
        if pid: remote_run(f'kill -INT {pid} 2>/dev/null || true')
        if monitor:remote_run(f'kill {monitor} 2>/dev/null || true')
        time.sleep(.5)
        sftp=c.open_sftp()
        for filename in ['server.csv','server.log','process.csv','monitor.log']:
            try:sftp.get(rp+'/'+filename,str(d/filename))
            except FileNotFoundError:pass
        sftp.close()
    time.sleep(a.cooldown)
finally:c.close()
print('Results: '+str(outdir))
