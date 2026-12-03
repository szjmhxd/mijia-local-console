"""cook-data 构建 / 解析：保温参数写入的 payload 工厂。

字段布局逆自米家 App 的 RN 插件（chunmi.health_pot.cmpa1，
plugin 1016210/1034485 的 main.bundle）里的 cookProfile 类，
CRC16-CCITT 已用 8 个云端官方菜谱 cookScript 全量复现验证。

cook-data = payload(148 字节) + CRC16(前 148 字节, 大端) = 150 字节 = 300 hex 字符。

payload 字段（索引 0..26；27 起是段数据，构建时原样保留基底值）：
  [0]  device-type        [1]  small-type        [2]  number
  [3:7]  menu-id（大端 u32）
  [7]    bit6=可预约  bit5=可设保温  低4位=cook-type
  [8:10] 时长（分钟，b8=小时 b9=分钟）      [10:12] 最大时长   [12:14] 最小时长
  [14]   bit7=预约标志  低7位=预约小时       [15]   bit7=自动保温  低7位=预约分钟
  [16]   保温温度 kw-temp（固件允许 45..85）
  [17:19] 保温时长 kw-time（分钟，b17=小时 b18=分钟）
  [19]   火力 fire        [20] origin      [21] save-type
  [22]   recipe-type      [23] ctrl-temp   [25]/[26] 二/三阶段标志

保温三字段（kw-temp / kw-time / 自动保温）在 spec 里是 read/notify，
云端写返回「Property不可写」、本地 set_props 是假成功 —— 只能随 cook-data
经 set-menu(siid5 aiid3, piid26, `info_<300hex>,bell_00`) 静默装载生效。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BASE_PATH = Path(__file__).resolve().parent / "cookdata_base.json"
PLEN = 148                      # payload 字节数（不含 2 字节 CRC）

KW_TEMP_MIN = 45                # cookProfile.canSetMinTemperature()
KW_TEMP_MAX = 85                # cookProfile.canSetMaxTemperature()
KW_TIME_MAX = 720               # spec piid24 value-range 上限（分钟）

# 官方菜谱 menu-id -> 名称（与 cookdata_base.json 对应）
OFFICIAL_MENUS = {1: "煮茶", 2: "果茶", 3: "银耳", 4: "炖汤",
                  5: "烧水", 6: "保温", 7: "火力", 9: "煮粥"}


class CookDataError(ValueError):
    """payload 构建参数不合法。"""


def crc16(data: bytes) -> int:
    """CRC16-CCITT：init=0x0000, poly=0x1021, 不反转, 无 xorout。"""
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def load_bases() -> dict[int, dict[str, Any]]:
    """读官方菜谱基底（menu-id -> {name, bussinessId, cookScript}）。"""
    if not BASE_PATH.exists():
        return {}
    raw = json.loads(BASE_PATH.read_text(encoding="utf-8"))
    out: dict[int, dict[str, Any]] = {}
    for k, v in raw.items():
        try:
            out[int(k)] = v
        except (TypeError, ValueError):
            continue
    return out


def base_payload(menu_id: int) -> bytearray:
    """取指定菜谱的 148 字节 payload（丢掉基底自带的 CRC）。"""
    bases = load_bases()
    if menu_id not in bases:
        raise CookDataError(
            "菜谱 %s 没有官方基底（可用：%s）"
            % (menu_id, ",".join(str(m) for m in sorted(bases)))
        )
    hexs = bases[menu_id].get("cookScript") or ""
    if len(hexs) != PLEN * 2 + 4:
        raise CookDataError("菜谱 %s 的 cookScript 长度异常（%d）" % (menu_id, len(hexs)))
    return bytearray(bytes.fromhex(hexs)[:PLEN])


def _set_kw_temp(p: bytearray, v: int) -> None:
    v = int(v)
    if not (KW_TEMP_MIN <= v <= KW_TEMP_MAX):
        raise CookDataError("保温温度需在 %d..%d°C" % (KW_TEMP_MIN, KW_TEMP_MAX))
    p[16] = v


def _set_kw_time(p: bytearray, v: int) -> None:
    v = int(v)
    if not (0 <= v <= KW_TIME_MAX):
        raise CookDataError("保温时长需在 0..%d 分钟" % KW_TIME_MAX)
    p[17] = v // 60            # 小时
    p[18] = v % 60             # 分钟


def _set_auto(p: bytearray, v: bool) -> None:
    # byte15 低 7 位是预约分钟，只能动 bit7
    p[15] = (p[15] | 0x80) if v else (p[15] & 0x7F)


def build(menu_id: int, kw_temp: int | None = None, kw_time: int | None = None,
          auto: bool | None = None, duration: int | None = None) -> str:
    """按官方基底 + 覆盖字段生成 300 字符 cook-data（含重算 CRC）。

    duration 单位分钟（写 byte8/byte9），不传则保持基底原值。
    """
    p = base_payload(menu_id)
    if duration is not None:
        d = int(duration)
        if not (0 <= d <= 24 * 60):
            raise CookDataError("时长需在 0..1440 分钟")
        p[8], p[9] = d // 60, d % 60
    if kw_temp is not None:
        _set_kw_temp(p, kw_temp)
    if kw_time is not None:
        _set_kw_time(p, kw_time)
    if auto is not None:
        _set_auto(p, bool(auto))
    return (bytes(p) + crc16(bytes(p)).to_bytes(2, "big")).hex()


def decode(hexs: str) -> dict[str, Any]:
    """解析 cook-data，用于回读校验。CRC 不匹配时 crc_ok=False。"""
    if not hexs or len(hexs) % 2:
        raise CookDataError("cook-data 长度必须是偶数")
    b = bytes.fromhex(hexs)
    if len(b) < PLEN + 2:
        raise CookDataError("cook-data 至少 %d 字节" % (PLEN + 2))
    payload, tail = b[:PLEN], b[PLEN:PLEN + 2]
    calc = crc16(payload)
    return {
        "menu_id": int.from_bytes(payload[3:7], "big"),
        "cook_type": payload[7] & 0x0F,
        "can_order": bool(payload[7] & 0x40),
        "can_set_kw": bool(payload[7] & 0x20),
        "duration_min": payload[8] * 60 + payload[9],
        "auto": bool(payload[15] & 0x80),
        "kw_temp": payload[16],
        "kw_time": payload[17] * 60 + payload[18],
        "fire": payload[19],
        "recipe_type": payload[22],
        "ctrl_temp": payload[23],
        "crc_ok": calc == int.from_bytes(tail, "big"),
        "crc_calc": "%04x" % calc,
        "crc_tail": "%04x" % int.from_bytes(tail, "big"),
        "bytes": len(b),
    }
