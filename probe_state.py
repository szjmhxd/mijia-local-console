"""验证 cooking-start 报 -9998 是否因为壶处于保温中（状态依赖），以及空闲时本地写入是否生效。

流程：
1. 记录当前保温参数（kw_temp / auto_keepwarm / kw_time）
2. 取消保温 -> 壶回到空闲
3. 空闲态重试 set_properties (5,6) 看是否真写进去
4. 空闲态重试 cooking-start 各种 cook-data
5. 无论结果如何，最后把保温模式重新启动（恢复用户原状态）
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def g(loc, pairs):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(pairs)}


def st(loc):
    v = g(loc, [(2, 1)]).get((2, 1))
    return v


def main() -> None:
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()

    KW = [(5, 6), (5, 8), (5, 24)]
    print("IP=%s" % dev.ip)
    print("初始:", g(loc, KW + [(2, 1), (2, 4)]))

    # 1) 取消保温
    if st(loc) in (2, 3, 4, 6, 7, 8):
        print("\n取消当前状态 ->", loc.action(5, 2))
        time.sleep(2.0)
    print("取消后 status=%s(%s)" % (st(loc), STATUS.get(st(loc), "?")))

    # 2) 空闲态写入测试
    print("\n=== 空闲态 set_properties (5,6) ===")
    old = g(loc, [(5, 6)]).get((5, 6))
    target = 60 if old != 60 else 70
    print("  old=%s target=%s" % (old, target))
    print("  set ->", loc.set_props([(5, 6, target)]))
    time.sleep(0.8)
    print("  read ->", g(loc, [(5, 6)]))
    print("  -> %s" % ("真生效" if g(loc, [(5, 6)]).get((5, 6)) == target else "仍假成功"))
    if g(loc, [(5, 6)]).get((5, 6)) != old:
        loc.set_props([(5, 6, old)])
        time.sleep(0.4)
        print("  已还原 ->", g(loc, [(5, 6)]))

    # 3) 空闲态 cooking-start
    print("\n=== 空闲态 cooking-start ===")
    for label, val in [
        ("空串", ""),
        ("00000000", "00000000"),
        ("300个0", "0" * 300),
        ("info_CookData 前缀", '"info_CookData","bell_00"'),
    ]:
        print("\n--- %s %r" % (label, val[:60]))
        try:
            print("  ->", loc.action(5, 1, [{"piid": 16, "value": val}]))
        except Exception as exc:
            print("  -> EXC", exc)
        time.sleep(1.0)
        s = st(loc)
        print("  status=%s(%s)" % (s, STATUS.get(s, "?")))
        if s in (2, 3, 6, 7):
            print("  !! 启动了，取消 ->", loc.action(5, 2))
            time.sleep(1.5)
            break

    # 4) 对照组：siid=2 aiid=1 start-cook 只传 mode（这个已知可用）
    print("\n=== 对照 siid=2 aiid=1 start-cook(mode=5 保温) ===")
    if st(loc) not in (2, 3):
        try:
            print("  ->", loc.action(2, 1, [5]))
            time.sleep(2.0)
            s = st(loc)
            print("  status=%s(%s)" % (s, STATUS.get(s, "?")))
            if s in (2, 3, 4, 6, 7, 8):
                print("  参数:", g(loc, KW + [(2, 4)]))
                print("  取消 ->", loc.action(5, 2))
                time.sleep(1.5)
        except Exception as exc:
            print("  -> EXC", exc)

    print("\n=== 最终状态 ===", g(loc, KW + [(2, 1)]))


if __name__ == "__main__":
    main()
