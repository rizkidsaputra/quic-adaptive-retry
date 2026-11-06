"""Bounded QUIC v1 lab traffic. No spoofing; only loopback/private IPv4 targets."""
import argparse
import asyncio
import csv
import ipaddress
import json
import socket
import ssl
import time
from pathlib import Path
from aioquic.asyncio import connect
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.connection import QuicConnection
from aioquic.quic.packet import pull_quic_header, QuicPacketType
from aioquic.buffer import Buffer

def config():
    return QuicConfiguration(is_client=True, alpn_protocols=['quic-lab-v1'], verify_mode=ssl.CERT_NONE, supported_versions=[1])

async def attempt(host, port, kind, timeout, hold):
    start = time.perf_counter()
    result = {'start_unix': time.time(), 'kind': kind, 'success': False, 'retry_seen': False, 'token_initial_sent': False, 'error': ''}
    try:
        if kind == 'legit':
            async with asyncio.timeout(timeout):
                async with connect(host, port, configuration=config()) as protocol:
                    result['handshake_ms'] = (time.perf_counter()-start)*1000
                    reader, writer = await protocol.create_stream()
                    writer.write(b'ping'); writer.write_eof()
                    await writer.drain()
                    if await reader.readexactly(4) != b'ping':
                        raise RuntimeError('echo mismatch')
                    result['success'] = True
        else:
            loop = asyncio.get_running_loop()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setblocking(False)
            sock.bind(('0.0.0.0', 0))
            try:
                q = QuicConnection(configuration=config())
                q.connect((host, port), now=loop.time())
                for data, addr in q.datagrams_to_send(now=loop.time()):
                    await loop.sock_sendto(sock, data, addr)
                if kind in ('a2', 'a3'):
                    # Read just the first server datagram. If it is Retry, respond
                    # with a token-bearing Initial; never process server TLS flight.
                    data, addr = await asyncio.wait_for(loop.sock_recvfrom(sock, 65535), timeout)
                    header = pull_quic_header(Buffer(data=data), host_cid_length=8)
                    if header.packet_type == QuicPacketType.RETRY:
                        result['retry_seen'] = True
                        q.receive_datagram(data, addr, now=loop.time())
                        for data, addr in q.datagrams_to_send(now=loop.time()):
                            await loop.sock_sendto(sock, data, addr)
                            result['token_initial_sent'] = True
                    # No Retry means original Initial already reached the server.
                await asyncio.sleep(hold)
                result['success'] = True  # generator operation, NOT a completed handshake
            finally:
                sock.close()
    except Exception as exc:
        result['error'] = type(exc).__name__ + ': ' + str(exc)
    result['elapsed_ms'] = (time.perf_counter()-start)*1000
    return result

async def run(args):
    ip = ipaddress.ip_address(args.host)
    if ip.version != 4 or not (ip.is_private or ip.is_loopback):
        raise SystemExit('Use a private IPv4 lab address')
    if not 0 < args.rate <= 1000 or not 0 < args.duration <= 600 or not 0 < args.concurrency <= 1000:
        raise SystemExit('Bounds: rate 1..1000/s, duration 1..600s, concurrency 1..1000')
    if not 0 < args.timeout <= 30 or not 0 <= args.hold <= 30:
        raise SystemExit('timeout and hold must be <=30 seconds')
    dest = Path(args.output); dest.parent.mkdir(parents=True, exist_ok=True)
    active = set(); rows = []; skipped = 0; launched = 0
    start = asyncio.get_running_loop().time()
    async def job():
        rows.append(await attempt(args.host,args.port,args.kind,args.timeout,args.hold))
    for number in range(int(args.duration*args.rate)):
        due = start + number/args.rate
        await asyncio.sleep(max(0, due-asyncio.get_running_loop().time()))
        if len(active) >= args.concurrency:
            skipped += 1; continue
        task = asyncio.create_task(job()); active.add(task);task.add_done_callback(active.discard);launched+=1
    await asyncio.gather(*list(active))
    fields = ['start_unix','kind','success','retry_seen','token_initial_sent','handshake_ms','elapsed_ms','error']
    with dest.open('w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(sorted(rows,key=lambda r:r['start_unix']))
    summary={'kind':args.kind,'scheduled':int(args.duration*args.rate),'launched':launched,'skipped_generator_capacity':skipped,'successful_operations':sum(r['success'] for r in rows),'retry_seen':sum(r['retry_seen'] for r in rows),'token_initial_sent':sum(r['token_initial_sent'] for r in rows),'wall_seconds':asyncio.get_running_loop().time()-start,'parameters':vars(args)}
    dest.with_suffix('.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary))

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host',default='192.168.56.108');p.add_argument('--port',type=int,default=4433)
    p.add_argument('--kind',choices=['legit','a1','a2','a3'],default='legit')
    p.add_argument('--rate',type=float,default=10);p.add_argument('--duration',type=float,default=10)
    p.add_argument('--concurrency',type=int,default=200);p.add_argument('--timeout',type=float,default=3)
    p.add_argument('--hold',type=float,default=.1);p.add_argument('--output',default='results/client.csv')
    asyncio.run(run(p.parse_args()))
