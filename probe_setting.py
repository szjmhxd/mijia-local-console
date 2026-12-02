"""安静探测 set-setting(aiid6, in piid19)：是否是 app 写 auto/kw-time 的通道。
当前 get-setting = '01050101'。写入变体 -> 读回 + 读 kw 字段。不启动烹饪、不响铃。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
KW = [(5, 6), (5, 8), (5, 24)]


def kw(loc):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW)}


def get_setting(loc):
    try:
        r = loc.action(5, 7, [])
        for o in r.get("out", []):
            if o.get("piid") == 19:
                return o.get("value")
    except Exception as e:
        return "EXC:%s" % e
    return None


def set_setting(loc, val):
    return loc.action(5, 6, [{"piid": 19, "value": val}])


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)
    print("初始 get-setting=%r kw=%s\n" % (get_setting(loc), kw(loc)))

    variants = [
        "01050101",
        "01050100",
        "01010101",
        "01050001",
        "0105010101",
        "00050101",
        "010501010001",
        "ff050101",
    ]
    for v in variants:
        try:
            ret = set_setting(loc, v)
            code = ret.get("code")
        except Exception as e:
            print("  set %r -> EXC %s" % (v, e)); continue
        time.sleep(0.5)
        back = get_setting(loc)
        k = kw(loc)
        changed = ""
        if k.get((5, 8)) is True:
            changed += " <<<auto"
        if k.get((5, 24)) not in (0, None):
            changed += " <<<kw-time=%s" % k.get((5, 24))
        print("  set %-14r code=%s -> readback=%r kw=%s%s" % (v, code, back, k, changed))

    print("\n最终 get-setting=%r kw=%s" % (get_setting(loc), kw(loc)))


if __name__ == "__main__":
    main()
