"""Unified HTTP/3 + HTTP/2 + Fallback QUIC experiment runner (5-process balanced generator).

Supports scenarios: benign, a1, a2, mix (50:50 A1+A2), flash, transition (A1->A2->Flash),
and rev_transition (A2->A1->Flash).

Configuration via environment variables (no credentials stored in source):
  QUIC_LAB_HOST         Server IPv4 address (required, e.g. 192.168.33.2)
  QUIC_LAB_SOURCE       Local generator IPv4 address (required, e.g. 192.168.33.1)
  QUIC_LAB_USER         SSH username on server (required)
  QUIC_LAB_PASSWORD     SSH/sudo password on server (required)
  QUIC_LAB_IFACE        Server capture interface (default: enp0s31f6)
  QUIC_LAB_PORT         QUIC/HTTP3 & HTTP2 port (default: 8443)
  QUIC_LAB_REMOTE_BASE  Remote working dir containing server binary, monitor.py, lab.crt/key
  QUIC_LAB_CERT         Local path to server CA/self-signed lab.crt (default: ./lab.crt)
  QUIC_LAB_OUT          Local output directory (default: ./results/http3)
"""
import asyncio
import csv
import ctypes
import hashlib
import json
import os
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
import paramiko
from aioquic.asyncio import QuicConnectionProtocol, connect
from aioquic.buffer import Buffer
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import DataReceived, HeadersReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.connection import QuicConnection
from aioquic.quic.packet import QuicPacketType, pull_quic_header

PAYLOAD = b"quic-lab-ok\n"
DEADLINES = [100, 250, 500, 1000, 3000]

POLICIES = {
    "off2":     {"retry": False, "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": False},
    "retry2":   {"retry": True,  "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": False},
    "rate60":   {"retry": False, "idle": "2s", "verify_rate": 60, "verify_burst": 32, "adaptive": False},
    "adaptive": {"retry": False, "idle": "2s", "verify_rate": 0,  "verify_burst": 32, "adaptive": True, "adapt_low": 25, "adapt_high": 45},
}


def load_env_config():
    host = os.environ.get("QUIC_LAB_HOST", "")
    source = os.environ.get("QUIC_LAB_SOURCE", "")
    user = os.environ.get("QUIC_LAB_USER", "")
    iface = os.environ.get("QUIC_LAB_IFACE", "enp0s31f6")
    port = int(os.environ.get("QUIC_LAB_PORT", "8443"))
    remote_base = os.environ.get("QUIC_LAB_REMOTE_BASE", f"/home/{user}/quic-adaptive-retry/lab-server")
    cert = Path(os.environ.get("QUIC_LAB_CERT", "lab.crt")).resolve()
    out_root = Path(os.environ.get("QUIC_LAB_OUT", "results/http3")).resolve()
    return {
        "host": host,
        "source": source,
        "user": user,
        "iface": iface,
        "port": port,
        "remote_base": remote_base,
        "cert": cert,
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
    reader, writer = await asyncio.open_connection(host, port, local_addr=(source, 0), ssl=tls)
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
        sock.bind((source, 0))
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
        # Forward transition: warm -> A1 -> A2 -> Flash -> recovery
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
        # Reverse transition: warm -> A2 -> A1 -> Flash -> recovery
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


def connect_ssh(host, user, password):
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(host, username=user, password=password, timeout=15)
    client.get_transport().set_keepalive(10)
    return client


def ensure_ssh(ssh, sftp, host, user, password):
    tr = ssh.get_transport() if ssh else None
    if tr is not None and tr.is_active():
        return ssh, sftp
    for obj in (sftp, ssh):
        try:
            if obj is not None:
                obj.close()
        except Exception:
            pass
    new_ssh = connect_ssh(host, user, password)
    return new_ssh, new_ssh.open_sftp()


def command(ssh, cmd, check=True, timeout=30):
    _, out, err = ssh.exec_command(cmd, timeout=timeout)
    res = out.read().decode(errors="replace")
    errs = err.read().decode(errors="replace")
    rc = out.channel.recv_exit_status()
    if rc and check:
        raise RuntimeError(f"remote exit {rc}: {errs[-2000:]}")
    return res + errs


def execute(ssh, sftp, cfg, password, stage, spec):
    host = cfg["host"]
    source = cfg["source"]
    user = cfg["user"]
    iface = cfg["iface"]
    port = cfg["port"]
    remote_base = cfg["remote_base"]
    out_root = cfg["out_root"]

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

    flags = [
        f"-addr={host}:{port}",
        f"-cert={remote_base}/lab.crt",
        f"-key={remote_base}/lab.key",
        f"-retry={'true' if pol['retry'] else 'false'}",
        f"-idle-handshake={pol['idle']}",
        f"-verify-rate={pol['verify_rate']}",
        f"-verify-burst={pol['verify_burst']}",
        f"-adaptive={'true' if pol['adaptive'] else 'false'}",
        f"-metrics={rdir}/admission.json",
    ]
    if pol["adaptive"]:
        flags.append(f"-adapt-low={pol['adapt_low']}")
        flags.append(f"-adapt-high={pol['adapt_high']}")
    flag_str = " ".join(flags)

    capture_cmd = (
        f"cd {remote_base} && sudo -S -p '' timeout -s INT {cap_dur} "
        f"tcpdump -n -i {iface} -B 4096 -s 192 -Z {user} -w {rdir}/wire.pcap "
        f"'host {source} and host {host} and port {port}' >{rdir}/capture.log 2>&1"
    )
    cap_in, cap_out, _ = ssh.exec_command(capture_cmd)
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
        pid_txt = command(ssh, f"pgrep -n -x {proc_name}").strip()
        pid = pid_txt.splitlines()[-1].strip() if pid_txt else ""
        if not pid.isdigit() or cap_out.channel.exit_status_ready() or srv_out.channel.exit_status_ready():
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
            ssh, sftp = ensure_ssh(ssh, sftp, host, user, password)
        except Exception:
            ssh = connect_ssh(host, user, password)
            sftp = ssh.open_sftp()
            reconnected = True
        try:
            command(ssh, f"pkill -TERM -f '{proc_name}.*{spec['id']}/admission.json' || true", check=False)
        except Exception:
            ssh = connect_ssh(host, user, password)
            sftp = ssh.open_sftp()
            reconnected = True
            command(ssh, f"pkill -TERM -f '{proc_name}.*{spec['id']}/admission.json' || true", check=False)
        if not reconnected:
            try:
                cap_out.channel.recv_exit_status()
                srv_out.channel.recv_exit_status()
                if monitor is not None:
                    monitor.channel.recv_exit_status()
            except Exception:
                time.sleep(7)
        else:
            command(ssh, f"while pgrep -f 'tcpdump.*{spec['id']}/wire.pcap' >/dev/null; do sleep 1; done", check=False, timeout=25)
        for name in ("wire.pcap", "capture.log", "server.log", "resources.csv", "admission.json"):
            try:
                sftp.get(f"{rdir}/{name}", str(path / name))
            except FileNotFoundError:
                pass
    spec["end"] = datetime.now(timezone.utc).isoformat()
    (path / "run.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    ssh, sftp = ensure_ssh(ssh, sftp, host, user, password)
    sftp.put(str(path / "run.json"), f"{rdir}/run.json")
    print(f"completed {rel} ({spec.get('client_wall_s', 0):.1f}s)", flush=True)


def main():
    if len(sys.argv) < 3:
        raise SystemExit("Usage: python experiments/runner_http3.py <stage_name> <schedule.json>")
    stage = sys.argv[1]
    if stage == "worker":
        path, shard, start = Path(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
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

    cfg = load_env_config()
    password = os.environ.get("QUIC_LAB_PASSWORD")
    for key in ("host", "source", "user"):
        if not cfg[key]:
            raise SystemExit(f"QUIC_LAB_{key.upper()} env var required")
    if not password:
        raise SystemExit("QUIC_LAB_PASSWORD env var required")
    if not cfg["cert"].exists():
        raise SystemExit(f"TLS certificate not found: {cfg['cert']}")

    schedule_file = Path(sys.argv[2])
    specs = json.loads(schedule_file.read_text(encoding="utf-8-sig"))

    for spec in specs:
        ssh = connect_ssh(cfg["host"], cfg["user"], password)
        try:
            with ssh.open_sftp() as sftp:
                execute(ssh, sftp, cfg, password, stage, spec)
        finally:
            ssh.close()


if __name__ == "__main__":
    main()
