"""
BLE 通訊服務模組（增強版）
支援自動重連、裝置位址連線、斷線偵測
"""

import asyncio
import struct
from typing import Callable, Optional, List
from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

# BLE UUIDs（與 ESP32 韌體一致）
SERVICE_UUID        = "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
FAN_SPEED_CHAR_UUID = "beb5483e-36e1-4688-b7f5-ea07361b26a8"
RPM_CHAR_UUID       = "1c95d5e3-d8f7-413a-bf3d-7a2e5d7be87e"

DEVICE_NAME = "GPU-Fan-Ctrl"


class BleService:
    """BLE 通訊服務 — 管理與 ESP32-CAM 的藍牙連線"""

    def __init__(self):
        self._client: Optional[BleakClient] = None
        self._connected = False
        self._on_rpm_update: Optional[Callable[[int], None]] = None
        self._on_connection_change: Optional[Callable[[bool], None]] = None
        self._auto_reconnect = False
        self._reconnect_address: Optional[str] = None
        self._reconnect_task: Optional[asyncio.Task] = None
        self._last_device: Optional[BLEDevice] = None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None and self._client.is_connected

    @property
    def connected_device_name(self) -> str:
        if self._last_device and self.is_connected:
            return self._last_device.name or "Unknown"
        return ""

    @property
    def connected_device_address(self) -> str:
        if self._last_device and self.is_connected:
            return self._last_device.address
        return ""

    def set_rpm_callback(self, callback: Callable[[int], None]):
        self._on_rpm_update = callback

    def set_connection_callback(self, callback: Callable[[bool], None]):
        self._on_connection_change = callback

    async def scan(self, timeout: float = 5.0) -> List[BLEDevice]:
        """掃描附近的 BLE 裝置"""
        devices = []

        def _detection_callback(device: BLEDevice, adv_data: AdvertisementData):
            if device.name and not any(d.address == device.address for d in devices):
                devices.append(device)

        scanner = BleakScanner(detection_callback=_detection_callback)
        await scanner.start()
        await asyncio.sleep(timeout)
        await scanner.stop()
        return devices

    async def connect(self, device: BLEDevice) -> bool:
        """連線到指定的 BLE 裝置"""
        try:
            # 斷開現有連線
            if self._client and self._client.is_connected:
                await self._client.disconnect()

            self._client = BleakClient(
                device,
                disconnected_callback=self._on_disconnected
            )
            await self._client.connect()
            self._connected = True
            self._last_device = device
            self._reconnect_address = device.address

            if self._on_connection_change:
                self._on_connection_change(True)

            # 訂閱 RPM 通知
            await self._client.start_notify(RPM_CHAR_UUID, self._rpm_notification_handler)

            print(f"[BLE] 已連線到 {device.name} ({device.address})")
            return True

        except Exception as e:
            print(f"[BLE] 連線失敗: {e}")
            self._connected = False
            if self._on_connection_change:
                self._on_connection_change(False)
            return False

    async def connect_by_address(self, address: str) -> bool:
        """透過 MAC 位址掃描並連線"""
        print(f"[BLE] 嘗試連線到 {address}...")
        try:
            devices = await self.scan(timeout=5.0)
            for d in devices:
                if d.address.upper() == address.upper():
                    return await self.connect(d)
            print(f"[BLE] 未找到裝置 {address}")
            return False
        except Exception as e:
            print(f"[BLE] 自動連線失敗: {e}")
            return False

    async def disconnect(self):
        """斷開 BLE 連線"""
        self._auto_reconnect = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            self._reconnect_task = None

        if self._client and self._client.is_connected:
            try:
                await self._client.stop_notify(RPM_CHAR_UUID)
            except Exception:
                pass
            await self._client.disconnect()
        self._connected = False
        if self._on_connection_change:
            self._on_connection_change(False)
        print("[BLE] 已斷線")

    async def write_fan_speed(self, speed: int):
        """寫入風扇速度 (0-100)"""
        if not self.is_connected:
            return
        speed = max(0, min(100, speed))
        try:
            await self._client.write_gatt_char(FAN_SPEED_CHAR_UUID, bytes([speed]), response=True)
        except Exception as e:
            print(f"[BLE] 寫入失敗: {e}")

    async def read_fan_speed(self) -> int:
        """讀取目前風扇速度設定"""
        if not self.is_connected:
            return 0
        try:
            data = await self._client.read_gatt_char(FAN_SPEED_CHAR_UUID)
            return data[0] if data else 0
        except Exception:
            return 0

    def enable_auto_reconnect(self, address: str):
        """啟用自動重連"""
        self._auto_reconnect = True
        self._reconnect_address = address

    def disable_auto_reconnect(self):
        """停用自動重連"""
        self._auto_reconnect = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            self._reconnect_task = None

    def _rpm_notification_handler(self, sender, data: bytearray):
        if len(data) >= 2:
            rpm = struct.unpack('<H', data[:2])[0]
            if self._on_rpm_update:
                self._on_rpm_update(rpm)

    def _on_disconnected(self, client: BleakClient):
        self._connected = False
        print("[BLE] 連線中斷")
        if self._on_connection_change:
            self._on_connection_change(False)

        # 自動重連
        if self._auto_reconnect and self._reconnect_address:
            print("[BLE] 將在 5 秒後嘗試重連...")
            loop = asyncio.get_event_loop()
            if loop.is_running():
                self._reconnect_task = asyncio.ensure_future(self._auto_reconnect_loop())

    async def _auto_reconnect_loop(self):
        """自動重連迴圈"""
        while self._auto_reconnect and not self.is_connected:
            await asyncio.sleep(5)
            if not self._auto_reconnect:
                break
            print("[BLE] 嘗試重連...")
            success = await self.connect_by_address(self._reconnect_address)
            if success:
                print("[BLE] 重連成功")
                break
            print("[BLE] 重連失敗，5 秒後重試...")
