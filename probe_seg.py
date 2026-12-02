"""安静扫描 value=3（段数范围 1~3）：找 power-total / 解锁 keepwarm 段，进而读 auto、kw-time。

基线 all0x01 -> cook-total=61, kw-temp=1(字节16), kw-time=0, auto=False, power-total=0
value=0/50 均未触发 auto/kw-time/power-total -> 它们被「段结构」门控。
本脚本：逐字节置 3（火力段数合法值），看 power-total 是否出现、auto/kw-time 是否解锁。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
FIELDS = [(5, 2), (5, 24), (5, 6), (5, 8), (5, 31), (5, 32), (5, 33), (2, 1)]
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
    return "ct=%s kwT=%s kwtime=%s auto=%s pt=%s ppos=%s ptime=%s st=%s" % (
        f.get((5, 2)), f.get((5, 6)), f.get((5, 24)), f.get((5, 8)),
        f.get((5, 31)), f.get((5, 32)), f.get((5, 33)), f.get((2, 1)))


def sm(loc, cd):
    return loc.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % cd}])


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    sm(loc, cook(bytes([0x01] * PLEN)))
    time.sleep(0.7)
    base = read(loc)
    print("基线: %s\n" % fmt(base))

    pt_hits, auto_hits, time_hits, struct_hits, rej = [], [], [], [], []
    print("=== value=3 扫描 ===")
    for off in range(PLEN):
        p = bytearray([0x01] * PLEN)
        p[off] = 3
        try:
            code = sm(loc, cook(bytes(p))).get("code")
        except Exception as e:
            rej.append((off, str(e))); continue
        time.sleep(0.45)
        f = read(loc)
        if f.get((2, 1)) in COOKING:
            loc.action(5, 2, []); time.sleep(0.8)
        if code != 0:
            rej.append((off, "code=%s" % code)); continue

        msg = ""
        if f.get((5, 31)) not in (0, None):
            pt_hits.append((off, f.get((5, 31)))); msg += "  <<< power-total=%s" % f.get((5, 31))
        if f.get((5, 8)) is True:
            auto_hits.append(off); msg += "  <<< auto=True"
        if f.get((5, 24)) not in (0, None):
            time_hits.append((off, f.get((5, 24)))); msg += "  <<< kw-time=%s" % f.get((5, 24))
        if f.get((5, 32)) not in (0, None) or f.get((5, 33)) not in (0, None):
            msg += "  [ppos=%s ptime=%s]" % (f.get((5, 32)), f.get((5, 33)))
        if f.get((5, 2)) != base.get((5, 2)):
            struct_hits.append((off, f.get((5, 2)))); msg += "  [ct=%s]" % f.get((5, 2))
        if f.get((5, 6)) != base.get((5, 6)):
            msg += "  [kwT=%s]" % f.get((5, 6))
        if msg:
            print("  字节%3d %s%s" % (off, fmt(f), msg))
        if off % 25 == 24:
            print("  ... %d/%d" % (off + 1, PLEN))

    print("\n=== 汇总 ===")
    print("  power-total 命中:", pt_hits)
    print("  auto 命中:", auto_hits)
    print("  kw-time 命中:", time_hits)
    print("  结构变化:", struct_hits[:20], "共%d" % len(struct_hits))
    print("  拒绝:", rej[:8])
    print("  最终: %s" % fmt(read(loc)))


if __name__ == "__main__":
    main()
