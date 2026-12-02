"""二分定位 cook-data 里保温参数的字段偏移。

已确认格式：
    cook_data = payload(148 字节) + CRC16-CCITT(payload)
    CRC: init=0x0000, poly=0x1021, 不反转, 无 xorout, 大端
    hex 编码后 = 300 字符

探针值选择：
    kw_temp  原值 50  -> 用 1 探（变化明显）
    kw_time  原值 120 -> 用 1 探
    auto     原值 True -> 用 0 探（True->False 才可检测）

二分前提：目标字段落在子集内时 kw 会变成探针值（单调），成立。
若某次被设备拒绝(-9998)，记录并降级为该区间逐个扫。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
NFIELD = PLEN // 2          # 74 个 2 字节字段
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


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
            time.sleep(1.6)
        else:
            return


def fire(loc, payload: bytes):
    """发送 cook-data，返回 (是否被接受, 读回的 kw, status)。"""
    ensure_idle(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": build(payload)}])
    except Exception as exc:
        err = str(exc)
    time.sleep(0.9)
    after = kw(loc)
    s1 = status(loc)
    if s1 in COOKING:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.4)
    return err is None, after, s1, err


def payload_with(lo: int, hi: int, val: int) -> bytes:
    """字段 [lo, hi) 置为 val（2 字节大端），其余为 0。"""
    p = bytearray(PLEN)
    for i in range(lo, hi):
        p[i * 2:i * 2 + 2] = int(val).to_bytes(2, "big")
    return bytes(p)


def bisect(loc, name: str, probe_val: int, hit_fn) -> int | None:
    """二分找出使 hit_fn(kw) 为真的字段下标。返回字段号或 None。"""
    ok, after, s1, err = fire(loc, payload_with(0, NFIELD, probe_val))
    if not ok:
        print("  [%s] 全区间被拒: %s" % (name, err))
        return None
    if not hit_fn(after):
        print("  [%s] 全区间设为 %s 未命中 -> kw=%s，2 字节假设可能不成立" % (name, probe_val, after))
        return None
    print("  [%s] 全区间命中，开始二分 kw=%s" % (name, after))

    lo, hi = 0, NFIELD
    while hi - lo > 1:
        mid = (lo + hi) // 2
        ok, after, s1, err = fire(loc, payload_with(lo, mid, probe_val))
        if not ok:
            print("     [%s] [%d,%d) 被拒(%s)，跳过该半" % (name, lo, mid, err))
            lo = mid
            continue
        if hit_fn(after):
            print("     [%s] [%d,%d) 命中" % (name, lo, mid))
            hi = mid
        else:
            print("     [%s] [%d,%d) 未命中 -> 目标在右半" % (name, lo, mid))
            lo = mid
    print("  [%s] 定位到字段 %d (字符偏移 %d)" % (name, lo, lo * 4))
    return lo


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)
    print("起始 kw=%s status=%s" % (kw(loc), status(loc)))

    # sanity: CRC 仍有效
    ok, after, s1, err = fire(loc, bytes(PLEN))
    print("全零自检: %s kw=%s status=%s\n" % ("通过" if ok else "失败(" + str(err) + ")",
                                              after, STATUS.get(s1, s1)))

    print("=== 1. 保温温度 kw_temp (原值 50, 探针 1) ===")
    f_temp = bisect(loc, "kw_temp", 1, lambda k: k.get((5, 6)) == 1)

    print("\n=== 2. 保温时长 kw_time (原值 120, 探针 1) ===")
    f_time = bisect(loc, "kw_time", 1, lambda k: k.get((5, 24)) == 1)

    print("\n=== 3. 自动保温 auto (原值 True, 探针 0) ===")
    f_auto = bisect(loc, "auto", 0, lambda k: k.get((5, 8)) is False)

    print("\n=== 结果 ===")
    print("  kw_temp  字段 = %s" % f_temp)
    print("  kw_time  字段 = %s" % f_time)
    print("  auto     字段 = %s" % f_auto)
    print("  最终 kw=%s status=%s" % (kw(loc), STATUS.get(status(loc), status(loc))))


if __name__ == "__main__":
    main()
