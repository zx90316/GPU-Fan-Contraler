# GPU Fan Controller — Windows 桌面應用 v2.0

## 功能

- 📊 **NVIDIA GPU 監控**：即時顯示溫度、使用率、記憶體、功耗、時脈
- 📈 **風扇溫度曲線**：可拖曳控制點的互動式曲線編輯器
- 🔄 **自動模式**：根據 GPU 溫度自動調整風扇轉速
- 📡 **BLE 自動連線**：記憶上次裝置，啟動時自動連線
- 🔧 **開機自啟動**：寫入 Windows 登錄檔
- 📌 **系統匣**：最小化到右下角通知區域
- 💾 **設定儲存**：風扇曲線、模式、裝置等設定永久保存

## 環境需求

- **Python 3.10+**
- **Windows 10/11**
- **NVIDIA GPU + 驅動程式**（nvidia-smi）
- **藍牙 BLE 4.0+**

## 安裝

```bash
cd windows-app
pip install -r requirements.txt
```

## 執行

```bash
python main.py
```

## 使用說明

### GPU 監控
- 頂部下拉選單可選擇 GPU（多卡系統）
- 左側面板即時顯示 GPU 溫度、使用率等資訊

### 風扇曲線
- **拖曳控制點**：調整溫度/速度對應關係
- **雙擊空白處**：新增控制點
- **右鍵點擊**：刪除控制點（最少保留 2 個）
- **重置預設**：恢復出廠曲線

### 控制模式
- **自動**：根據 GPU 溫度 + 風扇曲線自動調速
- **手動**：拖動滑桿或點擊快速模式按鈕

### 系統匣
- 關閉視窗或最小化 → 縮到系統匣（右下角風扇圖示）
- 右鍵系統匣圖示 → 顯示視窗 / 切換模式 / 離開
- 點擊「離開」才會真正結束程式

## 檔案結構

```
windows-app/
├── main.py              # 主程式（UI + 控制邏輯）
├── ble_service.py       # BLE 通訊服務
├── gpu_monitor.py       # NVIDIA GPU 監控
├── config.py            # 設定管理
├── fan_curve_widget.py  # 風扇曲線編輯器
├── config.json          # 使用者設定（自動產生）
├── requirements.txt     # Python 套件
└── README.md
```
