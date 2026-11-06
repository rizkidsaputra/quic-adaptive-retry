"""SSH helper. Credentials are prompted, never written into the repository."""
import argparse
import base64
import hashlib
import getpass
import os
from pathlib import Path
import shlex
import sys
import paramiko

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('action', choices=['run', 'push', 'pull'])
p.add_argument('command', nargs='?', default='true')
p.add_argument('--host', default='192.168.56.108')
p.add_argument('--user', default='quic')
a = p.parse_args()
c = paramiko.SSHClient()
c.load_system_host_keys()
known = Path.home() / '.ssh' / 'quic-lab-known-hosts'
known.parent.mkdir(exist_ok=True)
if known.exists():
    c.load_host_keys(str(known))
class FirstUse(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        fingerprint=base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')
        print(f'First SSH connection: {hostname}, {key.get_name()}, SHA256:{fingerprint}')
        client.get_host_keys().add(hostname, key.get_name(), key)
        client.save_host_keys(str(known))
c.set_missing_host_key_policy(FirstUse())
c.connect(a.host, username=a.user, password=os.environ.get('QUIC_LAB_PASSWORD') or getpass.getpass('VM SSH password: '), timeout=20)
remote = f'/home/{a.user}/quic-adaptive-retry'
try:
    if a.action == 'run':
        _, out, err = c.exec_command(a.command)
        # Drain both streams together to avoid SSH window deadlock.
        import time
        ch = out.channel
        while not ch.exit_status_ready() or ch.recv_ready() or ch.recv_stderr_ready():
            if ch.recv_ready():
                sys.stdout.buffer.write(ch.recv(65536)); sys.stdout.buffer.flush()
            if ch.recv_stderr_ready():
                sys.stderr.buffer.write(ch.recv_stderr(65536)); sys.stderr.buffer.flush()
            time.sleep(.05)
        sys.exit(ch.recv_exit_status())
    sftp = c.open_sftp()
    if a.action == 'push':
        files = [x for x in ROOT.rglob('*') if x.is_file() and not any(y in {'.git','bin','results','.venv','__pycache__'} for y in x.relative_to(ROOT).parts)]
        dirs = sorted({str((Path(remote)/x.relative_to(ROOT).parent).as_posix()) for x in files})
        _, out, _ = c.exec_command('mkdir -p ' + ' '.join(shlex.quote(d) for d in dirs))
        if out.channel.recv_exit_status(): raise RuntimeError('mkdir failed')
        for f in files: sftp.put(str(f), remote + '/' + f.relative_to(ROOT).as_posix())
        print(f'Uploaded {len(files)} files to {remote}')
    else:
        import stat
        def fetch(src, dst):
            dst.mkdir(parents=True, exist_ok=True)
            for item in sftp.listdir_attr(src):
                if stat.S_ISDIR(item.st_mode): fetch(src+'/'+item.filename, dst/item.filename)
                else: sftp.get(src+'/'+item.filename, str(dst/item.filename))
        fetch(remote+'/results', ROOT/'results'/'vm')
        print('Downloaded results/vm')
finally:
    c.close()
