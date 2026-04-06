"""
GPU Fan Controller — Windows 11 桌面應用程式（v2.0）

功能：
  - 監控 NVIDIA GPU 溫度，動態調整風扇轉速
  - 可編輯風扇溫度/轉速曲線
  - BLE 自動連線 ESP32-CAM
  - 開機自啟動
  - 系統匣最小化
  - 設定永久儲存
"""

import asyncio
import threading
import sys
import os
import math
import winreg
from tkinter import Canvas

import customtkinter as ctk
from PIL import Image, ImageDraw

from config import Config
from gpu_monitor import GPUMonitor
from ble_service import BleService
from fan_curve_widget import FanCurveWidget

# ============================================================
# 色彩主題
# ============================================================
C = {
    "bg":            "#0a0e17",
    "card":          "#111827",
    "card_hover":    "#1a2332",
    "accent":        "#3b82f6",
    "accent_light":  "#60a5fa",
    "success":       "#10b981",
    "warning":       "#f59e0b",
    "danger":        "#ef4444",
    "text":          "#f1f5f9",
    "text2":         "#94a3b8",
    "text_muted":    "#475569",
    "border":        "#1e293b",
    "gauge_track":   "#0f172a",
}

# ============================================================
# 開機自啟動 (Windows Registry)
# ============================================================
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "GPUFanController"


def get_autostart_enabled() -> bool:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, AUTOSTART_NAME)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart(enable: bool):
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0,
                             winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
        if enable:
            pythonw = sys.executable.replace("python.exe", "pythonw.exe")
            script = os.path.abspath(__file__)
            winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ,
                              f'"{pythonw}" "{script}"')
        else:
            try:
                winreg.DeleteValue(key, AUTOSTART_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception as e:
        print(f"[自啟動] 設定失敗: {e}")


# ============================================================
# 系統匣圖示
# ============================================================
def create_tray_icon_image() -> Image.Image:
    """建立 64x64 風扇圖示"""
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 外圈
    draw.ellipse([4, 4, 60, 60], fill="#1e293b", outline="#3b82f6", width=2)
    # 扇葉（4 片）
    cx, cy = 32, 32
    for angle in [0, 90, 180, 270]:
        rad = math.radians(angle)
        rad2 = math.radians(angle + 60)
        x1 = cx + 8 * math.cos(rad)
        y1 = cy + 8 * math.sin(rad)
        x2 = cx + 22 * math.cos(rad)
        y2 = cy + 22 * math.sin(rad)
        x3 = cx + 22 * math.cos(rad2)
        y3 = cy + 22 * math.sin(rad2)
        draw.polygon([(cx, cy), (x2, y2), (x3, y3)], fill="#3b82f6")
    # 中心
    draw.ellipse([26, 26, 38, 38], fill="#60a5fa", outline="#93c5fd", width=1)
    return img


# ============================================================
# 主應用程式
# ============================================================
class FanControllerApp(ctk.CTk):

    def __init__(self):
        super().__init__()

        # 視窗設定
        self.title("GPU Fan Controller")
        self.geometry("920x700")
        self.minsize(860, 650)
        self.configure(fg_color=C["bg"])
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # 模組
        self.config = Config()
        self.gpu_monitor = GPUMonitor()
        self.ble = BleService()
        self.ble.set_rpm_callback(self._on_rpm_update)
        self.ble.set_connection_callback(self._on_connection_change)

        # 狀態
        self._current_speed = 0
        self._current_rpm = 0
        self._current_temp = 0
        self._last_sent_speed = -1
        self._gpu_info = None
        self._is_auto_mode = self.config.get("mode") == "auto"
        self._tray_icon = None
        self._tray_thread = None
        self._quitting = False

        # Async 背景迴圈
        self._async_loop: asyncio.AbstractEventLoop = asyncio.new_event_loop()
        t = threading.Thread(target=lambda: (asyncio.set_event_loop(self._async_loop),
                                             self._async_loop.run_forever()), daemon=True)
        t.start()

        # 建立 UI
        self._build_ui()

        # 載入設定到 UI
        self._apply_config()

        # 啟動背景任務
        self._start_gpu_poll()
        self._start_auto_connect()

        # 系統匣
        self._setup_tray()

        # 視窗事件
        self.protocol("WM_DELETE_WINDOW", self._on_close_button)
        self.bind("<Unmap>", self._on_minimize)

    # ================================================================
    # 非同步橋接
    # ================================================================
    def _run_async(self, coro):
        if self._async_loop and self._async_loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._async_loop)

    # ================================================================
    # UI 建構
    # ================================================================
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_header()
        self._build_connection_bar()
        self._build_main_area()
        self._build_footer()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent", height=40)
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(15, 5))

        ctk.CTkLabel(header, text="🌀 GPU Fan Controller",
                     font=("Segoe UI", 20, "bold"),
                     text_color=C["text"]).pack(side="left")

        self.status_label = ctk.CTkLabel(header, text="● 未連線",
                                         font=("Segoe UI", 12),
                                         text_color=C["danger"])
        self.status_label.pack(side="right", padx=10)

    def _build_connection_bar(self):
        bar = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=10,
                           border_width=1, border_color=C["border"])
        bar.grid(row=1, column=0, sticky="ew", padx=20, pady=5)

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=10)

        # GPU 選擇
        ctk.CTkLabel(inner, text="GPU:", font=("Segoe UI", 12),
                     text_color=C["text2"]).pack(side="left", padx=(0, 5))

        gpu_names = [f"[{i}] {n}" for i, n in self.gpu_monitor.gpu_list] or ["未偵測到 GPU"]
        self.gpu_combo = ctk.CTkComboBox(
            inner, values=gpu_names, width=260, height=32,
            font=("Segoe UI", 11), state="readonly",
            fg_color=C["gauge_track"], border_color=C["border"],
            button_color=C["accent"], dropdown_fg_color=C["card"],
            command=self._on_gpu_select
        )
        self.gpu_combo.pack(side="left", padx=(0, 15))
        self.gpu_combo.set(gpu_names[0])

        # BLE 控制
        ctk.CTkLabel(inner, text="BLE:", font=("Segoe UI", 12),
                     text_color=C["text2"]).pack(side="left", padx=(0, 5))

        self.ble_label = ctk.CTkLabel(inner, text="未連線",
                                       font=("Segoe UI", 11),
                                       text_color=C["text_muted"])
        self.ble_label.pack(side="left", padx=(0, 10))

        self.scan_btn = ctk.CTkButton(
            inner, text="掃描", width=60, height=30,
            font=("Segoe UI", 11, "bold"), corner_radius=6,
            fg_color=C["accent"], hover_color=C["accent_light"],
            command=self._on_scan
        )
        self.scan_btn.pack(side="left", padx=2)

        self.connect_btn = ctk.CTkButton(
            inner, text="連線", width=60, height=30,
            font=("Segoe UI", 11, "bold"), corner_radius=6,
            fg_color=C["success"], hover_color="#059669",
            command=self._on_connect
        )
        self.connect_btn.pack(side="left", padx=2)

    def _build_main_area(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=2, column=0, sticky="nsew", padx=20, pady=5)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        # 左側：GPU 資訊 + 風扇狀態
        self._build_gpu_panel(main)

        # 右側：風扇曲線
        self._build_curve_panel(main)

    def _build_gpu_panel(self, parent):
        left = ctk.CTkFrame(parent, fg_color=C["card"], corner_radius=12,
                            border_width=1, border_color=C["border"], width=240)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        left.grid_propagate(False)
        left.configure(width=240)

        # GPU 資訊標題
        ctk.CTkLabel(left, text="GPU 狀態", font=("Segoe UI", 14, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=15, pady=(15, 10))

        # 資訊列表
        self.gpu_stats = {}
        stats_config = [
            ("temp",    "🌡️ 溫度",    "-- °C"),
            ("gpu_util","📊 GPU 使用率","-- %"),
            ("mem",     "🧠 記憶體",   "-- / -- GB"),
            ("power",   "⚡ 功耗",     "-- / -- W"),
            ("clock_g", "🔧 GPU 時脈", "-- MHz"),
            ("clock_m", "🔧 MEM 時脈", "-- MHz"),
            ("pstate",  "📈 P-State",  "--"),
        ]

        for key, label, default in stats_config:
            row = ctk.CTkFrame(left, fg_color="transparent")
            row.pack(fill="x", padx=15, pady=2)
            ctk.CTkLabel(row, text=label, font=("Segoe UI", 11),
                         text_color=C["text_muted"], width=100, anchor="w").pack(side="left")
            val = ctk.CTkLabel(row, text=default, font=("Segoe UI", 12, "bold"),
                               text_color=C["text"], anchor="e")
            val.pack(side="right")
            self.gpu_stats[key] = val

        # 分隔線
        ctk.CTkFrame(left, fg_color=C["border"], height=1).pack(fill="x", padx=15, pady=12)

        # 風扇控制區
        ctk.CTkLabel(left, text="風扇控制", font=("Segoe UI", 14, "bold"),
                     text_color=C["text"]).pack(anchor="w", padx=15, pady=(0, 8))

        # 模式切換
        mode_frame = ctk.CTkFrame(left, fg_color="transparent")
        mode_frame.pack(fill="x", padx=15, pady=(0, 8))

        self.mode_var = ctk.StringVar(value="auto" if self._is_auto_mode else "manual")
        self.auto_radio = ctk.CTkRadioButton(
            mode_frame, text="自動", variable=self.mode_var, value="auto",
            font=("Segoe UI", 12), text_color=C["text"],
            fg_color=C["accent"], hover_color=C["accent_light"],
            command=self._on_mode_change
        )
        self.auto_radio.pack(side="left", padx=(0, 15))

        self.manual_radio = ctk.CTkRadioButton(
            mode_frame, text="手動", variable=self.mode_var, value="manual",
            font=("Segoe UI", 12), text_color=C["text"],
            fg_color=C["accent"], hover_color=C["accent_light"],
            command=self._on_mode_change
        )
        self.manual_radio.pack(side="left")

        # 手動滑桿
        self.speed_slider = ctk.CTkSlider(
            left, from_=0, to=100, number_of_steps=100, width=200,
            fg_color=C["gauge_track"], progress_color=C["accent"],
            button_color=C["accent_light"], button_hover_color="#93c5fd",
            command=self._on_slider_change
        )
        self.speed_slider.pack(padx=15, pady=(0, 5))
        self.speed_slider.set(0)

        # 速度/RPM 顯示
        self.speed_label = ctk.CTkLabel(left, text="💨 速度: 0%",
                                         font=("Segoe UI", 13, "bold"),
                                         text_color=C["accent_light"])
        self.speed_label.pack(anchor="w", padx=15, pady=(5, 2))

        self.rpm_label = ctk.CTkLabel(left, text="🔄 RPM: 0",
                                       font=("Segoe UI", 13, "bold"),
                                       text_color=C["text2"])
        self.rpm_label.pack(anchor="w", padx=15, pady=(0, 5))

        # 快速模式
        ctk.CTkFrame(left, fg_color=C["border"], height=1).pack(fill="x", padx=15, pady=8)

        quick_frame = ctk.CTkFrame(left, fg_color="transparent")
        quick_frame.pack(fill="x", padx=15, pady=(0, 10))

        for text, speed, color, hover in [
            ("🤫 靜音", 30, C["success"], "#059669"),
            ("⚡ 效能", 70, C["accent"], C["accent_light"]),
            ("🔥 全速", 100, C["danger"], "#dc2626"),
        ]:
            ctk.CTkButton(
                quick_frame, text=text, height=32,
                font=("Segoe UI", 11, "bold"),
                fg_color=color, hover_color=hover, corner_radius=8,
                command=lambda s=speed: self._on_quick_mode(s)
            ).pack(side="left", fill="x", expand=True, padx=2)

    def _build_curve_panel(self, parent):
        right = ctk.CTkFrame(parent, fg_color=C["card"], corner_radius=12,
                             border_width=1, border_color=C["border"])
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        # 標題
        title_row = ctk.CTkFrame(right, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="ew", padx=15, pady=(12, 5))

        ctk.CTkLabel(title_row, text="風扇溫度曲線",
                     font=("Segoe UI", 14, "bold"),
                     text_color=C["text"]).pack(side="left")

        ctk.CTkLabel(title_row, text="左鍵拖曳 | 雙擊新增 | 右鍵刪除",
                     font=("Segoe UI", 10),
                     text_color=C["text_muted"]).pack(side="right")

        # 曲線編輯器
        curve_container = ctk.CTkFrame(right, fg_color="transparent")
        curve_container.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 5))
        curve_container.grid_rowconfigure(0, weight=1)
        curve_container.grid_columnconfigure(0, weight=1)

        self.fan_curve = FanCurveWidget(
            curve_container, width=580, height=320,
            on_change=self._on_curve_change
        )
        self.fan_curve.grid(row=0, column=0, sticky="nsew")

        # 按鈕列
        btn_row = ctk.CTkFrame(right, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="ew", padx=15, pady=(0, 12))

        ctk.CTkButton(
            btn_row, text="↩ 重置預設", width=100, height=30,
            font=("Segoe UI", 11), corner_radius=6,
            fg_color=C["text_muted"], hover_color="#64748b",
            command=self._on_reset_curve
        ).pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            btn_row, text="💾 儲存設定", width=100, height=30,
            font=("Segoe UI", 11, "bold"), corner_radius=6,
            fg_color=C["success"], hover_color="#059669",
            command=self._on_save
        ).pack(side="right")

    def _build_footer(self):
        footer = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=10,
                              border_width=1, border_color=C["border"])
        footer.grid(row=3, column=0, sticky="ew", padx=20, pady=(5, 15))

        inner = ctk.CTkFrame(footer, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=8)

        # 開機自啟動
        self.autostart_var = ctk.BooleanVar(value=get_autostart_enabled())
        self.autostart_check = ctk.CTkCheckBox(
            inner, text="開機自啟動", variable=self.autostart_var,
            font=("Segoe UI", 11), text_color=C["text2"],
            fg_color=C["accent"], hover_color=C["accent_light"],
            command=self._on_autostart_toggle
        )
        self.autostart_check.pack(side="left")

        # 自動連線
        self.auto_conn_var = ctk.BooleanVar(value=self.config.get("auto_connect"))
        self.auto_conn_check = ctk.CTkCheckBox(
            inner, text="自動連線", variable=self.auto_conn_var,
            font=("Segoe UI", 11), text_color=C["text2"],
            fg_color=C["accent"], hover_color=C["accent_light"],
            command=self._on_auto_conn_toggle
        )
        self.auto_conn_check.pack(side="left", padx=15)

        # 版本
        ctk.CTkLabel(inner, text="v2.0", font=("Segoe UI", 10),
                     text_color=C["text_muted"]).pack(side="right")

    # ================================================================
    # 載入/儲存設定
    # ================================================================
    def _apply_config(self):
        """載入設定到 UI"""
        # 風扇曲線
        curve = self.config.fan_curve
        self.fan_curve.set_points(curve)

        # GPU 選擇
        idx = self.config.get("selected_gpu_index", 0)
        if self.gpu_monitor.gpu_list and idx < len(self.gpu_monitor.gpu_list):
            self.gpu_combo.set(f"[{self.gpu_monitor.gpu_list[idx][0]}] {self.gpu_monitor.gpu_list[idx][1]}")

        # 模式
        self._update_mode_ui()

    def _on_save(self):
        """儲存設定"""
        self.config.fan_curve = self.fan_curve.get_points()
        self.config.set("mode", self.mode_var.get())
        self.config.set("auto_connect", self.auto_conn_var.get())

        # 記錄目前連線的裝置
        if self.ble.is_connected:
            self.config.set("last_device_address", self.ble.connected_device_address)
            self.config.set("last_device_name", self.ble.connected_device_name)

        # GPU index
        gpu_names = self.gpu_combo.cget("values")
        current = self.gpu_combo.get()
        if current in gpu_names:
            self.config.set("selected_gpu_index", gpu_names.index(current))

        self.config.save()

    # ================================================================
    # 事件處理
    # ================================================================
    def _on_gpu_select(self, value):
        pass  # GPU 輪詢會自動使用新選擇

    def _on_scan(self):
        self.scan_btn.configure(text="掃描中...", state="disabled")
        self._run_async(self._async_scan())

    async def _async_scan(self):
        try:
            devices = await self.ble.scan(timeout=5.0)
            self._scanned_devices = devices
            names = [f"{d.name} ({d.address})" for d in devices] if devices else ["未找到裝置"]
            self.after(0, lambda: self._show_device_picker(names))
        except Exception as e:
            print(f"[掃描] {e}")
            self.after(0, lambda: self._show_device_picker(["掃描失敗"]))

    def _show_device_picker(self, names):
        self.scan_btn.configure(text="掃描", state="normal")

        # 建立裝置選擇視窗
        if not hasattr(self, '_scanned_devices') or not self._scanned_devices:
            return

        picker = ctk.CTkToplevel(self)
        picker.title("選擇 BLE 裝置")
        picker.geometry("380x300")
        picker.configure(fg_color=C["bg"])
        picker.transient(self)
        picker.grab_set()

        ctk.CTkLabel(picker, text="可用的 BLE 裝置",
                     font=("Segoe UI", 14, "bold"),
                     text_color=C["text"]).pack(pady=(15, 10))

        listbox_frame = ctk.CTkScrollableFrame(picker, fg_color=C["card"], height=180)
        listbox_frame.pack(fill="x", padx=15, pady=(0, 10))

        selected_idx = [None]

        def select(i, btn):
            selected_idx[0] = i
            for child in listbox_frame.winfo_children():
                child.configure(fg_color="transparent")
            btn.configure(fg_color=C["accent"])

        for i, device in enumerate(self._scanned_devices):
            label = f"{'⭐ ' if device.name and 'GPU-Fan' in device.name else ''}{device.name or 'Unknown'}  ({device.address})"
            btn = ctk.CTkButton(
                listbox_frame, text=label, height=36,
                font=("Segoe UI", 11), anchor="w",
                fg_color="transparent", hover_color=C["card_hover"],
                text_color=C["text"], corner_radius=6,
            )
            btn.configure(command=lambda idx=i, b=btn: select(idx, b))
            btn.pack(fill="x", pady=1)

            # 自動選取 GPU-Fan-Ctrl
            if device.name and "GPU-Fan" in device.name and selected_idx[0] is None:
                select(i, btn)

        def on_connect():
            if selected_idx[0] is not None:
                device = self._scanned_devices[selected_idx[0]]
                picker.destroy()
                self._connect_device(device)

        ctk.CTkButton(
            picker, text="連線", width=120, height=36,
            font=("Segoe UI", 12, "bold"), corner_radius=8,
            fg_color=C["success"], hover_color="#059669",
            command=on_connect
        ).pack(pady=(0, 15))

    def _connect_device(self, device):
        self.connect_btn.configure(text="連線中...", state="disabled")
        self.ble_label.configure(text=f"連線中: {device.name}...", text_color=C["warning"])
        self._run_async(self._async_connect(device))

    async def _async_connect(self, device):
        success = await self.ble.connect(device)
        if success:
            self.ble.enable_auto_reconnect(device.address)

    def _on_connect(self):
        if self.ble.is_connected:
            self.connect_btn.configure(text="斷線中...", state="disabled")
            self._run_async(self.ble.disconnect())
        else:
            self._on_scan()

    def _on_slider_change(self, value):
        if self.mode_var.get() == "manual":
            speed = int(value)
            self._current_speed = speed
            self.speed_label.configure(text=f"💨 速度: {speed}%")
            if self.ble.is_connected and speed != self._last_sent_speed:
                self._last_sent_speed = speed
                self._run_async(self.ble.write_fan_speed(speed))

    def _on_quick_mode(self, speed: int):
        self.mode_var.set("manual")
        self._on_mode_change()
        self._current_speed = speed
        self.speed_slider.set(speed)
        self.speed_label.configure(text=f"💨 速度: {speed}%")
        if self.ble.is_connected:
            self._last_sent_speed = speed
            self._run_async(self.ble.write_fan_speed(speed))

    def _on_mode_change(self):
        self._is_auto_mode = (self.mode_var.get() == "auto")
        self._update_mode_ui()

    def _update_mode_ui(self):
        if self._is_auto_mode:
            self.speed_slider.configure(state="disabled", button_color=C["text_muted"])
        else:
            self.speed_slider.configure(state="normal", button_color=C["accent_light"])

    def _on_curve_change(self, points):
        """曲線變更回呼"""
        pass  # 自動控制迴圈會即時讀取

    def _on_reset_curve(self):
        default = [[30, 0], [40, 20], [50, 40], [60, 60], [70, 80], [80, 100]]
        self.fan_curve.set_points(default)

    def _on_autostart_toggle(self):
        set_autostart(self.autostart_var.get())

    def _on_auto_conn_toggle(self):
        self.config.set("auto_connect", self.auto_conn_var.get())

    # ================================================================
    # BLE 回呼
    # ================================================================
    def _on_rpm_update(self, rpm: int):
        self.after(0, lambda: self._update_rpm(rpm))

    def _update_rpm(self, rpm):
        self._current_rpm = rpm
        self.rpm_label.configure(text=f"🔄 RPM: {rpm}")

    def _on_connection_change(self, connected: bool):
        self.after(0, lambda: self._update_ble_ui(connected))

    def _update_ble_ui(self, connected):
        if connected:
            name = self.ble.connected_device_name
            addr = self.ble.connected_device_address
            self.status_label.configure(text="● 已連線", text_color=C["success"])
            self.ble_label.configure(text=f"{name} ({addr[-5:]})", text_color=C["success"])
            self.connect_btn.configure(text="斷線", state="normal",
                                       fg_color=C["danger"], hover_color="#dc2626")
            # 儲存裝置位址
            self.config.set("last_device_address", addr)
            self.config.set("last_device_name", name)
        else:
            self.status_label.configure(text="● 未連線", text_color=C["danger"])
            self.ble_label.configure(text="未連線", text_color=C["text_muted"])
            self.connect_btn.configure(text="連線", state="normal",
                                       fg_color=C["success"], hover_color="#059669")
            self._current_rpm = 0
            self.rpm_label.configure(text="🔄 RPM: --")

    # ================================================================
    # 背景任務
    # ================================================================
    def _start_gpu_poll(self):
        """定期查詢 GPU 資訊"""
        self._poll_gpu()

    def _poll_gpu(self):
        if self._quitting:
            return

        # 取得已選 GPU index
        gpu_idx = 0
        try:
            current = self.gpu_combo.get()
            gpu_idx = int(current.split("]")[0].replace("[", ""))
        except (ValueError, IndexError):
            pass

        info = self.gpu_monitor.query(gpu_idx)
        if info:
            self._gpu_info = info
            self._current_temp = info.temperature
            self._update_gpu_stats(info)

            # 自動模式：根據溫度控制風扇
            if self._is_auto_mode:
                target_speed = self.fan_curve.get_speed_for_temp(info.temperature)
                self._current_speed = target_speed
                self.speed_slider.set(target_speed)
                self.speed_label.configure(text=f"💨 速度: {target_speed}%")
                self.fan_curve.set_current_point(info.temperature, target_speed)

                if self.ble.is_connected and target_speed != self._last_sent_speed:
                    self._last_sent_speed = target_speed
                    self._run_async(self.ble.write_fan_speed(target_speed))
            else:
                self.fan_curve.set_current_point(info.temperature, self._current_speed)

        interval = self.config.get("poll_interval", 2) * 1000
        self.after(interval, self._poll_gpu)

    def _update_gpu_stats(self, info):
        """更新 GPU 資訊面板"""
        # 溫度顏色
        temp_color = C["success"] if info.temperature < 60 else (
            C["warning"] if info.temperature < 80 else C["danger"])

        self.gpu_stats["temp"].configure(text=f"{info.temperature} °C", text_color=temp_color)
        self.gpu_stats["gpu_util"].configure(text=f"{info.gpu_util} %")
        self.gpu_stats["mem"].configure(
            text=f"{info.mem_used / 1024:.1f} / {info.mem_total / 1024:.1f} GB")
        self.gpu_stats["power"].configure(
            text=f"{info.power_draw:.0f} / {info.power_limit:.0f} W")
        self.gpu_stats["clock_g"].configure(text=f"{info.clock_graphics} MHz")
        self.gpu_stats["clock_m"].configure(text=f"{info.clock_memory} MHz")
        self.gpu_stats["pstate"].configure(text=info.pstate)

    def _start_auto_connect(self):
        """啟動時自動連線到上次的裝置"""
        if self.config.get("auto_connect") and self.config.get("last_device_address"):
            addr = self.config.get("last_device_address")
            name = self.config.get("last_device_name", "")
            self.ble_label.configure(text=f"自動連線 {name}...", text_color=C["warning"])
            self.connect_btn.configure(state="disabled")
            self._run_async(self._auto_connect(addr))

    async def _auto_connect(self, address: str):
        success = await self.ble.connect_by_address(address)
        if success:
            self.ble.enable_auto_reconnect(address)

    # ================================================================
    # 系統匣
    # ================================================================
    def _setup_tray(self):
        try:
            import pystray
            icon_image = create_tray_icon_image()
            menu = pystray.Menu(
                pystray.MenuItem("顯示視窗", self._tray_show),
                pystray.MenuItem("自動模式", self._tray_toggle_auto,
                                 checked=lambda item: self._is_auto_mode),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("離開", self._tray_quit),
            )
            self._tray_icon = pystray.Icon("gpu_fan", icon_image,
                                           "GPU Fan Controller", menu)
            self._tray_thread = threading.Thread(target=self._tray_icon.run, daemon=True)
            self._tray_thread.start()
        except ImportError:
            print("[系統匣] pystray 未安裝，系統匣功能停用")

    def _tray_show(self, icon=None, item=None):
        self.after(0, self._show_window)

    def _show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _tray_toggle_auto(self, icon=None, item=None):
        self._is_auto_mode = not self._is_auto_mode
        self.after(0, lambda: self.mode_var.set("auto" if self._is_auto_mode else "manual"))
        self.after(0, self._update_mode_ui)

    def _tray_quit(self, icon=None, item=None):
        self._quitting = True
        if self._tray_icon:
            self._tray_icon.stop()
        self.after(0, self._cleanup_and_quit)

    def _on_minimize(self, event):
        """攔截最小化事件 → 縮到系統匣"""
        if event.widget is self and self.state() == 'iconic':
            self.after(10, self.withdraw)

    def _on_close_button(self):
        """關閉按鈕 → 縮到系統匣"""
        self.withdraw()

    def _cleanup_and_quit(self):
        """清理並關閉"""
        self._quitting = True
        # 儲存設定
        self._on_save()

        # 斷開 BLE
        if self.ble.is_connected:
            self._run_async(self.ble.disconnect())

        # 停止 async 迴圈
        if self._async_loop and self._async_loop.is_running():
            self._async_loop.call_soon_threadsafe(self._async_loop.stop)

        self.destroy()


# ============================================================
# 程式進入點
# ============================================================
if __name__ == "__main__":
    app = FanControllerApp()
    app.mainloop()
