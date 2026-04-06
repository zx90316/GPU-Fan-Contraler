/*
 * GPU Fan Controller — ESP32-CAM 韌體
 * 
 * 功能：
 *   - BLE Server 接收風扇速度指令 (0-100)
 *   - 25kHz PWM 輸出控制 4-PIN 風扇 (GPIO 2)
 *   - TACH 訊號讀取風扇實際 RPM (GPIO 14，需外部分壓器)
 *   - 每 2 秒透過 BLE Notify 回報 RPM
 * 
 * 腳位分配：
 *   GPIO 1  (U0T) — USB Serial TX（除錯）
 *   GPIO 3  (U0R) — USB Serial RX（除錯）
 *   GPIO 2         — PWM 輸出 → 風扇 PIN4
 *   GPIO 14        — TACH 輸入 ← 風扇 PIN3（經分壓器 12V→3.3V）
 * 
 * 4-PIN 風扇 PWM 規範：
 *   頻率：25kHz（範圍 21-28kHz）
 *   Duty：0% = 最低轉速，100% = 全速
 */

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// ============================================================
// 腳位定義
// ============================================================
#define PWM_PIN       2     // PWM 輸出到風扇
#define TACH_PIN      14    // 風扇轉速計輸入（需分壓器）

// ============================================================
// PWM 設定
// ============================================================
#define PWM_FREQ      25000  // 25 kHz
#define PWM_RESOLUTION 8     // 8-bit (0-255)

// ============================================================
// BLE UUIDs
// ============================================================
#define SERVICE_UUID           "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
#define FAN_SPEED_CHAR_UUID    "beb5483e-36e1-4688-b7f5-ea07361b26a8"  // Write: 0-100
#define RPM_CHAR_UUID          "1c95d5e3-d8f7-413a-bf3d-7a2e5d7be87e"  // Notify: uint16

// ============================================================
// 全域變數
// ============================================================
BLEServer*          pServer          = nullptr;
BLECharacteristic*  pFanSpeedChar    = nullptr;
BLECharacteristic*  pRpmChar         = nullptr;

bool     deviceConnected    = false;
bool     oldDeviceConnected = false;
uint8_t  fanSpeedPercent    = 0;       // 目前設定速度 (0-100)

// TACH 計數（含軟體防彈跳）
volatile unsigned long tachPulseCount  = 0;
volatile unsigned long lastTachMicros  = 0;
unsigned long lastRpmCalcTime          = 0;
uint16_t     currentRpm                = 0;

// TACH 最小脈衝間隔（微秒）
// 4,000 RPM 風扇 = 133 Hz (每轉2脈衝) → 每脈衝 ~7500µs
// 設定 2500µs 可過濾 25kHz PWM 電磁干擾，同時支援最高 ~12,000 RPM
const unsigned long TACH_MIN_INTERVAL_US = 2500;

// RPM 合理上限（PC 風扇通常 < 5000 RPM）
const uint16_t RPM_MAX = 10000;

// RPM 回報間隔
const unsigned long rpmInterval = 2000; // 2 秒

// ============================================================
// TACH 中斷服務程式（含軟體防彈跳）
// ============================================================
void IRAM_ATTR tachISR() {
    unsigned long now = micros();
    if (now - lastTachMicros >= TACH_MIN_INTERVAL_US) {
        tachPulseCount++;
        lastTachMicros = now;
    }
}

// ============================================================
// BLE Server 回呼
// ============================================================
class ServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer* pServer) override {
        deviceConnected = true;
        Serial.println("[BLE] 裝置已連線");
    }

    void onDisconnect(BLEServer* pServer) override {
        deviceConnected = false;
        Serial.println("[BLE] 裝置已斷線");
    }
};

// ============================================================
// Fan Speed Write 回呼
// ============================================================
class FanSpeedCallbacks : public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic* pCharacteristic) override {
        String value = pCharacteristic->getValue();
        if (value.length() > 0) {
            uint8_t speed = (uint8_t)value[0];
            
            // 限制範圍 0-100
            if (speed > 100) speed = 100;
            
            fanSpeedPercent = speed;
            Serial.printf("[BLE] 收到風扇速度: %d%%\n", speed);
            
            applyFanSpeed();
        }
    }
};

// ============================================================
// 套用風扇速度
// ============================================================
void applyFanSpeed() {
    uint32_t duty = map(fanSpeedPercent, 0, 100, 0, 255);
    ledcWrite(PWM_PIN, duty);
    Serial.printf("[PWM] 輸出 Duty: %d/255 (%d%%)\n", duty, fanSpeedPercent);
}

// ============================================================
// 計算 RPM
// 4-PIN 風扇每轉產生 2 個脈衝
// RPM = (pulseCount / 2) * (60 / deltaSeconds)
// ============================================================
void calculateRpm() {
    unsigned long now = millis();
    unsigned long elapsed = now - lastRpmCalcTime;
    
    if (elapsed >= rpmInterval) {
        // 原子讀取並重置計數器
        noInterrupts();
        unsigned long pulses = tachPulseCount;
        tachPulseCount = 0;
        interrupts();
        
        // 計算 RPM：每轉 2 脈衝
        float seconds = elapsed / 1000.0;
        unsigned long calcRpm = (unsigned long)((pulses / 2.0) * (60.0 / seconds));
        
        // 限制 RPM 上限（過濾異常值）
        if (calcRpm > RPM_MAX) calcRpm = 0;  // 超過上限視為雜訊，歸零
        currentRpm = (uint16_t)calcRpm;
        
        lastRpmCalcTime = now;
        
        Serial.printf("[TACH] 脈衝: %lu, RPM: %u\n", pulses, currentRpm);
        
        // 透過 BLE 通知 RPM
        if (deviceConnected) {
            uint8_t rpmBytes[2];
            rpmBytes[0] = currentRpm & 0xFF;         // Low byte
            rpmBytes[1] = (currentRpm >> 8) & 0xFF;   // High byte
            pRpmChar->setValue(rpmBytes, 2);
            pRpmChar->notify();
        }
    }
}


// ============================================================
// Setup
// ============================================================
void setup() {
    Serial.begin(115200);
    Serial.println("\n=============================");
    Serial.println("  GPU Fan Controller v1.0");
    Serial.println("=============================\n");
    
    // --- 腳位初始化 ---
    // TACH 輸入（外部分壓器提供電壓）
    pinMode(TACH_PIN, INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(TACH_PIN), tachISR, FALLING);
    
    // --- PWM 初始化 ---
    // 新版 ESP32 Arduino Core (3.x) 使用 ledcAttach
    #if ESP_ARDUINO_VERSION_MAJOR >= 3
        ledcAttach(PWM_PIN, PWM_FREQ, PWM_RESOLUTION);
    #else
        ledcSetup(0, PWM_FREQ, PWM_RESOLUTION);
        ledcAttachPin(PWM_PIN, 0);
    #endif
    ledcWrite(PWM_PIN, 0);  // 初始停止
    Serial.println("[PWM] 25kHz PWM 已初始化 (GPIO 2)");
    
    // --- BLE 初始化 ---
    BLEDevice::init("GPU-Fan-Ctrl");
    
    pServer = BLEDevice::createServer();
    pServer->setCallbacks(new ServerCallbacks());
    
    // 建立 GATT Service
    BLEService* pService = pServer->createService(SERVICE_UUID);
    
    // 風扇速度 Characteristic（可寫入）
    pFanSpeedChar = pService->createCharacteristic(
        FAN_SPEED_CHAR_UUID,
        BLECharacteristic::PROPERTY_READ |
        BLECharacteristic::PROPERTY_WRITE
    );
    pFanSpeedChar->setCallbacks(new FanSpeedCallbacks());
    uint8_t initSpeed = 0;
    pFanSpeedChar->setValue(&initSpeed, 1);
    
    // RPM Characteristic（可通知）
    pRpmChar = pService->createCharacteristic(
        RPM_CHAR_UUID,
        BLECharacteristic::PROPERTY_READ |
        BLECharacteristic::PROPERTY_NOTIFY
    );
    // 加入 Client Characteristic Configuration Descriptor (CCCD)
    pRpmChar->addDescriptor(new BLE2902());
    uint16_t initRpm = 0;
    pRpmChar->setValue((uint8_t*)&initRpm, 2);
    
    // 啟動服務
    pService->start();
    
    // 開始廣播
    BLEAdvertising* pAdvertising = BLEDevice::getAdvertising();
    pAdvertising->addServiceUUID(SERVICE_UUID);
    pAdvertising->setScanResponse(true);
    pAdvertising->setMinPreferred(0x06);  // 建議連線間隔
    pAdvertising->setMinPreferred(0x12);
    BLEDevice::startAdvertising();
    
    Serial.println("[BLE] 廣播中... 裝置名稱: GPU-Fan-Ctrl");
    Serial.printf("[BLE] Service UUID: %s\n", SERVICE_UUID);
    
    lastRpmCalcTime = millis();
    
    Serial.println("\n[系統] 初始化完成，等待連線...\n");
}

// ============================================================
// Loop
// ============================================================
void loop() {
    // 計算並回報 RPM
    calculateRpm();
    
    // 處理 BLE 連線/斷線事件
    if (!deviceConnected && oldDeviceConnected) {
        // 剛斷線 — 重新開始廣播
        delay(500);
        pServer->startAdvertising();
        Serial.println("[BLE] 重新廣播...");
        oldDeviceConnected = deviceConnected;
    }
    
    if (deviceConnected && !oldDeviceConnected) {
        // 剛連線
        oldDeviceConnected = deviceConnected;
    }
    
    delay(10);  // 減少 CPU 負載
}
