"""判定 cook-data 的校验和算法 + 是否有 info_ 包装格式。

已知（空闲态）：
    "" / "0"*8 / "0"*16 / "0"*300 -> 接受
    任何把某个字节从 0 改成非 0 的串 -> -9998

假设 H1: 末 2 字节 = payload(148字节) 求和(大端)，附加在尾部
假设 H2: 末 2 字节 = 同上但小端
假设 H3: 末 2 字节 = CRC16
假设 H4: 无校验，只是某些字段有取值范围
假设 H5: 串外层有 info_...","bell_aa 包装（spec 对 set-menu 的文档格式）

判别用 payload：byte1 = 0x01（field0 = 0x0001，对多数字段是安全值）
    C1 ck=0001  (sum BE)      C2 ck=0000  (对照/无校验)
    C3 ck=0100  (sum LE)      C4 ck=ffff  (总和含 ck 为 0)
    C5 crc16-ccitt(0xFFFF)    C6 crc16-ccitt(0x0000)
    C7 crc16-ibm/arc          C8 ck 放头部
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
N = 300
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def crc16(data: bytes, init: int, poly: int, refin: bool, refout: bool, xorout: int) -> int:
    crc = init
    for b in data:
        if refin:
            b = int("{:08b}"[::-1] % 0 if False else format(b, "08b")[::-1], 2)
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ poly) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    if refout:
        crc = int(format(crc, "016b")[::-1], 2)
    return (crc ^ xorout) & 0xFFFF


def kw(loc):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW)}


def status(loc):
    r = loc.get_props([(2, 1)])
    return r[0].get("value") if r else None


def ensure_idle(loc):
    for _ in range(4):
        s = status(loc)
        if s in COOKING or s == 4:
            try:
                loc.action(5, 2)
            except Exception:
                pass
            time.sleep(2.0)
        else:
            return


def attempt(loc, label, data):
    ensure_idle(loc)
    before = kw(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": data}])
    except Exception as exc:
        err = str(exc)
    time.sleep(1.0)
    after = kw(loc)
    s1 = status(loc)
    started = s1 in COOKING
    if started:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.6)
    diff = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
    print("  %-40s %s  status=%s  kw=%s" % (
        label, "接受" if err is None else "拒绝", STATUS.get(s1, s1),
        diff if diff else "无变化"))
    return err is None, diff, after


def body(payload: bytes, ck: bytes) -> str:
    return (payload + ck).hex().ljust(N, "0")[:N]


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s  初始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    PLEN = N // 2 - 2                      # 148 字节 payload
    payload = bytearray(PLEN)
    payload[1] = 0x01                      # byte1 -> field0 = 0x0001

    p = bytes(payload)
    s16 = sum(p) & 0xFFFF

    cands = [
        ("C1 sum BE  ck=0001", body(p, s16.to_bytes(2, "big"))),
        ("C2 无校验  ck=0000", body(p, b"\x00\x00")),
        ("C3 sum LE  ck=0100", body(p, s16.to_bytes(2, "little"))),
        ("C4 总和为0 ck=ffff", body(p, ((-s16) & 0xFFFF).to_bytes(2, "big"))),
        ("C5 crc16-ccitt FFFF", body(p, crc16(p, 0xFFFF, 0x1021, False, False, 0).to_bytes(2, "big"))),
        ("C6 crc16-ccitt 0000", body(p, crc16(p, 0x0000, 0x1021, False, False, 0).to_bytes(2, "big"))),
        ("C7 crc16-ibm/arc", body(p, crc16(p, 0x0000, 0x8005, True, True, 0).to_bytes(2, "big"))),
        ("C8 crc16-modbus", body(p, crc16(p, 0xFFFF, 0x8005, True, True, 0).to_bytes(2, "big"))),
        ("C9 ck 放头部", (s16.to_bytes(2, "big") + p).hex().ljust(N, "0")[:N]),
        ("C10 xor ck=0001", body(p, (0x01).to_bytes(2, "big"))),
    ]

    print("\n=== 校验算法判别 ===")
    accepted = []
    for label, data in cands:
        ok, diff, after = attempt(loc, label, data)
        if ok:
            accepted.append((label, data, after))

    # info_ 包装格式（spec 对 set-menu 的文档写法）
    print("\n=== info_ 包装格式 ===")
    wrap = [
        ("W1 info_+0*300+\",\\\"bell_00\\\"\"", 'info_' + "0" * 300 + '","bell_00"'),
        ("W2 \"info_...\"", '"info_' + "0" * 300 + '"'),
        ("W3 info_+0*300", "info_" + "0" * 300),
        ("W4 0*300+\",bell_00\"", "0" * 300 + ",bell_00"),
    ]
    for label, data in wrap:
        ok, diff, after = attempt(loc, label, data)
        if ok:
            accepted.append((label, data, after))

    print("\n=== 结果汇总 ===")
    if not accepted:
        print("  没有任何候选被接受 —— 需要换思路")
    for label, data, after in accepted:
        print("  接受: %s  kw=%s" % (label, after))
    print("  最终 status=%s kw=%s" % (STATUS.get(status(loc), status(loc)), kw(loc)))


if __name__ == "__main__":
    main()
