"""只读挖掘：日志 / setting / inspection / 可读食谱字段 —— 不发 cook-data、不响铃、不改参数。

目的：找一个「真实食谱 cook-data 样本」或推断其结构。
  - get-log-string(aiid9, in piid35, out piid34)：flash 错误日志，可能含食谱/运行记录
  - get-setting(aiid7, out piid19)
  - get-inspection-data(aiid8, out piid25)
  - 可读食谱字段：menu-id(5,1) cook-total-time(5,2) left-time(5,3)
                 recipe-type(5,9) kw-total-time(5,24) power-total(5,31)
                 power-cur-pos(5,32) p-cur-pos-time(5,33) temperature(5,4)
                 status(2,1) cook-mode(2,3)
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
STATUS = {1: "空闲", 2: "加热中", 3: "预约中", 4: "保温中",
          5: "离壶空闲", 6: "离壶加热", 7: "离壶预约", 8: "离壶保温",
          9: "故障", 10: "升级中", 11: "烹饪完成"}

READ = [(2, 1), (2, 3), (5, 1), (5, 2), (5, 3), (5, 4), (5, 9),
        (5, 24), (5, 31), (5, 32), (5, 33), (5, 6), (5, 8)]


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    print("\n=== 可读食谱 / 状态字段 ===")
    for r in loc.get_props(READ):
        print("  (%s,%s) code=%s value=%r" % (
            r.get("siid"), r.get("piid"), r.get("code"), r.get("value")))

    st = None
    for r in loc.get_props([(2, 1)]):
        st = r.get("value")
    print("  status=%s (%s)" % (st, STATUS.get(st, st)))

    print("\n=== get-setting (aiid7 -> piid19) ===")
    try:
        print("  ", loc.action(5, 7, []))
    except Exception as e:
        print("   EXC", e)

    print("\n=== get-inspection-data (aiid8 -> piid25) ===")
    try:
        print("  ", loc.action(5, 8, []))
    except Exception as e:
        print("   EXC", e)

    print("\n=== get-log-string (aiid9, in piid35, out piid34) 索引 0..15 ===")
    for idx in range(16):
        try:
            ret = loc.action(5, 9, [{"piid": 35, "value": idx}])
            print("  idx=%2d -> %s" % (idx, ret))
        except Exception as e:
            print("  idx=%2d EXC %s" % (idx, e))
        time.sleep(0.15)

    print("\n完成（全程只读，未发 cook-data）")


if __name__ == "__main__":
    main()
