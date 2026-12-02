"""探测 cook-data(piid16) 的编码方式与字段位置。

背景：300 个 '0' 会把 kw_temp/auto_keepwarm/kw_time 清零，说明这些参数就在 cook-data 里。
目标：分清是 ASCII 还是 hex 编码，并定位字段偏移，最终把参数设回 55/True/481。

安全：每次 start 后 1.3s 读参数，若进入烹饪态立刻 cancel。短数据（<=8字符）实测
不会启动加热（status=11），是零风险的实验手段，优先用它。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
COOKING = (2, 3, 6, 7)
KW_PAIRS = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def kw(loc) -> dict:
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW_PAIRS)}


def status(loc):
    r = loc.get_props([(2, 1)])
    return r[0].get("value") if r else None


def ensure_idle(loc) -> None:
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


def run(loc, label: str, data: str) -> None:
    ensure_idle(loc)
    before = kw(loc)
    s0 = status(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": data}])
    except Exception as exc:
        err = str(exc)
    time.sleep(1.3)
    after = kw(loc)
    s1 = status(loc)
    started = s1 in COOKING
    if started:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.8)
    print("\n[%s] len=%d" % (label, len(data)))
    print("   start status=%s(%s) -> %s(%s)" % (s0, STATUS.get(s0, "?"), s1, STATUS.get(s1, "?")))
    if err:
        print("   ERR %s" % err)
    changed = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
    print("   kw before=%s" % before)
    print("   kw after =%s" % after)
    print("   变化=%s%s" % (changed if changed else "无", "  [启动了烹饪]" if started else ""))
    if started:
        print("   取消后 status=%s" % status(loc))


def main() -> None:
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s  初始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    # 1) 短数据：确认是否不启动加热且能改参数（零风险实验手段）
    run(loc, "短-空串", "")
    run(loc, "短-8个0", "0" * 8)
    run(loc, "短-8个7", "7" * 8)
    run(loc, "短-16个0", "0" * 16)

    # 2) 编码判定：300 字符下 ASCII '7'(0x37=55) vs hex "37"
    run(loc, "ASCII全'7'", "7" * 300)
    run(loc, "hex全'37'", "37" * 150)

    print("\n=== 最终 kw=%s status=%s(%s) ===" % (kw(loc), status(loc), STATUS.get(status(loc), "?")))


if __name__ == "__main__":
    main()
