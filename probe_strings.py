"""探针：dump 养生壶的字符串类属性/动作返回，并验证保温参数本地写入是否真的生效。

用法: python probe_strings.py
只读为主；写入测试只动 (5,6) 保温温度，测完立刻改回原值。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from devices import Registry

BASE = Path(__file__).resolve().parent
POT = "734633735"


def main() -> None:
    reg = Registry()
    dev = reg.get(POT)
    if dev is None:
        print("找不到养生壶")
        return
    # 配置文件里的 IP 可能已被 DHCP 漂移，先强制同步一次
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s token=%s..." % (dev.ip, dev.token[:8]))

    # ---------- 1. 当前保温参数 ----------
    pairs = [(2, 1), (2, 4), (5, 4), (5, 6), (5, 7), (5, 8), (5, 10), (5, 24)]
    print("\n=== 当前属性 ===")
    for r in loc.get_props(pairs):
        print("  siid=%s piid=%s code=%s value=%r" % (r.get("siid"), r.get("piid"), r.get("code"), r.get("value")))

    # ---------- 2. 本地写入保温温度，看是否真生效 ----------
    print("\n=== 本地写入测试 (5,6) kw-temperature ===")
    before = { (r["siid"], r["piid"]): r.get("value") for r in loc.get_props([(5, 6)]) }
    old = before.get((5, 6))
    new = 55 if old != 55 else 60
    ret = loc.set_props([(5, 6, new)])
    print("  set ->", ret)
    time.sleep(0.6)
    after = loc.get_props([(5, 6)])
    print("  read back ->", after)
    got = after[0].get("value") if after else None
    print("  结果: %s" % ("真生效" if got == new else "假成功（写入被忽略）"))
    # 改回
    if got != old:
        loc.set_props([(5, 6, old)])
        time.sleep(0.3)
        print("  已还原为", loc.get_props([(5, 6)]))

    # ---------- 3. 字符串类动作 ----------
    print("\n=== get-setting (siid=5 aiid=7) -> piid19 ===")
    try:
        print("  ", loc.action(5, 7))
    except Exception as exc:
        print("  ERR", exc)

    print("\n=== get-inspection-data (siid=5 aiid=8) -> piid25 ===")
    try:
        print("  ", loc.action(5, 8))
    except Exception as exc:
        print("  ERR", exc)

    print("\n=== get-log-string (siid=5 aiid=9, in piid35=0) -> piid34 ===")
    try:
        print("  ", loc.action(5, 9, [{"piid": 35, "value": 0}]))
    except Exception as exc:
        print("  ERR", exc)

    # ---------- 4. 读不可读但可能可读的字符串属性 ----------
    print("\n=== 直接 get_properties 字符串属性（即使 access 为空也试试）===")
    for p in (16, 19, 20, 21, 22, 23, 26, 28, 29, 30, 34):
        try:
            r = loc.get_props([(5, p)])
            print("  piid=%-3s -> %s" % (p, r))
        except Exception as exc:
            print("  piid=%-3s ERR %s" % (p, exc))

    # ---------- 5. miIO.info ----------
    print("\n=== miIO.info ===")
    try:
        print("  ", json.dumps(loc.info(), ensure_ascii=False))
    except Exception as exc:
        print("  ERR", exc)


if __name__ == "__main__":
    main()
