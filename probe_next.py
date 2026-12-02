"""判别 cook-data 的头部结构 + 试 set-menu 文档格式。

已知：
    payload 全 0            -> 接受, kw=(0,False,0)   [空配方 -> 参数清零]
    字节2-3 或 4-5 = 0x0037 -> 接受, kw=(50,True,240) [解析失败 -> 回退固件默认]
    其余 2 字节字段 = 0x0037 -> kw 不变 (0,False,0)

假设：bytes0-1=?, bytes2-3=段数/长度, bytes4-5=总时长/长度，
      只有段数>0 时才去读后面的段数据与保温参数。

测试（每个都读 kw + status，判断是「解析成功」还是「回退默认 50/True/240」）：
    T1 bytes6..147 = 0x37, 头部 0..5 = 0
    T2 bytes2-3 = 1, 其余 0
    T3 bytes2-3 = 1, bytes6..147 = 0x37
    T4 bytes0-1 = 1, 其余 0
    T5 bytes4-5 = 1, 其余 0

另：set-menu(siid=5,aiid=3,piid26) 文档格式 `info_<CookData300>,bell_<aa>`，
    不启动烹饪，可能不响。试它能否改 kw。
"""

from __future__ import annotations

import time

from devices import Registry

POT = "734633735"
PLEN = 148
COOKING = (2, 3, 6, 7)
KW = [(5, 6), (5, 8), (5, 24)]
STATUS = {1: "空闲", 2: "烹饪中", 3: "预约中", 4: "保温中", 11: "烹饪完成"}
FALLBACK = {(5, 6): 50, (5, 8): True, (5, 24): 240}
ZERO = {(5, 6): 0, (5, 8): False, (5, 24): 0}


def crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build(payload: bytes) -> str:
    return (payload + crc16(payload).to_bytes(2, "big")).hex()


def kw(loc):
    return {(x["siid"], x["piid"]): x.get("value") for x in loc.get_props(KW)}


def status(loc):
    r = loc.get_props([(2, 1)])
    return r[0].get("value") if r else None


def ensure_idle(loc):
    for _ in range(5):
        s = status(loc)
        if s in COOKING or s == 4:
            try:
                loc.action(5, 2)
            except Exception:
                pass
            time.sleep(1.5)
        else:
            return


def verdict(after):
    if after == ZERO:
        return "空配方(参数清零)"
    if after == FALLBACK:
        return "解析失败->回退默认"
    return "有变化!"


def fire(loc, payload: bytes, label: str):
    ensure_idle(loc)
    err = None
    try:
        loc.action(5, 1, [{"piid": 16, "value": build(payload)}])
    except Exception as exc:
        err = str(exc)
    time.sleep(0.85)
    after = kw(loc)
    s1 = status(loc)
    if s1 in COOKING:
        try:
            loc.action(5, 2)
        except Exception:
            pass
        time.sleep(1.3)
    print("  %-34s %s  kw=%s  %s" % (
        label, "接受" if err is None else "拒绝(" + str(err) + ")",
        after, verdict(after) if err is None else ""))
    return err is None, after


def mk(mut) -> bytes:
    p = bytearray(PLEN)
    mut(p)
    return bytes(p)


def put(p, a: int, b: int, val: int) -> None:
    """把字节 [a, b) 写成 2 字节大端的 val（仅用于 b-a==2）。"""
    p[a:b] = int(val).to_bytes(b - a, "big") if b - a > 1 else bytes([val])


def main():
    reg = Registry()
    dev = reg.get(POT)
    reg._ip_refreshed_at = 0.0
    reg.refresh_ip(dev)
    dev._local = None
    loc = dev._local_client()
    print("IP=%s 起始 kw=%s status=%s\n" % (dev.ip, kw(loc), status(loc)))

    print("=== 头部结构判别 ===")
    fire(loc, mk(lambda p: p.__setitem__(slice(6, PLEN), b"\x37" * (PLEN - 6))),
         "T1 头6字节=0, 其余0x37")
    fire(loc, mk(lambda p: put(p, 2, 4, 1)), "T2 段数(bytes2-3)=1")
    fire(loc, mk(lambda p: (put(p, 2, 4, 1),
                            p.__setitem__(slice(6, PLEN), b"\x37" * (PLEN - 6)))),
         "T3 段数=1 + 其余0x37")
    fire(loc, mk(lambda p: put(p, 0, 2, 1)), "T4 bytes0-1=1")
    fire(loc, mk(lambda p: put(p, 4, 6, 1)), "T5 bytes4-5=1")
    fire(loc, mk(lambda p: put(p, 2, 4, 2)), "T6 段数=2")
    fire(loc, mk(lambda p: put(p, 4, 6, 2)), "T7 bytes4-5=2")
    fire(loc, mk(lambda p: put(p, 0, 2, 2)), "T8 bytes0-1=2")

    print("\n=== set-menu 文档格式 (siid=5 aiid=3 piid26) ===")
    ensure_idle(loc)
    before = kw(loc)
    for label, val in [
        ("M1 info_+0*300+bell_00", 'info_' + "0" * 300 + ',bell_00'),
        ("M2 info_+0*300+bell_01", 'info_' + "0" * 300 + ',bell_01'),
        ("M3 info_+0*300", 'info_' + "0" * 300),
        ("M4 0*300", "0" * 300),
    ]:
        try:
            ret = loc.action(5, 3, [{"piid": 26, "value": val}])
            print("  %-26s -> %s" % (label, ret))
        except Exception as exc:
            print("  %-26s -> EXC %s" % (label, exc))
        time.sleep(0.8)
        after = kw(loc)
        if after != before:
            print("      kw 变化 %s -> %s" % (before, after))
            before = after

    print("\n最终 kw=%s status=%s" % (kw(loc), STATUS.get(status(loc), status(loc))))


if __name__ == "__main__":
    main()
