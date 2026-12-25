"""HTTP/3 + HTTP/2 + Fallback QUIC experiment runner (5-process balanced generator).

Mendukung dua mode kerja:
  - local  : server dan generator berjalan di 1 komputer (Linux, macOS, atau Windows)
  - remote : generator di komputer ini, server di komputer Linux lain lewat SSH

Konfigurasi dibaca dari environment variable atau file .env di root repo (lihat .env.example).
"""
import asyncio
import csv
import ctypes
import hashlib
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import h2.config
import h2.connection
import h2.events
from aioquic.asyncio import QuicConnectionProtocol, connect
from aioquic.buffer import Buffer
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import DataReceived, HeadersReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.connection import QuicConnection
from aioquic.quic.packet import QuicPacketType, pull_quic_header

REPO_ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = b"quic-lab-ok\n"
DEADLINES = [100, 250, 500, 1000, 3000]

POLICIES = {
    "off2":     {"retry": False, "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": False},
    "retry2":   {"retry": True,  "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": False},
    "rate60":   {"retry": False, "idle": "2s", "verify_rate": 60, "verify_burst": 32, "adaptive": False},
    "adaptive": {"retry": False, "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": True, "adapt_low": 25, "adapt_high": 45},
}


def load_dotenv():
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def resolve_path(value, default_rel):
    raw = value or default_rel
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = (REPO_ROOT / p).resolve()
    return p


def load_env_config(force_local=False):
    load_dotenv()
    user = os.environ.get("QUIC_LAB_USER", "").strip()
    mode = "local" if force_local else os.environ.get("QUIC_LAB_MODE", "").strip().lower()
    if not mode:
        mode = "remote" if user else "local"

    default_host = "127.0.0.1" if mode == "local" else ""
    host = os.environ.get("QUIC_LAB_HOST", default_host).strip()
    source = os.environ.get("QUIC_LAB_SOURCE", "127.0.0.1" if mode == "local" else "").strip()
    port = int(os.environ.get("QUIC_LAB_PORT", "8443"))
    iface = os.environ.get("QUIC_LAB_IFACE", "").strip()
    ssh_port = int(os.environ.get("QUIC_LAB_SSH_PORT", "22"))
    ssh_key = os.environ.get("QUIC_LAB_SSH_KEY", "").strip()
    remote_base = os.environ.get("QUIC_LAB_REMOTE_BASE", f"/home/{user}/quic-adaptive-retry/lab-server").strip()
    skip_capture = os.environ.get("QUIC_LAB_SKIP_CAPTURE", "0").strip().lower() in ("1", "true", "yes")

    default_bin = "lab-server/bin/quic-server.exe" if sys.platform == "win32" else "lab-server/bin/quic-server"
    server_bin = resolve_path(os.environ.get("QUIC_LAB_SERVER_BIN", ""), default_bin)
    cert = resolve_path(os.environ.get("QUIC_LAB_CERT", ""), "lab-server/lab.crt")
    key = resolve_path(os.environ.get("QUIC_LAB_KEY", ""), "lab-server/lab.key")
    out_root = resolve_path(os.environ.get("QUIC_LAB_OUT", ""), "results/http3")

    return {
        "mode": mode,
        "host": host,
        "source": source,
        "port": port,
        "user": user,
        "iface": iface,
        "ssh_port": ssh_port,
        "ssh_key": os.path.expanduser(ssh_key) if ssh_key else "",
        "remote_base": remote_base,
        "skip_capture": skip_capture,
        "server_bin": server_bin,
        "cert": cert,
        "key": key,
        "out_root": out_root,
    }


def make_headers(host, port):
    return [
        (b":method", b"GET"),
        (b":scheme", b"https"),
        (b":authority", f"{host}:{port}".encode()),
        (b":path", b"/payload.txt"),
    ]


def qconfig(host, cert_path):
    return QuicConfiguration(
        is_client=True,
        alpn_protocols=H3_ALPN,
        supported_versions=[1],
        cafile=str(cert_path),
        server_name=host,
    )


class H3Client(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.http = H3Connection(self._quic)
        self.response = asyncio.get_running_loop().create_future()
        self.body = bytearray()
        self.status = b""

    async def wait_connected(self):
        try:
            await super().wait_connected()
        finally:
            if self._connected_waiter is not None:
                self._connected_waiter.add_done_callback(
                    lambda f: f.exception() if not f.cancelled() else None
                )

    def quic_event_received(self, event):
        for item in self.http.handle_event(event):
            if isinstance(item, HeadersReceived):
                self.status = dict(item.headers).get(b":status", b"")
            if isinstance(item, DataReceived):
                self.body.extend(item.data)
            if getattr(item, "stream_ended", False) and not self.response.done():
                self.response.set_result((self.status, bytes(self.body)))


async def request_h3(row, started, host, port, cert_path, headers):
    async with connect(host, port, configuration=qconfig(host, cert_path), create_protocol=H3Client) as conn:
        stream = conn._quic.get_next_available_stream_id()
        conn.http.send_headers(stream, headers, end_stream=True)
        conn.transmit()
        status, body = await conn.response
        if status != b"200" or body != PAYLOAD:
            raise ValueError("bad h3 response")
        row.update(protocol="h3", response_ms=(time.perf_counter() - started) * 1000)


def h2_context(cert_path):
    tls = ssl.create_default_context(cafile=str(cert_path))
    tls.set_alpn_protocols(["h2"])
    return tls


async def request_h2(row, started, tls, host, port, source, headers):
    local_addr = (source, 0) if source else None
    reader, writer = await asyncio.open_connection(host, port, local_addr=local_addr, ssl=tls)
    try:
        if writer.get_extra_info("ssl_object").selected_alpn_protocol() != "h2":
            raise ValueError("h2 ALPN missing")
        conn = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
        conn.initiate_connection()
        conn.send_headers(1, headers, end_stream=True)
        writer.write(conn.data_to_send())
        await writer.drain()
        status, body, ended = b"", bytearray(), False
        while not ended:
            data = await reader.read(65536)
            if not data:
                raise EOFError("h2 closed")
            for event in conn.receive_data(data):
                if isinstance(event, h2.events.ResponseReceived):
                    status = dict(event.headers).get(b":status", b"")
                elif isinstance(event, h2.events.DataReceived):
                    body.extend(event.data)
                    conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.StreamEnded):
                    ended = True
            writer.write(conn.data_to_send())
        if status != b"200" or body != PAYLOAD:
            raise ValueError("bad h2 response")
        row.update(protocol="h2", response_ms=(time.perf_counter() - started) * 1000)
    finally:
        writer.close()


def packet_types(data):
    kinds = []
    while data and data[0] & 0x80:
        header = pull_quic_header(Buffer(data=data), host_cid_length=8)
        kinds.append(header.packet_type.name)
        if header.packet_type == QuicPacketType.RETRY:
            break
        data = data[header.packet_length:]
    return kinds


async def incomplete(kind, row, host, port, source, cert_path, recv_timeout=0.8):
    loop = asyncio.get_running_loop()
    target = (host, port)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((source or "0.0.0.0", 0))
        sock.connect(target)
        sock.setblocking(False)
        row["source_port"] = sock.getsockname()[1]
        conn = QuicConnection(configuration=qconfig(host, cert_path))
        conn.connect(target, now=loop.time())
        row["initial"] = row["token_initial"] = 0
        for data, _ in conn.datagrams_to_send(now=loop.time()):
            header = pull_quic_header(Buffer(data=data), host_cid_length=8)
            row["client_scid"] = header.source_cid.hex()
            await loop.sock_sendall(sock, data)
            row["initial"] += 1
        data = await asyncio.wait_for(loop.sock_recv(sock, 65535), recv_timeout)
        row["first_reply"] = "+".join(packet_types(data))
        if kind == "a2" and row["first_reply"] == "RETRY":
            conn.receive_datagram(data, target, now=loop.time())
            for reply, _ in conn.datagrams_to_send(now=loop.time()):
                header = pull_quic_header(Buffer(data=reply), host_cid_length=8)
                if header.packet_type != QuicPacketType.INITIAL or not header.token:
                    raise ValueError("missing Retry token on second Initial")
                await loop.sock_sendall(sock, reply)
                row["token_initial"] += 1
            data = await asyncio.wait_for(loop.sock_recv(sock, 65535), recv_timeout)
            row["post_token_reply"] = "+".join(packet_types(data))


def build_schedule(spec, shard):
    scenario = spec["scenario"]
    attack_rate = spec["rate"]
    schedule = []

    if scenario == "transition":
        phases = spec["phases"]
        names = ["warm", "p_a1", "p_a2", "p_flash", "recovery"]
        t = 0
        for name, dur in zip(names, phases):
            h3_rate = 60 if name == "p_flash" else 5
            for kind, r in [("h3", h3_rate), ("h2", 5), ("fallback", 5)]:
                schedule.extend(
                    (t + i / r, name, kind) for i in range(dur * r) if i % 5 == shard
                )
            if shard > 0 and name in ("p_a1", "p_a2") and attack_rate > 0:
                akind = "a1" if name == "p_a1" else "a2"
                schedule.extend(
                    (t + i / attack_rate, name, akind)
                    for i in range(shard - 1, dur * attack_rate, 4)
                )
            t += dur
    elif scenario == "rev_transition":
        phases = spec["phases"]
        names = ["warm", "p_a2", "p_a1", "p_flash", "recovery"]
        t = 0
        for name, dur in zip(names, phases):
            h3_rate = 60 if name == "p_flash" else 5
            for kind, r in [("h3", h3_rate), ("h2", 5), ("fallback", 5)]:
                schedule.extend(
                    (t + i / r, name, kind) for i in range(dur * r) if i % 5 == shard
                )
            if shard > 0 and name in ("p_a2", "p_a1") and attack_rate > 0:
                akind = "a2" if name == "p_a2" else "a1"
                schedule.extend(
                    (t + i / attack_rate, name, akind)
                    for i in range(shard - 1, dur * attack_rate, 4)
                )
            t += dur
    elif scenario in ("benign", "a1", "a2", "mix", "flash"):
        warm, active, recovery = spec["phases"]
        for phase, begin, duration in [
            ("warm", 0, warm),
            ("active", warm, active),
            ("recovery", warm + active, recovery),
        ]:
            for kind, r in [
                ("h3", 60 if phase == "active" and scenario == "flash" else 5),
                ("h2", 5),
                ("fallback", 5),
            ]:
                schedule.extend(
                    (begin + i / r, phase, kind)
                    for i in range(duration * r)
                    if i % 5 == shard
                )
        if shard > 0 and scenario in ("a1", "a2", "mix") and attack_rate > 0:
            schedule.extend(
                (
                    warm + i / attack_rate,
                    "active",
                    ("a1" if (i // 4 + i % 4) % 2 == 0 else "a2")
                    if scenario == "mix"
                    else scenario,
                )
                for i in range(shard - 1, active * attack_rate, 4)
            )
    else:
        raise ValueError(f"Unsupported scenario: {scenario}")
    return schedule


async def workload(spec, path, shard, start_unix):
    host = spec["host"]
    port = int(spec["port"])
    source = spec["source"]
    cert_path = Path(spec["cert_path"])
    headers = make_headers(host, port)
    tls = h2_context(cert_path)
    schedule = build_schedule(spec, shard)
    recv_timeout = spec.get("recv_timeout_s", 0.8)
    fallback_ms = spec.get("fallback_wait_s", 0.1)
    loop = asyncio.get_running_loop()
    loop.time = time.perf_counter
    rows, tasks = [], set()
    start = loop.time() + start_unix - time.time()

    async def job(due, phase, kind):
        started = time.perf_counter()
        row = dict(
            due_s=due,
            phase=phase,
            kind=kind,
            lag_ms=(loop.time() - start - due) * 1000,
            start_unix=time.time(),
        )
        rows.append(row)
        try:
            async with asyncio.timeout(3.1):
                if kind in ("a1", "a2"):
                    await incomplete(kind, row, host, port, source, cert_path, recv_timeout=recv_timeout)
                elif kind == "h3":
                    await request_h3(row, started, host, port, cert_path, headers)
                elif kind == "h2":
                    await request_h2(row, started, tls, host, port, source, headers)
                else:
                    trial = asyncio.create_task(request_h3(row, started, host, port, cert_path, headers))
                    try:
                        done, _ = await asyncio.wait([trial], timeout=fallback_ms)
                        if "response_ms" not in row:
                            trial.cancel()
                            await request_h2(row, started, tls, host, port, source, headers)
                        elif done:
                            trial.result()
                    finally:
                        if not trial.done():
                            trial.cancel()
                        await asyncio.gather(trial, return_exceptions=True)
        except Exception as exc:
            row["error"] = type(exc).__name__ + ": " + str(exc)

    for due, phase, kind in sorted(schedule):
        await asyncio.sleep(max(0, start + due - loop.time()))
        if len(tasks) >= 512 or loop.time() - start - due > 0.2:
            rows.append(dict(due_s=due, phase=phase, kind=kind, error="generator_skip"))
            continue
        task = asyncio.create_task(job(due, phase, kind))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
    await asyncio.gather(*tasks)
    fields = sorted({key for row in rows for key in row})
    with (path / f"shard-{shard}.csv").open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: (row["due_s"], row["kind"])))


def run_workers(spec, path):
    start = time.time() + 3
    spec["workload_start_unix"] = start
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    children = []
    shards = range(5)
    try:
        for shard in shards:
            with (path / f"shard-{shard}.log").open("xb") as log:
                children.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-X",
                            "utf8",
                            str(Path(__file__).resolve()),
                            "worker",
                            str(path),
                            str(shard),
                            str(start),
                        ],
                        stdout=log,
                        stderr=log,
                    )
                )
        deadline = start + sum(spec["phases"]) + 10
        for child in children:
            if child.wait(timeout=max(0.1, deadline - time.time())):
                raise RuntimeError(f"worker {child.pid} failed")
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
    rows = []
    cpu = 0.0
    for shard in shards:
        with (path / f"shard-{shard}.csv").open(encoding="utf-8") as file:
            rows.extend(csv.DictReader(file))
        cpu += float((path / f"shard-{shard}.cpu").read_text())
    fields = sorted({key for row in rows for key in row})
    with (path / "requests.csv").open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: (float(row["due_s"]), row["kind"])))
    return cpu


def build_server_flags(addr, cert, key, pol, metrics_path):
    flags = [
        f"-addr={addr}",
        f"-cert={cert}",
        f"-key={key}",
        f"-retry={'true' if pol['retry'] else 'false'}",
        f"-idle-handshake={pol['idle']}",
        f"-verify-rate={pol['verify_rate']}",
        f"-verify-burst={pol['verify_burst']}",
        f"-adaptive={'true' if pol['adaptive'] else 'false'}",
        f"-metrics={metrics_path}",
    ]
    if pol["adaptive"]:
        flags.append(f"-adapt-low={pol['adapt_low']}")
        flags.append(f"-adapt-high={pol['adapt_high']}")
    return flags


def execute_local(cfg, stage, spec):
    host = cfg["host"]
    source = cfg["source"]
    port = cfg["port"]
    rel = f"{stage}/{spec['id']}"
    path = cfg["out_root"] / rel
    if (path / "admission.json").exists() and (path / "requests.csv").exists():
        print(f"skipping completed {rel}", flush=True)
        return
    path.mkdir(parents=True, exist_ok=False)

    pol = POLICIES[spec["policy"]]
    gomax = int(spec.get("gomaxprocs", 2))
    srv_bin = cfg["server_bin"]
    spec.update(
        mode="local",
        start=datetime.now(timezone.utc).isoformat(),
        deadlines_ms=DEADLINES,
        host=host,
        port=port,
        source=source,
        cert_path=str(cfg["cert"]),
        gomaxprocs=gomax,
        server_bin=str(srv_bin),
        policy_cfg=pol,
        runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")

    flags = build_server_flags(f"{host}:{port}", str(cfg["cert"]), str(cfg["key"]), pol, str(path / "admission.json"))
    env = os.environ.copy()
    env["GOMAXPROCS"] = str(gomax)
    env["QUIC_LAB_OBSERVE"] = "1"

    total_dur = sum(spec["phases"])
    mon_proc = None
    srv_log = (path / "server.log").open("wb")
    mon_log = None
    srv_proc = subprocess.Popen([str(srv_bin), *flags], stdout=srv_log, stderr=srv_log, env=env)
    try:
        time.sleep(0.9)
        if srv_proc.poll() is not None:
            srv_log.close()
            raise RuntimeError(f"server gagal jalan: {(path / 'server.log').read_text(errors='replace')}")
        if sys.platform.startswith("linux") and (REPO_ROOT / "lab-server" / "monitor.py").exists():
            mon_log = (path / "resources.csv").open("wb")
            mon_proc = subprocess.Popen(
                [sys.executable, str(REPO_ROOT / "lab-server" / "monitor.py"), str(srv_proc.pid), str(total_dur + 6)],
                stdout=mon_log,
                stderr=subprocess.DEVNULL,
            )
        t0 = time.perf_counter()
        spec["generator_cpu_s"] = run_workers(spec, path)
        spec["client_wall_s"] = time.perf_counter() - t0
    finally:
        if srv_proc.poll() is None:
            if sys.platform == "win32":
                srv_proc.terminate()
            else:
                srv_proc.send_signal(signal.SIGTERM)
            try:
                srv_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv_proc.kill()
        srv_log.close()
        if mon_proc is not None:
            try:
                mon_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                mon_proc.terminate()
        if mon_log is not None:
            mon_log.close()

    spec["end"] = datetime.now(timezone.utc).isoformat()
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    print(f"completed {rel} ({spec.get('client_wall_s', 0):.1f}s)", flush=True)


def connect_ssh(cfg, password):
    import paramiko

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs = {
        "hostname": cfg["host"],
        "port": cfg["ssh_port"],
        "username": cfg["user"],
        "timeout": 15,
    }
    if cfg["ssh_key"]:
        kwargs["key_filename"] = cfg["ssh_key"]
    if password:
        kwargs["password"] = password
    client.connect(**kwargs)
    client.get_transport().set_keepalive(10)
    return client


def ensure_ssh(ssh, sftp, cfg, password):
    tr = ssh.get_transport() if ssh else None
    if tr is not None and tr.is_active():
        return ssh, sftp
    for obj in (sftp, ssh):
        try:
            if obj is not None:
                obj.close()
        except Exception:
            pass
    new_ssh = connect_ssh(cfg, password)
    return new_ssh, new_ssh.open_sftp()


def command(ssh, cmd, check=True, timeout=30):
    _, out, err = ssh.exec_command(cmd, timeout=timeout)
    res = out.read().decode(errors="replace")
    errs = err.read().decode(errors="replace")
    rc = out.channel.recv_exit_status()
    if rc and check:
        raise RuntimeError(f"remote exit {rc}: {errs[-2000:]}")
    return res + errs


def detect_remote_iface(ssh, source_ip):
    out = command(ssh, f"ip -o route get {source_ip} 2>/dev/null || true", check=False)
    parts = out.split()
    if "dev" in parts:
        idx = parts.index("dev")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return ""


def execute_remote(ssh, sftp, cfg, password, stage, spec):
    host = cfg["host"]
    source = cfg["source"]
    user = cfg["user"]
    port = cfg["port"]
    remote_base = cfg["remote_base"]
    out_root = cfg["out_root"]

    iface = cfg["iface"] or detect_remote_iface(ssh, source)
    use_capture = (not cfg["skip_capture"]) and bool(iface)

    rel = f"{stage}/{spec['id']}"
    path = out_root / rel
    if (path / "admission.json").exists() and (path / "requests.csv").exists():
        print(f"skipping completed {rel}", flush=True)
        return
    path.mkdir(parents=True, exist_ok=False)
    pol = POLICIES[spec["policy"]]
    gomax = int(spec.get("gomaxprocs", 2))
    srv_bin = spec.get("server_bin", "bin/quic-server")
    proc_name = Path(srv_bin).name
    spec.update(
        mode="remote",
        start=datetime.now(timezone.utc).isoformat(),
        deadlines_ms=DEADLINES,
        host=host,
        port=port,
        source=source,
        iface=iface,
        cert_path=str(cfg["cert"]),
        gomaxprocs=gomax,
        server_bin=srv_bin,
        policy_cfg=pol,
        runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    rdir = f"{remote_base}/runs/{rel}"
    command(ssh, f"mkdir -p {rdir}")

    total_dur = sum(spec["phases"])
    cap_dur = total_dur + 9

    flags = build_server_flags(
        f"{host}:{port}",
        f"{remote_base}/lab.crt",
        f"{remote_base}/lab.key",
        pol,
        f"{rdir}/admission.json",
    )
    flag_str = " ".join(flags)

    cap_out = None
    if use_capture:
        sudo_prefix = "sudo -S -p '' " if password else "sudo -n "
        capture_cmd = (
            f"cd {remote_base} && {sudo_prefix}timeout -s INT {cap_dur} "
            f"tcpdump -n -i {iface} -B 4096 -s 192 -Z {user} -w {rdir}/wire.pcap "
            f"'host {source} and host {host} and port {port}' >{rdir}/capture.log 2>&1"
        )
        cap_in, cap_out, _ = ssh.exec_command(capture_cmd)
        if password:
            cap_in.write(password + "\n")
            cap_in.flush()
        cap_in.channel.shutdown_write()

    srv_cmd = (
        f"cd {remote_base} && env GOMAXPROCS={gomax} QUIC_LAB_OBSERVE=1 "
        f"sh -c 'echo $$ > {rdir}/server.pid; exec timeout -s TERM -k 4 {cap_dur + 8} "
        f"./{srv_bin} {flag_str}' >{rdir}/server.log 2>&1"
    )
    _, srv_out, _ = ssh.exec_command(srv_cmd)

    monitor = None
    try:
        time.sleep(0.9)
        pid_txt = command(ssh, f"pgrep -n -x {proc_name}", check=False).strip()
        pid = pid_txt.splitlines()[-1].strip() if pid_txt else ""
        cap_failed = cap_out is not None and cap_out.channel.exit_status_ready()
        if not pid.isdigit() or cap_failed or srv_out.channel.exit_status_ready():
            slog = command(ssh, f"cat {rdir}/server.log {rdir}/capture.log 2>/dev/null", check=False)
            raise RuntimeError(f"listener or capture failed to start (pid={pid}): {slog}")
        _, monitor, _ = ssh.exec_command(
            f"python3 {remote_base}/monitor.py {pid} {cap_dur} >{rdir}/resources.csv"
        )
        t0 = time.perf_counter()
        spec["generator_cpu_s"] = run_workers(spec, path)
        spec["client_wall_s"] = time.perf_counter() - t0
    finally:
        reconnected = False
        try:
            ssh, sftp = ensure_ssh(ssh, sftp, cfg, password)
        except Exception:
            ssh = connect_ssh(cfg, password)
            sftp = ssh.open_sftp()
            reconnected = True
        try:
            command(ssh, f"pkill -TERM -f '{proc_name}.*{spec['id']}/admission.json' || true", check=False)
        except Exception:
            ssh = connect_ssh(cfg, password)
            sftp = ssh.open_sftp()
            reconnected = True
            command(ssh, f"pkill -TERM -f '{proc_name}.*{spec['id']}/admission.json' || true", check=False)
        if not reconnected:
            try:
                if cap_out is not None:
                    cap_out.channel.recv_exit_status()
                srv_out.channel.recv_exit_status()
                if monitor is not None:
                    monitor.channel.recv_exit_status()
            except Exception:
                time.sleep(7)
        elif use_capture:
            command(ssh, f"while pgrep -f 'tcpdump.*{spec['id']}/wire.pcap' >/dev/null; do sleep 1; done", check=False, timeout=25)
        for name in ("wire.pcap", "capture.log", "server.log", "resources.csv", "admission.json"):
            try:
                sftp.get(f"{rdir}/{name}", str(path / name))
            except FileNotFoundError:
                pass
    spec["end"] = datetime.now(timezone.utc).isoformat()
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    ssh, sftp = ensure_ssh(ssh, sftp, cfg, password)
    sftp.put(str(path / "run.json"), f"{rdir}/run.json")
    print(f"completed {rel} ({spec.get('client_wall_s', 0):.1f}s)", flush=True)


def main():
    args = sys.argv[1:]
    force_local = False
    if "--local" in args:
        force_local = True
        args.remove("--local")

    if len(args) < 2:
        raise SystemExit("Usage: python experiments/runner_http3.py [--local] <stage_name> <schedule.json>")

    stage = args[0]
    if stage == "worker":
        path, shard, start = Path(args[1]), int(args[2]), float(args[3])
        spec = json.loads((path / "run.json").read_text(encoding="utf-8-sig"))
        tick = ctypes.windll.winmm if sys.platform == "win32" else None
        if tick:
            tick.timeBeginPeriod(1)
        try:
            cpu = time.process_time()
            asyncio.run(workload(spec, path, shard, start))
            (path / f"shard-{shard}.cpu").write_text(str(time.process_time() - cpu))
        finally:
            if tick:
                tick.timeEndPeriod(1)
        return

    cfg = load_env_config(force_local=force_local)
    if not cfg["cert"].exists():
        raise SystemExit(f"Sertifikat TLS tidak ditemukan: {cfg['cert']}\nJalankan: bash lab-server/gen-cert.sh {cfg['host'] or '127.0.0.1'}")

    schedule_file = Path(args[1])
    specs = json.loads(schedule_file.read_text(encoding="utf-8-sig"))

    if cfg["mode"] == "local":
        if not cfg["server_bin"].exists():
            raise SystemExit(f"Binary server tidak ditemukan: {cfg['server_bin']}\nJalankan: bash lab-server/setup.sh")
        if not cfg["key"].exists():
            raise SystemExit(f"Private key TLS tidak ditemukan: {cfg['key']}")
        for spec in specs:
            execute_local(cfg, stage, spec)
        return

    password = os.environ.get("QUIC_LAB_PASSWORD", "")
    for key in ("host", "source", "user"):
        if not cfg[key]:
            raise SystemExit(f"Environment variable QUIC_LAB_{key.upper()} wajib diisi untuk mode remote (atau pakai --local).")

    for spec in specs:
        ssh = connect_ssh(cfg, password)
        try:
            with ssh.open_sftp() as sftp:
                execute_remote(ssh, sftp, cfg, password, stage, spec)
        finally:
            ssh.close()


if __name__ == "__main__":
    main()
