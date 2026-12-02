"""确定 cook-data(300 字符=150 字节) 的校验规则，并定位保温参数字段。

已知：
    全 '0'  300 字符 -> 接受，启动烹饪，且 kw_temp/auto/kw_time 全被清零
    任意含非 '0' 的串 -> -9998

假设：150 字节 = 74 个 2 字节字段 + 末 2 字节校验和（或 149+1）。
    M1 中间字段改 0x0037，不补校验 -> 若拒绝说明有校验和
    M2 同上 + 末尾补 sum(BE)   -> 若接受则校验和 = payload 字节求和(大端)
    M3 同上 + 末尾补 sum(LE)   -> 小端变体
    M4 中间字段改 + 末尾补字段值求和(BE)

一旦确认规则，自动扫描 74 个字段位置，找出哪个位置控制 kw_temp。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
N = 300                 # 字符数
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def kw(loc):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW)}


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


def mk(payload: bytes, ck: bytes) -> str:
    """payload + checksum 拼成 300 字符 hex 串。"""
    s = (payload + ck).hex()
    if len(s) > N:
        raise ValueError("超长 %d" % len(s))
    return s.ljust(N, "0")


def sum_be(payload: bytes) -> bytes:
    v = sum(payload) & 0xFFFF
    return v.to_bytes(2, "big")


def sum_le(payload: bytes) -> bytes:
    v = sum(payload) & 0xFFFF
    return v.to_bytes(2, "little")


def field_sum_be(payload: bytes) -> bytes:
    v = 0
    for i in range(0, len(payload) - 1, 2):
        v += int.from_bytes(payload[i:i + 2], "big")
    return (v & 0xFFFF).to_bytes(2, "big")


def attempt(loc, label, data, full=False):
    ensure_idle(loc)
    before = kw(loc)
    s0 = status(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": data}])
    except Exception as exc:
        err = str(exc)
    time.sleep(1.0)
    after = kw(loc)
    s1 = status(loc)
    started = s1 in COOKING
    if started:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.6)
    ok = err is None
    diff = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
    print("  %-34s %s  status %s->%s  kw变化=%s" % (
        label, "接受" if ok else "拒绝", STATUS.get(s0, s0), STATUS.get(s1, s1),
        diff if diff else "无"))
    return ok, diff, after


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s  初始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    # 字段位置 = 字符偏移（2 字节字段 -> 4 字符）
    def set_field(pos: int, val: int, ck_fn) -> str:
        payload = bytearray(N // 2 - 2)          # 148 字节 payload
        payload[pos * 2:pos * 2 + 2] = val.to_bytes(2, "big")
        return mk(bytes(payload), ck_fn(bytes(payload)))

    def plain_field(pos: int, val: int) -> str:
        payload = bytearray(N // 2 - 2)
        payload[pos * 2:pos * 2 + 2] = val.to_bytes(2, "big")
        return mk(bytes(payload), b"\x00\x00")

    print("\n=== 第一步：校验规则 ===")
    # M1 不补校验（对照）
    ok_m1, _, _ = attempt(loc, "M1 字段25=0x0037 无校验", plain_field(25, 0x0037))
    # M2 补 sum(payload) 大端
    ok_m2, _, _ = attempt(loc, "M2 +sum字节BE", set_field(25, 0x0037, sum_be))
    # M3 补 sum(payload) 小端
    ok_m3, _, _ = attempt(loc, "M3 +sum字节LE", set_field(25, 0x0037, sum_le))
    # M4 补 字段值求和 大端
    ok_m4, _, _ = attempt(loc, "M4 +sum字段值BE", set_field(25, 0x0037, field_sum_be))
    # M5 全零但校验非零（反向验证）
    payload0 = bytes(N // 2 - 2)
    ok_m5, _, _ = attempt(loc, "M5 全零payload+校验0x0037", mk(payload0, b"\x00\x37"))

    rule = None
    if ok_m2:
        rule = sum_be
        print("  -> 校验和 = payload 字节求和, 大端")
    elif ok_m3:
        rule = sum_le
        print("  -> 校验和 = payload 字节求和, 小端")
    elif ok_m4:
        rule = field_sum_be
        print("  -> 校验和 = 字段值求和, 大端")
    elif ok_m1:
        rule = lambda p: b"\x00\x00"
        print("  -> 无校验和（M1 被接受）")
    else:
        print("  -> 全部被拒，规则未确定，停止")
        return

    if not ok_m1 and rule is not None:
        print("  （M1 被拒 + M2~M4 某个被接受 => 确认存在校验和）")

    # M5 若被拒，说明校验必须匹配（反向确认）
    print("  M5 反向验证：%s" % ("校验确实参与" if not ok_m5 else "校验似乎不参与"))

    print("\n=== 第二步：扫描字段位置（找 kw_temp）===")
    hit = None
    for pos in range(74):
        data = set_field(pos, 0x0037, rule)     # 0x0037 = 55
        ok, diff, after = attempt(loc, "字段%2d (字符%3d) = 0x0037" % (pos, pos * 4), data)
        if ok and after.get((5, 6)) == 55:
            print("  *** 命中 kw_temp 字段位置 = %d ***" % pos)
            hit = pos
            break
        if not ok:
            print("      （该位置被拒，跳过）")

    print("\n最终 kw=%s status=%s" % (kw(loc), status(loc)))
    if hit is None:
        print("未找到 kw_temp 字段")


if __name__ == "__main__":
    main()
