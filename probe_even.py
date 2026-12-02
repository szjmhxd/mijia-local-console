"""补扫偶数字节偏移（奇数字节已在 probe_scan 覆盖）。

probe_scan 每次把字段 pos 写成 0x0037 -> 字节 2pos=0x00, 2pos+1=0x37。
所以「单个奇数字节=0x37、其余全 0」已测过，结果：只有字节 2-3、4-5 导致解析失败。
「单个偶数字节=0x37」从未测过。

判读（基线：全零配方 -> kw=(0,False,0)）：
    kw 变成含 55/True  -> 命中保温参数字段
    kw 变成 (50,True,240) -> 该字节受范围约束（解析失败 -> 回退固件默认）
    kw 仍为 (0,False,0)   -> 该字节被忽略
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}
ZERO = {(5, 6): 0, (5, 8): False, (5, 24): 0}
FALLBACK = {(5, 6): 50, (5, 8): True, (5, 24): 240}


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


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s 起始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    ok, after, s1, err = fire(loc, bytes(PLEN))
    print("基线(全零): %s kw=%s" % ("通过" if ok else "失败 " + str(err), after))
    if not ok or after != ZERO:
        print("基线不是 (0,False,0)，停止")
        return

    hits, constrained, ignored = [], [], []
    print("\n=== 扫描偶数字节 (值=0x37) ===")
    for off in range(0, PLEN, 2):
        p = bytearray(PLEN)
        p[off] = 0x37
        ok, after, s1, err = fire(loc, bytes(p))
        if not ok:
            print("  字节%3d 拒绝: %s" % (off, err))
            continue
        if after == ZERO:
            ignored.append(off)
        elif after == FALLBACK:
            constrained.append(off)
        else:
            hits.append((off, after))
            print("  *** 字节%3d -> kw=%s  <== 有变化" % (off, after))
        if off % 20 == 18:
            print("  ... 进度 %d/%d" % (off + 2, PLEN))

    print("\n=== 汇总 ===")
    print("  参数字段(有变化): %s" % hits)
    print("  受范围约束(回退默认): %s" % constrained)
    print("  被忽略的字节数: %d" % len(ignored))
    print("  最终 kw=%s status=%s" % (kw(loc), STATUS.get(status(loc), status(loc))))


if __name__ == "__main__":
    main()
