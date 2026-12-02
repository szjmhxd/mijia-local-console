"""线性扫描 cook-data 字段，定位 kw_temp / kw_time / auto_keepwarm。

基线：payload 全 0 -> 实测 kw = (0, False, 0)，确定。
扫描：第 i 个 2 字节字段置 55(0x0037)，其余为 0。
    - kw_temp  -> 55  => 命中温度字段
    - kw_time  -> 55  => 命中时长字段
    - auto     -> True => 命中开关字段（非零视为真）
    - 被设备拒绝(-9998) => 记录，稍后用 1 重试（bool 字段可能不接受 55）

命中后立刻把 50/True/120 写回去验证。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
NFIELD = PLEN // 2
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}
BASE = {(5, 6): 0, (5, 8): False, (5, 24): 0}


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build(payload: bytes) -> str:
    return (payload + crc16(payload).to_bytes(2, "big")).hex()


def kw(loc):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW)}


def status(loc):
    r = loc.get_props([(2, 1)])
    return r[0].get("value") if r else None


def ensure_idle(loc):
    for _ in range(5):
        s = status(loc)
        if s in COOKING or s == 4:
            try:
                loc.action(5, 2)
            except Exception:
                pass
            time.sleep(1.5)
        else:
            return


def fire(loc, payload: bytes):
    ensure_idle(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": build(payload)}])
    except Exception as exc:
        err = str(exc)
    time.sleep(0.85)
    after = kw(loc)
    s1 = status(loc)
    if s1 in COOKING:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.3)
    return err is None, after, s1, err


def field_payload(pos: int, val: int) -> bytes:
    p = bytearray(PLEN)
    p[pos * 2:pos * 2 + 2] = int(val).to_bytes(2, "big")
    return bytes(p)


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s 起始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    # 基线
    ok, after, s1, err = fire(loc, bytes(PLEN))
    print("基线(全零): %s kw=%s status=%s" % ("通过" if ok else "失败 " + str(err),
                                              after, STATUS.get(s1, s1)))
    if not ok:
        print("基线失败，停止")
        return

    hits = {"temp": [], "time": [], "auto": []}
    rejects = []

    print("\n=== 扫描 %d 个 2 字节字段 (值=55) ===" % NFIELD)
    for pos in range(NFIELD):
        ok, after, s1, err = fire(loc, field_payload(pos, 55))
        if not ok:
            rejects.append(pos)
            print("  字段%2d 拒绝: %s" % (pos, err))
            continue
        if after == BASE:
            continue
        tags = []
        if after.get((5, 6)) == 55:
            hits["temp"].append(pos)
            tags.append("kw_temp=55")
        if after.get((5, 24)) == 55:
            hits["time"].append(pos)
            tags.append("kw_time=55")
        if after.get((5, 8)) is True:
            hits["auto"].append(pos)
            tags.append("auto=True")
        other = {k: (BASE.get(k), after.get(k)) for k in BASE
                 if after.get(k) != BASE.get(k) and k not in
                 [(5, 6), (5, 8), (5, 24)]}
        print("  字段%2d (字符%3d) -> kw=%s  %s%s" % (
            pos, pos * 4, after, " ".join(tags), (" 其他" + str(other)) if other else ""))

    print("\n=== 被拒绝的字段（可能不接受 55，用 1 重试）===")
    for pos in rejects:
        ok, after, s1, err = fire(loc, field_payload(pos, 1))
        tags = []
        if ok:
            if after.get((5, 6)) == 1:
                hits["temp"].append(pos); tags.append("kw_temp=1")
            if after.get((5, 24)) == 1:
                hits["time"].append(pos); tags.append("kw_time=1")
            if after.get((5, 8)) is True:
                hits["auto"].append(pos); tags.append("auto=True")
        print("  字段%2d 重试1 -> %s %s" % (pos, "接受" if ok else "仍拒绝", " ".join(tags)))

    print("\n=== 结果 ===")
    print("  kw_temp 字段: %s" % hits["temp"])
    print("  kw_time 字段: %s" % hits["time"])
    print("  auto    字段: %s" % hits["auto"])
    print("  最终 kw=%s status=%s" % (kw(loc), STATUS.get(status(loc), status(loc))))


if __name__ == "__main__":
    main()
