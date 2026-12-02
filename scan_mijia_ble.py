"""扫描周边的小米/米家 BLE 设备，输出 MAC、名称、productId。

用法:
    pip install bleak
    python scan_mijia_ble.py            # 扫 15 秒
    python scan_mijia_ble.py 30         # 扫 30 秒

说明:
- 米家 BLE 设备的广播里带 0xFE95 service data，productId 通常在 data[2:4]（小端）。
- 水壶平时不一定广播。请把水壶放到底座上通电，短按一下「保温」键唤醒后再扫。
- 插座如果是 WiFi 版不会出现在这里；只有 BLE 设备才会。

productId 对照（yunmi 水壶族）:
    131  -> yunmi.kettle.v1   (大陆/香港版)
    275  -> yunmi.kettle.v2   (YM-K1501, 国际版, 白, 无屏)
    395  -> yunmi.kettle.v3   (台湾版)
    1116 -> yunmi.kettle.v7   (V-SK152A / V-SK152B, 带屏)
    1116 之外的 v5/v6 为韩版等，一般不在国内流通。
"""

import asyncio
import sys

from bleak import BleakScanner

MI_SERVICE_UUID = "0000fe95-0000-1000-8000-00805f9b34fb"

PRODUCT_NAMES = {
    131: "yunmi.kettle.v1",
    275: "yunmi.kettle.v2 (YM-K1501)",
    395: "yunmi.kettle.v3",
    1116: "yunmi.kettle.v7 (V-SK152A/B)",
}


def _hex(data) -> str:
    return bytes(data).hex(" ")


def _find_fe95(adv):
    """从广播里取出 0xFE95 的 service data / manufacturer data。"""
    service_data = getattr(adv, "service_data", None) or {}
    for uuid, data in service_data.items():
        if str(uuid).lower() == MI_SERVICE_UUID:
            return bytes(data)
    mfg = getattr(adv, "manufacturer_data", None) or {}
    for cid, data in mfg.items():
        if cid == 0xFE95:
            return bytes(data)
    return None


async def main(duration: int) -> None:
    seen = {}
    lock = asyncio.Lock()

    def on_detect(device, adv):
        payload = _find_fe95(adv)
        if payload is None:
            return
        seen[device.address] = (device, payload, adv)

    print("扫描 %d 秒，请保持设备通电…" % duration)
    scanner = BleakScanner(detection_callback=on_detect)
    await scanner.start()
    await asyncio.sleep(duration)
    await scanner.stop()

    if not seen:
        print("\n没扫到带 0xFE95 的设备。常见原因：")
        print("  1. 设备在休眠（水壶请放底座上按一下保温键唤醒）")
        print("  2. 已被手机米家 App 占用连接")
        print("  3. Windows 蓝牙适配器不是 BLE 4.0+，或驱动异常")
        return

    print("\n%-18s %-28s %-6s %-6s %s" % ("MAC", "名称", "RSSI", "PID", "原始 service data"))
    print("-" * 110)
    for addr, (device, payload, adv) in sorted(seen.items()):
        pid = int.from_bytes(payload[2:4], "little") if len(payload) >= 4 else -1
        name = adv.local_name or device.name or "-"
        label = PRODUCT_NAMES.get(pid, "")
        print("%-18s %-28s %-6d %-6d %s  %s" % (
            addr, name[:28], device.rssi, pid, _hex(payload), label))

    print("\n把上面的 MAC 和 PID 发我，就能确定水壶属于哪一版协议。")


if __name__ == "__main__":
    secs = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    asyncio.run(main(secs))
