"""探测局域网内米家 WiFi 设备是否可达（不需要 token）。

miIO 协议的 hello 包不加密、不校验 token，只要设备在同一网段且没开 AP 隔离，
就一定会回包。这是判断「本地直连能不能做」最快的方法。

用法:
    python probe_miio.py 192.168.124.83
    python probe_miio.py              # 广播探测整个网段

判读:
    [OK] 收到回包      -> 本地链路通，只差 token
    [超时] 无回包      -> 跨网段 / AP 隔离 / 设备离线 / 端口被封
"""

import hashlib
import socket
import struct
import sys
import time

MI_PORT = 54321
MAGIC = 0x2131
HELLO_LEN = 32


def build_hello(did: int = 0x0BADC0DE, stamp: int | None = None) -> bytes:
    stamp = stamp if stamp is not None else int(time.time())
    header = struct.pack("<HHIII", MAGIC, HELLO_LEN, 0xFFFFFFFF, did, stamp)
    # hello 的 token 固定为 16 个 0xFF
    checksum = hashlib.md5(header + b"\xff" * 16).digest()
    return header + checksum


def parse_header(data: bytes) -> dict:
    if len(data) < 32:
        return {"raw_len": len(data)}
    magic, length, unknown, did, stamp = struct.unpack("<HHIII", data[:16])
    return {
        "magic": hex(magic),
        "length": length,
        "did": did,
        "stamp": stamp,
        "token": data[32:48].hex() if len(data) >= 48 else "",
        "tail": data[48:96].decode("utf-8", "replace").strip("\x00 ") if len(data) > 48 else "",
        "raw_len": len(data),
    }


def probe(target: str, wait: float = 3.0) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(wait)
    pkt = build_hello()
    try:
        sock.sendto(pkt, (target, MI_PORT))
    except OSError as exc:
        print("[ERROR] 发送失败 %s: %s" % (target, exc))
        return False
    deadline = time.time() + wait
    got = False
    while time.time() < deadline:
        try:
            data, addr = sock.recvfrom(1024)
        except socket.timeout:
            break
        info = parse_header(data)
        print("[OK] %s:%d 回包 magic=%s did=%s token=%s tail=%r" % (
            addr[0], addr[1], info.get("magic"), info.get("did"),
            info.get("token"), info.get("tail")))
        got = True
    if not got:
        print("[超时] %s 无回包（跨网段 / AP隔离 / 设备离线 / 端口被封）" % target)
    sock.close()
    return got


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "255.255.255.255"
    ok = probe(target, wait=4.0 if target == "255.255.255.255" else 3.0)
    sys.exit(0 if ok else 1)
