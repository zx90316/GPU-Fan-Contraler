"""
設定管理模組
JSON 格式儲存/載入應用設定
"""

import json
import os

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

DEFAULT_CONFIG = {
    "last_device_address": "",
    "last_device_name": "",
    "auto_connect": True,
    "auto_start": False,
    "selected_gpu_index": 0,
    "fan_curve": [
        [30, 0],
        [40, 20],
        [50, 40],
        [60, 60],
        [70, 80],
        [80, 100]
    ],
    "poll_interval": 2,
    "mode": "auto",
}


class Config:
    """應用程式設定管理"""

    def __init__(self):
        self._data = dict(DEFAULT_CONFIG)
        self.load()

    def load(self):
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
                self._data.update(saved)
        except Exception as e:
            print(f"[Config] 載入失敗: {e}")

    def save(self):
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
            print("[Config] 設定已儲存")
        except Exception as e:
            print(f"[Config] 儲存失敗: {e}")

    def get(self, key, default=None):
        return self._data.get(key, default if default is not None else DEFAULT_CONFIG.get(key))

    def set(self, key, value):
        self._data[key] = value

    @property
    def fan_curve(self):
        return sorted(self._data.get("fan_curve", DEFAULT_CONFIG["fan_curve"]), key=lambda p: p[0])

    @fan_curve.setter
    def fan_curve(self, points):
        self._data["fan_curve"] = sorted(points, key=lambda p: p[0])

    def get_speed_for_temp(self, temp: float) -> int:
        """根據溫度從風扇曲線內插取得目標風扇速度"""
        curve = self.fan_curve
        if not curve:
            return 0

        # 低於最低點
        if temp <= curve[0][0]:
            return curve[0][1]
        # 高於最高點
        if temp >= curve[-1][0]:
            return curve[-1][1]

        # 線性內插
        for i in range(len(curve) - 1):
            t1, s1 = curve[i]
            t2, s2 = curve[i + 1]
            if t1 <= temp <= t2:
                ratio = (temp - t1) / (t2 - t1) if t2 != t1 else 0
                return int(s1 + ratio * (s2 - s1))

        return curve[-1][1]
