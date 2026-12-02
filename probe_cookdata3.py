"""判别 cook-data 的校验规则 + 找出保温参数字段位置。

已知（空闲态）：
    ""        -> code=0, status=11 (瞬时完成，不加热)
    "0"*8     -> code=0, status=2  (启动烹饪)
    "0"*16    -> code=0, status=2
    "0"*300   -> code=0, status=2，并把 kw_temp/auto/kw_time 清零
    "7"*8     -> -9998
    "7"*300   -> -9998
    "37"*150  -> -9998

判别逻辑（4 字节 b0b1b2b3）：
    T1 "01010102"  仅「范围合法、无校验和」能接受
    T2 "01010103"  sum(b0..b2)=3 == b3，「求和校验」能接受
    T3 "01010101"  xor(b0..b2)=1 == b3，「异或校验」能接受
    T4 "01000000"+0*292  单字节非零，位于首字节（150 字节串）
    T5 "0"*298+"01"      单字节非零，位于末字节

每次 start 后 1.2s 读参数，进入烹饪态立刻 cancel（壶是烧水设备，短时加热无害）。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}

# 所有可读属性，用来观察 cook-data 到底改了哪些字段
READABLE = [
    (2, 1), (2, 2), (2, 3), (2, 4),
    (5, 1), (5, 2), (5, 3), (5, 4), (5, 5), (5, 6), (5, 7), (5, 8),
    (5, 9), (5, 10), (5, 11), (5, 12), (5, 18), (5, 24), (5, 27),
    (5, 31), (5, 32), (5, 33), (5, 36), (5, 39),
]


def rd(loc, pairs):
    out = {}
    try:
        for x in loc.get_props(pairs):
            if x.get("code") == 0:
                out[(x["siid"], x["piid"])] = x.get("value")
    except Exception as exc:
        out["ERR"] = str(exc)
    return out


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


def run(loc, label, data, full=False):
    ensure_idle(loc)
    before = rd(loc, READABLE) if full else rd(loc, KW)
    s0 = status(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": data}])
    except Exception as exc:
        err = str(exc)
    time.sleep(1.2)
    after = rd(loc, READABLE) if full else rd(loc, KW)
    s1 = status(loc)
    started = s1 in COOKING
    if started:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.8)
    tag = "接受" if err is None else "拒绝"
    print("\n[%s] %s len=%d  status %s(%s)->%s(%s)" % (
        label, tag, len(data), s0, STATUS.get(s0, "?"), s1, STATUS.get(s1, "?")))
    if err:
        print("    %s" % err)
    if full:
        diff = {k: (before.get(k), after.get(k)) for k in set(before) | set(after)
                if before.get(k) != after.get(k)}
        print("    字段变化: %s" % (diff if diff else "无"))
    else:
        diff = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
        print("    kw变化: %s  (before=%s after=%s)" % (diff if diff else "无", before, after))
    if started:
        print("    [已取消] status=%s" % status(loc))
    return err is None, s1, after


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    base = rd(loc, READABLE)
    print("\n=== 基线可读字段 ===")
    NAMES = {(2, 1): "status", (2, 2): "fault", (2, 3): "cook-mode", (2, 4): "left-time",
             (5, 1): "menu-id", (5, 2): "cook-total", (5, 3): "left-time", (5, 4): "temp",
             (5, 5): "kw-left", (5, 6): "kw-temp", (5, 7): "ctrl-temp", (5, 8): "auto-kw",
             (5, 9): "recipe-type", (5, 10): "power", (5, 11): "pre-left", (5, 12): "custom-flag",
             (5, 18): "cook-mode", (5, 24): "kw-total", (5, 27): "time-dif",
             (5, 31): "power-total", (5, 32): "power-pos", (5, 33): "pos-time",
             (5, 36): "cur-left", (5, 39): "new-index"}
    for k in READABLE:
        if k in base:
            print("    %-10s %s.%s = %r" % (NAMES.get(k, "?"), k[0], k[1], base[k]))

    print("\n=== 校验规则判别 ===")
    run(loc, "T1 范围合法", "01010102")
    run(loc, "T2 sum校验", "01010103")
    run(loc, "T3 xor校验", "01010101")
    run(loc, "T4 首字节非零", "01" + "0" * 298)
    run(loc, "T5 末字节非零", "0" * 298 + "01")
    run(loc, "T6 末两字节", "0" * 296 + "0101")

    print("\n=== 最终状态 ===")
    fin = rd(loc, READABLE)
    for k in READABLE:
        if k in fin and fin.get(k) != base.get(k):
            print("    %-10s %r -> %r" % (NAMES.get(k, "?"), base.get(k), fin.get(k)))
    print("    status=%s(%s)" % (status(loc), STATUS.get(status(loc), "?")))


if __name__ == "__main__":
    main()
