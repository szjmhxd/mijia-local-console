"""miIO 抓包解密工具：把米家 App ↔ 养生壶 的 UDP 54321 流量解成明文 JSON。

背景：
    App 控制养生壶最终走 miIO 协议（UDP 54321 / 局域网直连时）。该协议用
    AES-128-CBC 加密，但密钥 = MD5(device token) —— 我们在 office_devices.json
    里已经持有全部设备 token，所以只要抓到包就能 100% 解密，拿到 App 下发的
    完整 cooking-start cook-data（含保温字段），用于逆向字段偏移。

用法：
    python miio_sniff.py capture.pcap[ng]   # 解密离线抓包（pcap / pcapng 都支持）
    python miio_sniff.py --live             # 实时抓包（需 Npcap + scapy）
    python miio_sniff.py --selftest         # 自造包验证解密链路（不需要网卡驱动）

实时抓包准备：
    1. 安装 Npcap：https://npcap.com （选 "Install in API-compatible Mode"）
    2. pip install scapy
    3. 手机与电脑同一 Wi-Fi，抓包期间在米家 App 上操作养生壶
    4. 过滤条件：udp port 54321

抓不到包 = App 走的是云端 HTTPS（不是本地 miIO），需要换 HTTPS 抓包方案。
"""

from __future__ import annotations

import hashlib
import json
import socket
import struct
import sys
import time
from pathlib import Path

from Crypto.Cipher import AES

BASE = Path(__file__).resolve().parent
CONFIG = BASE / "office_devices.json"
MIIO_PORT = 54321

# 高亮：这些关键词出现说明抓到了关键帧
KEY_WORDS = ("cooking-start", "set-menu", "cooking-cancel", "CookData", "cook-data")

# cmpa1 spec 的动作名（siid=5 服务）
ACTION_NAMES = {(5, 1): "cooking-start", (5, 2): "cooking-cancel", (5, 3): "set-menu"}


# ---------------- token 表 ----------------

def load_tokens() -> dict[str, dict]:
    """返回 {ip: {"token": bytes, "name": str, "did": str}}，另附 did 索引。"""
    rows = json.loads(CONFIG.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for r in rows:
        tok = r.get("token") or ""
        if len(tok) != 32:
            continue
        out[r.get("localip") or ""] = {
            "token": bytes.fromhex(tok),
            "name": r.get("name") or r.get("model") or "?",
            "did": str(r.get("did") or ""),
        }
    return out


# ---------------- pcap / pcapng 读取（纯 Python，无第三方依赖） ----------------

def iter_pcap(path: Path):
    """产出 (ts_float, linktype, frame_bytes)。"""
    buf = path.read_bytes()
    if len(buf) < 24:
        raise ValueError("文件过短，不是 pcap")

    magic4 = buf[:4]
    # ---- classic pcap ----
    if magic4 in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian, nsec = "<", magic4 == b"\x4d\x3c\xb2\xa1"
    elif magic4 in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian, nsec = ">", magic4 == b"\xa1\xb2\x3c\x4d"
    else:
        if magic4 != b"\x0a\x0d\x0d\x0a":
            raise ValueError("无法识别的文件头: %s" % magic4.hex())
        yield from _iter_pcapng(buf)
        return

    linktype = struct.unpack(endian + "I", buf[20:24])[0]
    off = 24
    div = 1e9 if nsec else 1e6
    while off + 16 <= len(buf):
        ts_sec, ts_frac, incl, _orig = struct.unpack(endian + "IIII", buf[off:off + 16])
        off += 16
        frame = buf[off:off + incl]
        off += incl
        yield ts_sec + ts_frac / div, linktype, frame


def _iter_pcapng(buf: bytes):
    off = 0
    endian = "<"
    linktypes: list[int] = []
    resols: list[int] = []
    while off + 8 <= len(buf):
        raw_type = buf[off:off + 4]
        if raw_type == b"\x0a\x0d\x0d\x0a":            # SHB：先看字节序魔数
            bom = buf[off + 8:off + 12]
            if bom == b"\x4d\x3c\x2b\x1a":
                endian = "<"
            elif bom == b"\x1a\x2b\x3c\x4d":
                endian = ">"
            else:
                raise ValueError("pcapng SHB 字节序魔数异常")
        btype = struct.unpack(endian + "I", raw_type)[0]
        blen = struct.unpack(endian + "I", buf[off + 4:off + 8])[0]
        if blen < 12 or off + blen > len(buf):
            break
        body = buf[off + 8:off + blen - 4]

        if btype == 0x0A0D0D0A:                        # SHB
            pass
        elif btype == 1:                               # IDB
            linktypes.append(struct.unpack(endian + "H", body[:2])[0])
            resol = 6                                  # 默认微秒
            p = 8
            while p + 4 <= len(body):
                ocode, olen = struct.unpack(endian + "HH", body[p:p + 4])
                if ocode == 0:
                    break
                if ocode == 9 and olen >= 1 and p + 5 <= len(body):
                    v = body[p + 4]
                    resol = (v & 0x7F) if (v & 0x80) else v
                p += 4 + olen + ((4 - olen % 4) % 4)
            resols.append(resol)
        elif btype == 6:                               # EPB
            if len(body) >= 20:
                iface, tsh, tsl, caplen = struct.unpack(endian + "IIII", body[:16])
                ts = ((tsh << 32) | tsl) / (10 ** resols[iface] if iface < len(resols) else 1e6)
                frame = body[20:20 + caplen]
                lt = linktypes[iface] if iface < len(linktypes) else 1
                yield ts, lt, frame
        elif btype == 3:                               # SPB
            if len(body) >= 4:
                origlen = struct.unpack(endian + "I", body[:4])[0]
                frame = body[4:4 + origlen]
                lt = linktypes[0] if linktypes else 1
                yield 0.0, lt, frame
        off += blen


# ---------------- 链路层 / 网络层解析 ----------------

def extract_udp(linktype: int, frame: bytes):
    """→ (src_ip, sport, dst_ip, dport, payload) 或 None"""
    if linktype == 1:                                  # Ethernet
        if len(frame) < 14:
            return None
        eth = struct.unpack("!H", frame[12:14])[0]
        off = 14
        if eth == 0x8100 and len(frame) >= 18:          # VLAN
            eth = struct.unpack("!H", frame[16:18])[0]
            off = 18
        if eth != 0x0800:
            return None
        ip = frame[off:]
    elif linktype in (101, 228):                       # Raw IP / IPv4
        ip = frame
    elif linktype == 113:                              # Linux SLL
        if len(frame) < 16 or struct.unpack("!H", frame[14:16])[0] != 0x0800:
            return None
        ip = frame[16:]
    elif linktype == 276:                              # Linux SLL2（tcpdump -i any）
        if len(frame) < 20 or struct.unpack("!H", frame[0:2])[0] != 0x0800:
            return None
        ip = frame[20:]
    else:
        return None

    if len(ip) < 20 or (ip[0] >> 4) != 4 or ip[9] != 17:
        return None
    ihl = (ip[0] & 0x0F) * 4
    if len(ip) < ihl + 8:
        return None
    src = socket.inet_ntoa(ip[12:16])
    dst = socket.inet_ntoa(ip[16:20])
    udp = ip[ihl:]
    sport, dport, ulen = struct.unpack("!HHH", udp[:6])
    end = min(len(udp), ulen) if ulen >= 8 else len(udp)
    return src, sport, dst, dport, udp[8:end]


# ---------------- miIO 解密 ----------------

def decrypt(payload: bytes, token: bytes):
    """→ (kind, obj)；kind ∈ hello-req / hello-resp / json / raw / None"""
    if len(payload) < 32 or payload[:2] != b"\x21\x31":
        return None
    total = struct.unpack("!H", payload[2:4])[0]
    if total == 32:
        if payload[8:16] == b"\xff" * 8:
            return ("hello-req", None)
        return ("hello-resp", {
            "device_id": payload[8:12].hex(),
            "ts": struct.unpack("!I", payload[12:16])[0],
        })
    body = payload[32:total] if total <= len(payload) else payload[32:]
    if not body or len(body) % 16:
        return None
    if hashlib.md5(payload[:16] + token + body).digest() != payload[16:32]:
        return None                                   # token 不匹配
    key = hashlib.md5(token).digest()
    iv = hashlib.md5(key + token).digest()
    plain = AES.new(key, AES.MODE_CBC, iv).decrypt(body)
    pad = plain[-1]
    if 1 <= pad <= 16:
        plain = plain[:-pad]
    plain = plain.rstrip(b"\x00")
    try:
        return ("json", json.loads(plain.decode("utf-8", "replace")))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ("raw", plain)


def pick_token(src: str, dst: str, tokens: dict[str, dict], payload: bytes):
    """优先按 IP 选 token；IP 对不上（DHCP 漂移）就挨个试。"""
    for ip in (src, dst):
        if ip in tokens:
            r = decrypt(payload, tokens[ip]["token"])
            if r:
                return tokens[ip], r
    for meta in tokens.values():
        r = decrypt(payload, meta["token"])
        if r:
            return meta, r
    return None, None


# ---------------- 输出 ----------------

def fmt_ts(ts: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts)) + ".%03d" % int((ts % 1) * 1000)


def describe(kind: str, obj) -> str:
    if kind == "hello-req":
        return "握手 hello"
    if kind == "hello-resp":
        return "握手应答 device_id=%s ts=%s" % (obj["device_id"], obj["ts"])
    if kind == "raw":
        return "raw: %r" % obj[:120]
    # json
    m = obj.get("method")
    if m == "action":
        p = obj.get("params") or {}
        name = ACTION_NAMES.get((p.get("siid"), p.get("aiid")), "action")
        return "%s siid=%s aiid=%s in=%s" % (
            name, p.get("siid"), p.get("aiid"),
            _shorten_cook(json.dumps(p.get("in"), ensure_ascii=False)))
    if m:
        return "%s %s" % (m, _shorten_cook(json.dumps(obj.get("params"), ensure_ascii=False)[:400]))
    return _shorten_cook(json.dumps(obj, ensure_ascii=False))


def _shorten_cook(text: str) -> str:
    """把 300 字符的 cook-data 单串缩成 CookData[300 hex]，不然一屏都是 hex。"""
    import re
    return re.sub(r'"([0-9a-f]{160,})"', lambda m: '"CookData[%d hex]"' % len(m.group(1)), text)


def is_key_frame(text: str) -> bool:
    return any(k in text for k in KEY_WORDS)


LOG_PATH = BASE / "sniff_log.jsonl"


def maybe_log(obj) -> None:
    """关键帧（action / 带长 hex 的属性写入）落盘，供离线逆向字段。"""
    if not isinstance(obj, dict):
        return
    try:
        s = json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError):
        return
    import re
    has_long_hex = any(len(h) >= 160 for h in re.findall(r'"([0-9a-f]+)"', s))
    if obj.get("method") == "action" or has_long_hex:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(
                {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "frame": obj},
                ensure_ascii=False) + "\n")


def handle_frame(ts: float, linktype: int, frame: bytes, tokens: dict[str, dict], verbose: bool = False):
    u = extract_udp(linktype, frame)
    if u is None:
        return
    src, sport, dst, dport, payload = u
    if MIIO_PORT not in (sport, dport):
        return
    meta, res = pick_token(src, dst, tokens, payload)
    if res is None:
        if verbose:
            print("%s  %s:%d -> %s:%d  (无法解密：无匹配 token)" % (fmt_ts(ts), src, sport, dst, dport))
        return
    kind, obj = res
    if kind == "json":
        maybe_log(obj)
    direction = "<-" if sport == MIIO_PORT else "->"
    who = (meta or {}).get("name", "?")
    text = describe(kind, obj)
    mark = "  ★" if is_key_frame(text) else ""
    print("%s  %s:%d %s %s:%d  [%s] %s%s" % (fmt_ts(ts), src, sport, direction, dst, dport, who, text, mark))


# ---------------- 模式 ----------------

def run_file(path: Path, verbose: bool = False):
    tokens = load_tokens()
    n = 0
    for ts, lt, frame in iter_pcap(path):
        before = n
        # 计数：handle_frame 内不返回命中，这里简单按有输出的包估算不可行 —— 直接全打
        handle_frame(ts, lt, frame, tokens, verbose)
        n += 1
    print("--- 共读取 %d 帧（仅 udp 54321 被解密打印）---" % n)


def run_live():
    tokens = load_tokens()
    try:
        from scapy.all import sniff, IP, UDP          # noqa
    except ImportError:
        print("实时抓包需要 scapy：pip install scapy")
        print("另外必须安装 Npcap 驱动：https://npcap.com （勾选 API-compatible Mode）")
        sys.exit(1)

    def cb(pkt):
        if IP in pkt and UDP in pkt and (pkt[UDP].sport == MIIO_PORT or pkt[UDP].dport == MIIO_PORT):
            handle_frame(time.time(), 1, bytes(pkt), tokens)

    print("开始抓取 udp port 54321 … 在米家 App 上操作养生壶，Ctrl+C 停止。")
    try:
        sniff(filter="udp port 54321", prn=cb, store=False)
    except Exception as exc:
        print("抓包失败：%s" % exc)
        print("多半是没装 Npcap，或没用管理员权限运行。")
        sys.exit(1)


def run_selftest():
    """自造一个 cooking-start 请求包 → 写成 pcap → 走完整解密管线。"""
    from miio_local import MiioLocal

    rows = json.loads(CONFIG.read_text(encoding="utf-8"))
    pot = next(r for r in rows if r["model"] == "chunmi.health_pot.cmpa1")
    m = MiioLocal(pot["localip"], pot["token"], pot["did"])
    m._device_id = bytes.fromhex("b850d872")
    m._ts = 1_000_000

    cook = ("30" + "00" * 147)[:300]                   # 300 hex 字符占位
    packet = m._build({
        "id": 9,
        "method": "action",
        "params": {"did": pot["did"], "siid": 5, "aiid": 1,
                   "in": [{"piid": 16, "value": cook}]},
    })

    # 手搓 Ethernet + IPv4 + UDP 头（解析只看偏移，校验和无所谓）
    src_ip, dst_ip = socket.inet_aton("192.168.1.77"), socket.inet_aton(pot["localip"])
    udp = struct.pack("!HHHH", 52344, MIIO_PORT, 8 + len(packet), 0) + packet
    ip = bytearray(20)
    ip[0] = 0x45
    struct.pack_into("!H", ip, 2, 20 + len(udp))
    ip[8] = 64
    ip[9] = 17
    ip[12:16] = src_ip
    ip[16:20] = dst_ip
    eth = b"\x52\x54\x00\x12\x34\x56" + b"\xb8\x50\xd8\x72\x9f\x78" + b"\x08\x00"
    frame = eth + bytes(ip) + udp

    tmp = BASE / "_selftest.pcap"
    with open(tmp, "wb") as f:
        f.write(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        now = int(time.time())
        f.write(struct.pack("<IIII", now, 123456, len(frame), len(frame)))
        f.write(frame)

    print("selftest: 生成 %s，开始解密 ——" % tmp.name)
    run_file(tmp)
    tmp.unlink(missing_ok=True)
    print("selftest 完成。看到 ★ action siid=5 aiid=1 即链路正常。")


def main():
    args = sys.argv[1:]
    verbose = "-v" in args
    args = [a for a in args if a != "-v"]
    if not args:
        print(__doc__)
        sys.exit(0)
    if args[0] == "--live":
        run_live()
    elif args[0] == "--selftest":
        run_selftest()
    else:
        p = Path(args[0])
        if not p.exists():
            print("文件不存在: %s" % p)
            sys.exit(1)
        run_file(p, verbose)


if __name__ == "__main__":
    main()
