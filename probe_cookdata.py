"""探测 cooking-start(siid=5, aiid=1) 的 cook-data(piid16) 格式。

策略：先喂明显非法/边界值，看设备返回的错误码是否随长度/内容变化。
    - 格式错通常返回参数错误码，且**不会**启动烹饪
    - 一旦 status 变成 2(烹饪中)，立刻 cancel，避免壶真的加热

只在壶处于保温/待机时跑；跑完保证壶回到非加热状态。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def status(loc) -> int:
    r = loc.get_props([(2, 1)])
    return r[0].get("value") if r else None


def read_kw(loc) -> dict:
    pairs = [(5, 6), (5, 8), (5, 24), (2, 1)]
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(pairs)}


def try_start(loc, label: str, value) -> None:
    st = status(loc)
    print("\n--- %s | cook-data=%r | 开始前 status=%s(%s)" % (
        label, value, st, STATUS.get(st, "?")))
    if st in (2, 3):
        print("    壶已在烹饪/预约，跳过")
        return
    try:
        ret = loc.action(5, 1, [{"piid": 16, "value": value}])
        print("    -> %s" % ret)
    except Exception as exc:
        print("    -> EXC %s" % exc)
        return
    time.sleep(1.2)
    st2 = status(loc)
    print("    1.2s 后 status=%s(%s)" % (st2, STATUS.get(st2, "?")))
    if st2 in (2, 3, 6, 7):
        print("    !! 已启动烹饪，立即取消")
        try:
            print("    cancel ->", loc.action(5, 2))
        except Exception as exc:
            print("    cancel EXC", exc)
        time.sleep(1.0)
        print("    取消后 status=%s(%s)" % (status(loc), STATUS.get(status(loc), "?")))


def main() -> None:
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()

    print("IP=%s" % dev.ip)
    print("初始状态:", read_kw(loc))

    # 先确保不在烹饪状态
    st = status(loc)
    if st in (2, 3, 6, 7):
        print("壶在烹饪中，先取消")
        loc.action(5, 2)
        time.sleep(1.5)

    # 1) 非法/边界值，观察错误码
    try_start(loc, "空串", "")
    try_start(loc, "单字符", "0")
    try_start(loc, "两字符", "00")
    try_start(loc, "8字符hex", "00000000")
    try_start(loc, "非hex", "zzzz")
    try_start(loc, "300个0", "0" * 300)

    print("\n=== 结束状态 ===", read_kw(loc))


if __name__ == "__main__":
    main()
