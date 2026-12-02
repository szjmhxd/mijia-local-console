"""安静单字节扫描：用 set-menu(bell_00 不响铃) 装载 all-0x01 + 单字节=50，读可读字段定位保温字段。

基线 all-0x01 -> cook-total=61, kw-temp=1, kw-time=0, auto=False  (已实测)
对每个字节 off：payload=全0x01, payload[off]=50(0x32) -> set-menu -> 读字段
判读：
    kw-temp 1 -> 50        ==> 该字节是 kw-temp
    auto False -> True      ==> 该字节是 auto-keepwarm
    kw-time 0 -> 非0        ==> 该字节(或其邻字节)是 kw-time
    cook-total 61 -> 变     ==> 结构/时长字段
    status 离开 1           ==> 意外进入烹饪，立刻取消
全程 bell_00，不启动烹饪，不响铃。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
VAL = 50
FIELDS = [(5, 2), (5, 24), (5, 31), (5, 6), (5, 8), (2, 1)]
NAMES = {(5, 2): "cook-total", (5, 24): "kw-time", (5, 31): "power-total",
         (5, 6): "kw-temp", (5, 8): "auto", (2, 1): "status"}
COOKING = (2, 3, 6, 7)


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cook(payload: bytes) -> str:
    return (payload + crc16(payload).to_bytes(2, "big")).hex()


def read(loc):
    out = {}
    for r in loc.get_props(FIELDS):
        out[(r.get("siid"), r.get("piid"))] = r.get("value")
    return out


def fmt(f):
    return "ct=%s kwT=%s kwtime=%s auto=%s pt=%s st=%s" % (
        f.get((5, 2)), f.get((5, 6)), f.get((5, 24)), f.get((5, 8)),
        f.get((5, 31)), f.get((2, 1)))


def set_menu(loc, cd: str):
    return loc.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % cd}])


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    base_p = bytes([0x01] * PLEN)
    set_menu(loc, cook(base_p))
    time.sleep(0.7)
    base = read(loc)
    print("基线(all0x01): %s\n" % fmt(base))
    if base.get((2, 1)) in COOKING:
        print("意外烹饪，取消"); loc.action(5, 2, []); time.sleep(1)

    temp_hits, auto_hits, time_hits, struct_hits, rejected = [], [], [], [], []
    print("=== 扫描 (值=50) ===")
    for off in range(PLEN):
        p = bytearray([0x01] * PLEN)
        p[off] = VAL
        try:
            ret = set_menu(loc, cook(bytes(p)))
            code = ret.get("code")
        except Exception as e:
            rejected.append((off, str(e))); continue
        time.sleep(0.45)
        f = read(loc)
        if f.get((2, 1)) in COOKING:
            loc.action(5, 2, []); time.sleep(0.8)

        if code != 0:
            rejected.append((off, "code=%s" % code)); continue

        kt, ka, ktm, ct = f.get((5, 6)), f.get((5, 8)), f.get((5, 24)), f.get((5, 2))
        msg = ""
        if kt == VAL:
            temp_hits.append(off); msg += "  <<< kw-temp"
        if ka is True:
            auto_hits.append(off); msg += "  <<< auto"
        if ktm not in (0, None) and ktm != base.get((5, 24)):
            time_hits.append((off, ktm)); msg += "  <<< kw-time=%s" % ktm
        if ct != base.get((5, 2)):
            struct_hits.append((off, ct)); msg += "  [cook-total=%s]" % ct
        if msg:
            print("  字节%3d code=%s  %s%s" % (off, code, fmt(f), msg))
        if off % 25 == 24:
            print("  ... 进度 %d/%d" % (off + 1, PLEN))

    print("\n=== 汇总 ===")
    print("  kw-temp 命中字节:", temp_hits)
    print("  auto 命中字节:", auto_hits)
    print("  kw-time 命中:", time_hits)
    print("  结构/时长字节数:", len(struct_hits), "->", struct_hits[:20])
    print("  拒绝:", rejected[:10], "共%d" % len(rejected))
    print("  最终: %s" % fmt(read(loc)))


if __name__ == "__main__":
    main()
