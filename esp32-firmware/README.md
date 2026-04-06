# ESP32-CAM 風扇控制韌體

## 環境需求

### Arduino IDE 設定
1. 開啟 Arduino IDE
2. **檔案** → **偏好設定** → **額外的開發板管理員網址** 加入：
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
3. **工具** → **開發板** → **開發板管理員** → 搜尋 `esp32` → 安裝 **esp32 by Espressif Systems**

### 開發板設定
| 項目 | 設定值 |
|------|--------|
| 開發板 | AI Thinker ESP32-CAM |
| Upload Speed | 115200 |
| CPU Frequency | 240MHz |
| Flash Frequency | 80MHz |
| Flash Mode | QIO |
| Partition Scheme | Huge APP (3MB No OTA) |

### 所需函式庫
韌體僅使用 ESP32 內建函式庫，無需額外安裝：
- `BLEDevice.h`（ESP32 BLE Arduino）
- `BLEServer.h`
- `BLEUtils.h`
- `BLE2902.h`

## 燒錄步驟

1. 使用 USB-to-Serial 模塊連接 ESP32-CAM：
   ```
   USB 模塊    ESP32-CAM
   RXD    →    U0T (GPIO 1)
   TXD    →    U0R (GPIO 3)
   +5V    →    5V
   GND    →    GND
   ```

2. **進入燒錄模式**：將 GPIO 0 接地（接 GND），然後按下 Reset 按鈕

3. 在 Arduino IDE 中選擇正確的 COM Port

4. 點擊「上傳」

5. 上傳完成後，**斷開 GPIO 0 與 GND 的連接**，按下 Reset 按鈕重新啟動

6. 開啟 Serial Monitor（115200 baud）確認輸出：
   ```
   =============================
     GPU Fan Controller v1.0
   =============================
   
   [PWM] 25kHz PWM 已初始化 (GPIO 2)
   [BLE] 廣播中... 裝置名稱: GPU-Fan-Ctrl
   [系統] 初始化完成，等待連線...
   ```

## 接線圖

```
ESP32-CAM          4-PIN 風扇              12V 電源
─────────          ─────────              ─────────
GPIO 2  ─────────→ PIN 4 (PWM)
GPIO 14 ←─────────  PIN 3 (TACH)
                   PIN 2 (+12V) ←──────── +12V
GND ─────────────→ PIN 1 (GND)  ←──────── GND

TACH 接線：
  風扇 TACH (PIN 3) 直接接 GPIO 14（使用 ESP32 內部上拉）
```

## BLE 協議

| 項目 | UUID |
|------|------|
| Service | `4fafc201-1fb5-459e-8fcc-c5c9c331914b` |
| Fan Speed (Write) | `beb5483e-36e1-4688-b7f5-ea07361b26a8` |
| RPM (Notify) | `1c95d5e3-d8f7-413a-bf3d-7a2e5d7be87e` |

- **Fan Speed**：寫入 1 byte (0-100)，表示風扇速度百分比
- **RPM**：通知 2 bytes (uint16, little-endian)，表示實際轉速
