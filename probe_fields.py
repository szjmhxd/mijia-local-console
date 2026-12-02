"""扫描 cook-data 字段布局，定位保温温度 / 自动保温 / 保温时长。

已确认格式：
    cook_data = payload(148 字节) + CRC16-CCITT(payload)
    CRC: init=0x0000, poly=0x1021, 不反转, 无 xorout, 大端 2 字节
    整体 hex 编码 = 300 字符
    （全零 payload 的 CRC = 0000，所以 "0"*300 是合法串 —— 与实测吻合）

扫描方式：把某个 2 字节字段置为目标值，其余为 0，看 kw_* 是否变化。
    - 时长字段保持 0 -> 设备瞬时完成(status=11)，不会真的烧水
    - 进入烹饪态立刻 cancel
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148                       # payload 字节数
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}


def crc16_ccitt(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build(payload: bytes) -> str:
    assert len(payload) == PLEN
    ck = crc16_ccitt(payload).to_bytes(2, "big")
    return (payload + ck).hex()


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
            time.sleep(1.8)
        else:
            return


def send(loc, data) -> tuple[bool, dict, int | None]:
    ensure_idle(loc)
    before = kw(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": data}])
    except Exception as exc:
        err = str(exc)
    time.sleep(0.9)
    after = kw(loc)
    s1 = status(loc)
    if s1 in COOKING:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.4)
    return err is None, after, s1


def set_field(pos: int, val: int) -> str:
    p = bytearray(PLEN)
    p[pos * 2:pos * 2 + 2] = int(val).to_bytes(2, "big")
    return build(bytes(p))


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s 初始 kw=%s status=%s" % (dev.ip, kw(loc), status(loc)))

    # 先确认 CRC 仍有效
    ok, after, s1 = send(loc, build(bytes(PLEN)))
    print("全零自检: %s kw=%s status=%s\n" % ("通过" if ok else "失败", after, STATUS.get(s1, s1)))

    print("=== 扫描 2 字节大端字段，目标值 0x0037(55) ===")
    hits = []
    for pos in range(PLEN // 2):
        ok, after, s1 = send(loc, set_field(pos, 55))
        tag = "接受" if ok else "拒绝"
        mark = ""
        if ok and after.get((5, 6)) == 55:
            mark = "  <<< kw_temp 命中"
            hits.append(pos)
        if ok and after.get((5, 8)) is True:
            mark += "  <<< auto=True"
        if ok and after.get((5, 24)) not in (0, None):
            mark += "  <<< kw_time=%s" % after.get((5, 24))
        if ok or mark:
            print("  字段%2d (字符%3d) = 55 -> %s kw=%s status=%s%s" % (
                pos, pos * 4, tag, after, STATUS.get(s1, s1), mark))
        if pos % 10 == 9:
            print("  ... 进度 %d/%d" % (pos + 1, PLEN // 2))

    print("\n2字节命中: %s" % hits)

    # 若 2 字节没命中，试 1 字节字段
    if not hits:
        print("\n=== 改扫 1 字节字段，目标 0x37(55) ===")
        for off in range(PLEN):
            p = bytearray(PLEN)
            p[off] = 0x37
            ok, after, s1 = send(loc, build(bytes(p)))
            if ok and after.get((5, 6)) == 55:
                print("  字节偏移 %d 命中 kw_temp" % off)
                hits.append(("byte", off))
            if off % 20 == 19:
                print("  ... 进度 %d/%d" % (off + 1, PLEN))

    print("\n最终 kw=%s status=%s" % (kw(loc), STATUS.get(status(loc), status(loc))))


if __name__ == "__main__":
    main()
