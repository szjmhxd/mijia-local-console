"""组合结构探测（安静 bell_00）：假设 auto/kw-time 被「段/保温区标志」门控，
需要 段数标志 + kw-temp 有效 + auto/kw-time 同时就位 才会被解析。

基线 all0x01 -> cook-total=61, kw-temp=1(字节16), kw-time=0, auto=False, power-total=0
已确认：字节16=kw-temp；字节8-9=cook-total(=byte8*60+byte9)
本脚本：若干「组合」载荷，看 auto 是否变 True / kw-time 是否出现。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
FIELDS = [(5, 2), (5, 24), (5, 6), (5, 8), (5, 31), (2, 1)]
COOKING = (2, 3, 6, 7)


def crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cook(p):
    return (p + crc16(p).to_bytes(2, "big")).hex()


def read(loc):
    return {(r.get("siid"), r.get("piid")): r.get("value") for r in loc.get_props(FIELDS)}


def fmt(f):
    return "ct=%s kwT=%s kwtime=%s auto=%s pt=%s st=%s" % (
        f.get((5, 2)), f.get((5, 6)), f.get((5, 24)), f.get((5, 8)), f.get((5, 31)), f.get((2, 1)))


def sm(loc, cd):
    return loc.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % cd}])


def base():
    return bytearray([0x01] * PLEN)


def put(p, a, b, val):
    p[a:b] = int(val).to_bytes(b - a, "big")


def run(loc, label, mut):
    p = base()
    put(p, 16, 17, 50)   # kw-temp 有效
    mut(p)
    try:
        code = sm(loc, cook(bytes(p))).get("code")
    except Exception as e:
        print("  %-40s EXC %s" % (label, e)); return
    time.sleep(0.6)
    f = read(loc)
    if f.get((2, 1)) in COOKING:
        loc.action(5, 2, []); time.sleep(0.8)
    mark = ""
    if f.get((5, 8)) is True:
        mark += "  <<< AUTO"
    if f.get((5, 24)) not in (0, None):
        mark += "  <<< kw-time=%s" % f.get((5, 24))
    if f.get((5, 31)) not in (0, None):
        mark += "  <<< power-total=%s" % f.get((5, 31))
    print("  %-40s code=%s %s%s" % (label, code, fmt(f), mark))


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s\n" % dev.ip)

    print("=== 组合结构（均含 byte16=50 有效保温温度）===")
    run(loc, "对照 仅temp", lambda p: None)
    run(loc, "auto@17", lambda p: put(p, 17, 18, 1))
    run(loc, "auto@17 + kwtime@18-19(BE120)", lambda p: (put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "auto@17 + kwtime@18-19(LE120)", lambda p: (put(p, 17, 18, 1), p.__setitem__(18, 120), p.__setitem__(19, 0)))
    run(loc, "kwtime@17-18 + auto@19", lambda p: (put(p, 17, 19, 120), put(p, 19, 20, 1)))
    run(loc, "sec0-1=2 + auto17 + kwtime18-19", lambda p: (put(p, 0, 2, 2), put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "stage2-3=2 + auto17 + kwtime18-19", lambda p: (put(p, 2, 4, 2), put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "tot4-5=2 + auto17 + kwtime18-19", lambda p: (put(p, 4, 6, 2), put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "hdr1,1,15 + auto17 + kwtime18-19", lambda p: (put(p, 0, 2, 1), put(p, 2, 4, 1), put(p, 4, 6, 15), put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "sec=1, stage=1, auto17, kwtime", lambda p: (put(p, 0, 2, 1), put(p, 2, 4, 1), put(p, 17, 18, 1), put(p, 18, 20, 120)))
    run(loc, "auto@20 + kwtime@21-22", lambda p: (put(p, 20, 21, 1), put(p, 21, 23, 120)))
    run(loc, "auto@15 + kwtime@17-18", lambda p: (put(p, 15, 16, 2), put(p, 17, 19, 120)))

    print("\n最终: %s" % fmt(read(loc)))


if __name__ == "__main__":
    main()
