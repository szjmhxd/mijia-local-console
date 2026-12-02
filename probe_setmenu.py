"""安静结构探测：用 set-menu(不启动烹饪、不响铃) 装载 cook-data，再读「可读食谱字段」当解析探针。

假设：set-menu 会解析 info_<CookData> 并把头部写进可读字段
      menu-id(5,1) / cook-total-time(5,2) / recipe-type(5,9) /
      power-total(5,31) / power-cur-pos(5,32) / p-cur-pos-time(5,33) /
      kw-total-time(5,24) / kw-temp(5,6) / auto(5,8)
  -> 只要某字段变非 0，就说明该头部字节被解析，且全程安静。

格式：info_ + 300字符 cook-data + ,bell_00   （bell_00 = 不响铃）
cook-data = payload(148B) + CRC16-CCITT(payload) 大端，hex=300字符
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
FIELDS = [(5, 1), (5, 2), (5, 9), (5, 24), (5, 31), (5, 32), (5, 33), (5, 6), (5, 8)]
NAMES = {(5, 1): "menu-id", (5, 2): "cook-total", (5, 9): "recipe-type",
         (5, 24): "kw-time", (5, 31): "power-total", (5, 32): "power-pos",
         (5, 33): "pos-time", (5, 6): "kw-temp", (5, 8): "auto"}


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cook(payload: bytes) -> str:
    return (payload + crc16(payload).to_bytes(2, "big")).hex()


def read_fields(loc):
    out = {}
    for r in loc.get_props(FIELDS):
        out[(r.get("siid"), r.get("piid"))] = r.get("value")
    return out


def fmt(f):
    return " ".join("%s=%s" % (NAMES[k], f.get(k)) for k in FIELDS)


def set_menu(loc, cookdata: str):
    return loc.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % cookdata}])


def mk(mut=None) -> bytes:
    p = bytearray(PLEN)
    if mut:
        mut(p)
    return bytes(p)


def put(p, a, b, val):
    p[a:b] = int(val).to_bytes(b - a, "big")


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    base = read_fields(loc)
    print("基线: %s\n" % fmt(base))

    variants = [
        ("V0 全零", mk()),
        ("V1 p0-1=1", mk(lambda p: put(p, 0, 2, 1))),
        ("V2 p2-3=1", mk(lambda p: put(p, 2, 4, 1))),
        ("V3 p4-5=1", mk(lambda p: put(p, 4, 6, 1))),
        ("V4 0-1/2-3/4-5 全=1", mk(lambda p: (put(p, 0, 2, 1), put(p, 2, 4, 1), put(p, 4, 6, 1)))),
        ("V5 p0-1=0x0100", mk(lambda p: put(p, 0, 2, 0x0100))),
        ("V6 头=1,1,15 + 其余0x01", mk(lambda p: (put(p, 0, 2, 1), put(p, 2, 4, 1),
                                            put(p, 4, 6, 15), p.__setitem__(slice(6, PLEN), b"\x01" * (PLEN - 6))))),
        ("V7 全0x01", mk(lambda p: p.__setitem__(slice(0, PLEN), b"\x01" * PLEN))),
        ("V8 头=1,2,30 + 0x01", mk(lambda p: (put(p, 0, 2, 1), put(p, 2, 4, 2),
                                            put(p, 4, 6, 30), p.__setitem__(slice(6, PLEN), b"\x01" * (PLEN - 6))))),
    ]

    for label, payload in variants:
        try:
            ret = set_menu(loc, cook(payload))
            code = ret.get("code")
        except Exception as e:
            print("%-24s EXC %s" % (label, e))
            continue
        time.sleep(0.7)
        f = read_fields(loc)
        changed = {k: (base.get(k), f.get(k)) for k in FIELDS if f.get(k) != base.get(k)}
        print("%-24s code=%s  %s" % (label, code, fmt(f)))
        if changed:
            ch = ", ".join("%s:%s->%s" % (NAMES[k], a, b) for k, (a, b) in changed.items())
            print("      <<< 变化: %s" % ch)

    print("\n最终: %s" % fmt(read_fields(loc)))


if __name__ == "__main__":
    main()
