"""用官方样例 cookScript（插件 oneFalseData）做基底，验证保温三字段可写。

背景：此前用全零/单字节扰动扫描失败，是因为破坏了 27+ 的段结构，
      设备不解析头部 -> auto/kw_time 读不回。官方样例段结构完整。

字段布局（逆自 RN 插件 cookProfile，索引 0..26）：
  [8:10]  duration      = b8*60+b9
  [14]    bit7 = order-cook 标志, 低7位 = 预约时长小时
  [15]    bit7 = auto-keepwarm, 低7位 = 预约时长分钟
  [16]    保温温度 kw-temp (45..85)
  [17:19] 保温时长 kw-time = b17*60+b18 (秒)
  [19]    火力 fire
  [27:]   段数据（不透明，必须保持原样）
尾部 2 字节 = CRC16-CCITT(前148字节) 大端。

通道：set-menu(siid5 aiid3, piid26) `info_<300hex>,bell_00`
      -> 静默装载、不响铃、不启动烹饪，解析结果写进可读字段。
"""

from __future__ import annotations

import io
import time

from devices import Registry

POT = "734633735"
PLEN = 148
FIELDS = [(5, 1), (5, 2), (5, 6), (5, 8), (5, 24), (5, 9), (5, 31)]
NAMES = {(5, 1): "menu-id", (5, 2): "cook-total", (5, 6): "kw-temp",
         (5, 8): "auto", (5, 24): "kw-time", (5, 9): "recipe-type",
         (5, 31): "power-total"}


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cook(payload: bytes) -> str:
    return (payload + crc16(payload).to_bytes(2, "big")).hex()


def official_payload() -> bytearray:
    s = io.open("_pot_main.bundle", encoding="utf-8", errors="replace").read()
    i = s.find("oneFalseData")
    j = s.find('cookScript:"', i) + 12
    k = s.find('"', j)
    return bytearray(bytes.fromhex(s[j:k])[:PLEN])


def read_fields(loc):
    out = {}
    for r in loc.get_props(FIELDS):
        out[(r.get("siid"), r.get("piid"))] = r.get("value")
    return out


def fmt(f):
    return " ".join("%s=%s" % (NAMES[k], f.get(k)) for k in FIELDS)


def set_menu(loc, cookdata: str):
    return loc.action(5, 3, [{"piid": 26, "value": "info_%s,bell_00" % cookdata}])


def send(label, loc, base, payload: bytearray):
    try:
        ret = set_menu(loc, cook(bytes(payload)))
        code = ret.get("code")
    except Exception as e:
        print("%-30s EXC %s" % (label, e))
        return None
    time.sleep(0.7)
    f = read_fields(loc)
    changed = {k: (base.get(k), f.get(k)) for k in FIELDS if f.get(k) != base.get(k)}
    print("%-30s code=%s  %s" % (label, code, fmt(f)))
    if changed:
        print("      <<< 变化: " + ", ".join(
            "%s:%s->%s" % (NAMES[k], a, b) for k, (a, b) in changed.items()))
    return f


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s" % dev.ip)

    base = read_fields(loc)
    print("基线: %s\n" % fmt(base))

    p0 = official_payload()
    print("样例头: dev=%d small=%d num=%d menu=%d type=%d dur=%ds auto=%d kwT=%d kwS=%d fire=%d"
          % (p0[0], p0[1], p0[2], int.from_bytes(p0[3:7], "big"), p0[7] & 15,
             p0[8] * 60 + p0[9], bool(p0[15] & 128), p0[16], p0[17] * 60 + p0[18], p0[19]))

    # 1) 原样装载（修正 CRC），验证样例能被完整解析
    send("V0 官方样例原样", loc, base, p0)

    # 2) 保温温度：50 -> 55
    p = official_payload(); p[16] = 55
    send("V1 kw-temp 50->55", loc, base, p)

    # 3) 保温时长：120s -> 300s (5min)
    p = official_payload(); p[17] = 0; p[18] = 0
    p[17] = 300 // 60; p[18] = 300 % 60
    send("V2 kw-time 120->300s", loc, base, p)

    # 4) 自动保温：关
    p = official_payload(); p[15] &= 0x7F
    send("V3 auto on->off", loc, base, p)

    # 5) 三者一起 + 保温温度取边界 85
    p = official_payload()
    p[16] = 85
    p[17] = 10; p[18] = 0          # 600s = 10min
    p[15] &= 0x7F                   # auto off
    send("V4 kwT=85 kw=600s auto=off", loc, base, p)

    print("\n最终: %s" % fmt(read_fields(loc)))


if __name__ == "__main__":
    main()
