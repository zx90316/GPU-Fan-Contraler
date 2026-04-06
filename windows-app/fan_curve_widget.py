"""
風扇溫度曲線編輯器 Widget
可拖曳控制點的互動式曲線圖
X 軸：GPU 溫度 (20°C ~ 100°C)
Y 軸：風扇速度 (0% ~ 100%)
"""

import math
from tkinter import Canvas
from typing import Callable, List, Optional, Tuple

COLORS = {
    "bg":           "#0f172a",
    "grid":         "#1e293b",
    "grid_major":   "#334155",
    "axis_text":    "#64748b",
    "curve_line":   "#3b82f6",
    "handle_fill":  "#60a5fa",
    "handle_border":"#93c5fd",
    "handle_drag":  "#f59e0b",
    "current_dot":  "#f59e0b",
    "current_glow": "#3d3520",
    "label":        "#94a3b8",
    "zone_cool":    "#0f1f1a",
    "zone_warm":    "#1a1810",
    "zone_hot":     "#1a1012",
    "curve_fill":   "#111a2e",
}

# 溫度與速度範圍
TEMP_MIN, TEMP_MAX = 20, 100
SPEED_MIN, SPEED_MAX = 0, 100

# 繪圖邊距
MARGIN_LEFT = 45
MARGIN_RIGHT = 15
MARGIN_TOP = 15
MARGIN_BOTTOM = 35

HANDLE_RADIUS = 7
HANDLE_HIT_RADIUS = 14


class FanCurveWidget(Canvas):
    """可互動的風扇溫度曲線編輯器"""

    def __init__(self, master, width=480, height=280,
                 on_change: Optional[Callable[[List[List[int]]], None]] = None,
                 **kwargs):
        super().__init__(
            master, width=width, height=height,
            bg=COLORS["bg"], highlightthickness=0, **kwargs
        )
        self._width = width
        self._height = height
        self._on_change = on_change

        # 繪圖區域
        self._plot_x = MARGIN_LEFT
        self._plot_y = MARGIN_TOP
        self._plot_w = width - MARGIN_LEFT - MARGIN_RIGHT
        self._plot_h = height - MARGIN_TOP - MARGIN_BOTTOM

        # 曲線控制點 [[temp, speed], ...]
        self._points: List[List[int]] = [
            [30, 0], [40, 20], [50, 40], [60, 60], [70, 80], [80, 100]
        ]

        # 拖曳狀態
        self._dragging_idx: Optional[int] = None

        # 目前 GPU 溫度與風扇速度（操作點指示器）
        self._current_temp: Optional[float] = None
        self._current_speed: Optional[float] = None

        # 綁定事件
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<ButtonPress-3>", self._on_right_click)
        self.bind("<Configure>", self._on_resize)

        self._draw()

    # ================================================================
    # 公開 API
    # ================================================================

    def set_points(self, points: List[List[int]]):
        """設定曲線控制點"""
        self._points = sorted([list(p) for p in points], key=lambda p: p[0])
        self._draw()

    def get_points(self) -> List[List[int]]:
        """取得曲線控制點"""
        return [list(p) for p in self._points]

    def set_current_point(self, temp: float, speed: float):
        """設定目前操作點指示器"""
        self._current_temp = temp
        self._current_speed = speed
        self._draw()

    def get_speed_for_temp(self, temp: float) -> int:
        """根據溫度內插取得速度"""
        pts = sorted(self._points, key=lambda p: p[0])
        if not pts:
            return 0
        if temp <= pts[0][0]:
            return pts[0][1]
        if temp >= pts[-1][0]:
            return pts[-1][1]
        for i in range(len(pts) - 1):
            t1, s1 = pts[i]
            t2, s2 = pts[i + 1]
            if t1 <= temp <= t2:
                ratio = (temp - t1) / (t2 - t1) if t2 != t1 else 0
                return int(s1 + ratio * (s2 - s1))
        return pts[-1][1]

    # ================================================================
    # 座標轉換
    # ================================================================

    def _temp_to_x(self, temp):
        return self._plot_x + (temp - TEMP_MIN) / (TEMP_MAX - TEMP_MIN) * self._plot_w

    def _speed_to_y(self, speed):
        return self._plot_y + (SPEED_MAX - speed) / (SPEED_MAX - SPEED_MIN) * self._plot_h

    def _x_to_temp(self, x):
        return TEMP_MIN + (x - self._plot_x) / self._plot_w * (TEMP_MAX - TEMP_MIN)

    def _y_to_speed(self, y):
        return SPEED_MAX - (y - self._plot_y) / self._plot_h * (SPEED_MAX - SPEED_MIN)

    # ================================================================
    # 繪圖
    # ================================================================

    def _draw(self):
        self.delete("all")
        self._draw_zones()
        self._draw_grid()
        self._draw_curve()
        self._draw_handles()
        self._draw_current_indicator()

    def _draw_zones(self):
        """繪製溫度區域背景"""
        # 冷區 (20-50°C)
        x1, x2 = self._temp_to_x(20), self._temp_to_x(50)
        self.create_rectangle(x1, self._plot_y, x2, self._plot_y + self._plot_h,
                              fill=COLORS["zone_cool"], outline="")
        # 暖區 (50-75°C)
        x1, x2 = self._temp_to_x(50), self._temp_to_x(75)
        self.create_rectangle(x1, self._plot_y, x2, self._plot_y + self._plot_h,
                              fill=COLORS["zone_warm"], outline="")
        # 熱區 (75-100°C)
        x1, x2 = self._temp_to_x(75), self._temp_to_x(100)
        self.create_rectangle(x1, self._plot_y, x2, self._plot_y + self._plot_h,
                              fill=COLORS["zone_hot"], outline="")

    def _draw_grid(self):
        """繪製網格線與標籤"""
        # 垂直網格 (溫度)
        for temp in range(20, 101, 10):
            x = self._temp_to_x(temp)
            color = COLORS["grid_major"] if temp % 20 == 0 else COLORS["grid"]
            self.create_line(x, self._plot_y, x, self._plot_y + self._plot_h,
                             fill=color, width=1, dash=(2, 4) if temp % 20 != 0 else ())
            self.create_text(x, self._plot_y + self._plot_h + 12,
                             text=f"{temp}°", fill=COLORS["axis_text"],
                             font=("Segoe UI", 9))

        # 水平網格 (速度)
        for speed in range(0, 101, 20):
            y = self._speed_to_y(speed)
            color = COLORS["grid_major"] if speed % 40 == 0 else COLORS["grid"]
            self.create_line(self._plot_x, y, self._plot_x + self._plot_w, y,
                             fill=color, width=1, dash=(2, 4) if speed % 40 != 0 else ())
            self.create_text(self._plot_x - 8, y,
                             text=f"{speed}%", fill=COLORS["axis_text"],
                             font=("Segoe UI", 9), anchor="e")

        # 邊框
        self.create_rectangle(self._plot_x, self._plot_y,
                              self._plot_x + self._plot_w, self._plot_y + self._plot_h,
                              outline=COLORS["grid_major"], width=1)

    def _draw_curve(self):
        """繪製曲線"""
        pts = sorted(self._points, key=lambda p: p[0])
        if len(pts) < 2:
            return

        coords = []
        for t, s in pts:
            coords.extend([self._temp_to_x(t), self._speed_to_y(s)])

        # 曲線填充區域
        fill_coords = list(coords)
        fill_coords.extend([
            self._temp_to_x(pts[-1][0]), self._plot_y + self._plot_h,
            self._temp_to_x(pts[0][0]), self._plot_y + self._plot_h,
        ])
        self.create_polygon(fill_coords, fill=COLORS["curve_fill"], outline="")

        # 主曲線
        self.create_line(*coords, fill=COLORS["curve_line"], width=2.5, smooth=False)

    def _draw_handles(self):
        """繪製可拖曳的控制點"""
        for i, (t, s) in enumerate(self._points):
            x, y = self._temp_to_x(t), self._speed_to_y(s)
            is_dragging = (i == self._dragging_idx)

            r = HANDLE_RADIUS + 2 if is_dragging else HANDLE_RADIUS
            fill = COLORS["handle_drag"] if is_dragging else COLORS["handle_fill"]
            border = COLORS["handle_drag"] if is_dragging else COLORS["handle_border"]

            # 外光暈
            self.create_oval(x - r - 4, y - r - 4, x + r + 4, y + r + 4,
                             fill="", outline=border, width=1)
            # 主圓
            self.create_oval(x - r, y - r, x + r, y + r,
                             fill=fill, outline=border, width=2)
            # 數值標籤
            self.create_text(x, y - r - 10,
                             text=f"{t}°C {s}%",
                             fill=COLORS["label"], font=("Segoe UI", 8))

    def _draw_current_indicator(self):
        """繪製目前操作點"""
        if self._current_temp is None:
            return

        x = self._temp_to_x(self._current_temp)
        y = self._speed_to_y(self._current_speed or 0)

        # 限制在繪圖區域內
        x = max(self._plot_x, min(self._plot_x + self._plot_w, x))
        y = max(self._plot_y, min(self._plot_y + self._plot_h, y))

        # 垂直指示線
        self.create_line(x, self._plot_y, x, self._plot_y + self._plot_h,
                         fill=COLORS["current_dot"], width=1, dash=(4, 4))

        # 光暈
        for r in [16, 12, 8]:
            alpha = hex(int(255 * (1 - r / 20)))[2:].zfill(2)
            self.create_oval(x - r, y - r, x + r, y + r,
                             fill="", outline=COLORS["current_dot"], width=1)

        # 點
        self.create_oval(x - 5, y - 5, x + 5, y + 5,
                         fill=COLORS["current_dot"], outline="white", width=2)

    # ================================================================
    # 事件處理
    # ================================================================

    def _on_press(self, event):
        """尋找最近的控制點開始拖曳"""
        for i, (t, s) in enumerate(self._points):
            px, py = self._temp_to_x(t), self._speed_to_y(s)
            dist = math.hypot(event.x - px, event.y - py)
            if dist <= HANDLE_HIT_RADIUS:
                self._dragging_idx = i
                self._draw()
                return

    def _on_drag(self, event):
        """拖曳控制點"""
        if self._dragging_idx is None:
            return

        temp = self._x_to_temp(event.x)
        speed = self._y_to_speed(event.y)

        # 限制範圍
        temp = max(TEMP_MIN, min(TEMP_MAX, round(temp)))
        speed = max(SPEED_MIN, min(SPEED_MAX, round(speed)))

        # 避免與相鄰點重疊
        idx = self._dragging_idx
        pts = self._points
        if idx > 0 and temp <= pts[idx - 1][0]:
            temp = pts[idx - 1][0] + 1
        if idx < len(pts) - 1 and temp >= pts[idx + 1][0]:
            temp = pts[idx + 1][0] - 1

        pts[idx] = [int(temp), int(speed)]
        self._draw()

    def _on_release(self, event):
        """結束拖曳"""
        if self._dragging_idx is not None:
            self._dragging_idx = None
            self._points.sort(key=lambda p: p[0])
            self._draw()
            if self._on_change:
                self._on_change(self.get_points())

    def _on_double_click(self, event):
        """雙擊新增控制點"""
        # 檢查是否在繪圖區域內
        if not (self._plot_x <= event.x <= self._plot_x + self._plot_w and
                self._plot_y <= event.y <= self._plot_y + self._plot_h):
            return

        temp = round(self._x_to_temp(event.x))
        speed = round(self._y_to_speed(event.y))
        temp = max(TEMP_MIN, min(TEMP_MAX, temp))
        speed = max(SPEED_MIN, min(SPEED_MAX, speed))

        # 避免太接近現有的點
        for t, s in self._points:
            if abs(t - temp) < 3:
                return

        self._points.append([int(temp), int(speed)])
        self._points.sort(key=lambda p: p[0])
        self._draw()
        if self._on_change:
            self._on_change(self.get_points())

    def _on_right_click(self, event):
        """右鍵刪除控制點（最少保留 2 個）"""
        if len(self._points) <= 2:
            return

        for i, (t, s) in enumerate(self._points):
            px, py = self._temp_to_x(t), self._speed_to_y(s)
            if math.hypot(event.x - px, event.y - py) <= HANDLE_HIT_RADIUS:
                self._points.pop(i)
                self._draw()
                if self._on_change:
                    self._on_change(self.get_points())
                return

    def _on_resize(self, event):
        """視窗大小變更時重新計算"""
        self._width = event.width
        self._height = event.height
        self._plot_w = event.width - MARGIN_LEFT - MARGIN_RIGHT
        self._plot_h = event.height - MARGIN_TOP - MARGIN_BOTTOM
        self._draw()
