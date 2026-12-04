#include <Arduino.h>
#include <ArduinoJson.h>
#include <time.h>

// ==========================================
// CẤU HÌNH HỆ THỐNG
// ==========================================
#define LED_BUILTIN GPIO_NUM_2
const char* GATEWAY_ID      = "gw-01";
const char* OUTDOOR_NODE_ID = "outdoor-01";
const char* GRAIN_NODE_ID   = "grain-01";

const unsigned long SEND_INTERVAL = 3000; // Gửi mỗi 3 giây
const time_t BASE_TIMESTAMP = 1796200200; // 2026-12-02T08:30:00Z

unsigned long seqOutdoor = 1;
unsigned long seqGrain   = 1;
unsigned long lastSend   = 0;

// Trạng thái giả lập của kho
bool fanEnabled = false;
float simGrainTemp = 33.5; // Nhiệt độ khối hạt khởi điểm (°C)

// ==========================================
// TẠO TIMESTAMP CHUẨN UTC ISO 8601
// ==========================================
void generateTimestamp(char* buffer, size_t bufferSize) {
    time_t now = BASE_TIMESTAMP + (millis() / 1000);
    struct tm timeInfo;
    gmtime_r(&now, &timeInfo);
    strftime(buffer, bufferSize, "%Y-%m-%dT%H:%M:%SZ", &timeInfo);
}

// ==========================================
// GỬI TELEMETRY NODE NGOÀI TRỜI
// ==========================================
void sendOutdoorTelemetry() {
    char timestamp[25];
    generateTimestamp(timestamp, sizeof(timestamp));

    JsonDocument doc;
    doc["type"]       = "telemetry";
    doc["version"]    = 1;
    doc["gateway_id"] = GATEWAY_ID;
    doc["node_id"]    = OUTDOOR_NODE_ID;
    doc["sequence"]   = seqOutdoor++;
    doc["timestamp"]  = timestamp;

    JsonObject data = doc["data"].to<JsonObject>();
    data["temperature_out"] = round((random(280, 320) / 10.0) * 10) / 10.0;
    data["humidity_out"]    = round((random(600, 720) / 10.0) * 10) / 10.0;

    serializeJson(doc, Serial);
    Serial.println(); // Bắt buộc xuống dòng \n cho NDJSON
}

// ==========================================
// GỬI TELEMETRY NODE TRONG KHO + QUẠT
// ==========================================
void sendGrainTelemetry() {
    // Mô phỏng vật lý: quạt TẮT thì hạt nóng lên, quạt BẬT thì hạt nguội đi
    if (fanEnabled) {
        simGrainTemp = max(29.0f, simGrainTemp - 0.6f);
    } else {
        simGrainTemp = min(38.5f, simGrainTemp + 0.5f);
    }

    char timestamp[25];
    generateTimestamp(timestamp, sizeof(timestamp));

    JsonDocument doc;
    doc["type"]       = "telemetry";
    doc["version"]    = 1;
    doc["gateway_id"] = GATEWAY_ID;
    doc["node_id"]    = GRAIN_NODE_ID;
    doc["sequence"]   = seqGrain++;
    doc["timestamp"]  = timestamp;

    JsonObject data = doc["data"].to<JsonObject>();
    data["temperature"]        = round((simGrainTemp - 1.2) * 10) / 10.0;
    data["humidity"]           = round((random(720, 820) / 10.0) * 10) / 10.0;
    data["temperature_object"] = round(simGrainTemp * 10) / 10.0;
    data["airQuantity"]        = round((random(350, 650) / 10.0) * 10) / 10.0;
    data["fan_status"]         = fanEnabled ? "ON" : "OFF";

    serializeJson(doc, Serial);
    Serial.println();
}

// ==========================================
// GỬI PHẢN HỒI COMMAND ACK VỀ PC GATEWAY
// ==========================================
void sendCommandAck(const char* commandId, const char* targetNodeId, bool success, const char* msg) {
    char timestamp[25];
    generateTimestamp(timestamp, sizeof(timestamp));

    JsonDocument ackDoc;
    ackDoc["type"]           = "command_ack";
    ackDoc["version"]        = 1;
    ackDoc["command_id"]     = commandId;
    ackDoc["target_node_id"] = targetNodeId;
    ackDoc["status"]         = success ? "acknowledged" : "failed";
    ackDoc["timestamp"]      = timestamp;
    ackDoc["message"]        = msg;

    serializeJson(ackDoc, Serial);
    Serial.println();
}

// ==========================================
// NHẬN VÀ XỬ LÝ LỆNH TỪ PC GATEWAY
// ==========================================
void handleIncomingSerial() {
    if (!Serial.available()) return;

    String rawLine = Serial.readStringUntil('\n');
    rawLine.trim();
    if (rawLine.isEmpty()) return;

    JsonDocument cmdDoc;
    DeserializationError err = deserializeJson(cmdDoc, rawLine);
    if (err) {
        return; // Bỏ qua nếu không phải JSON hợp lệ
    }

    const char* type = cmdDoc["type"] | "";
    if (strcmp(type, "command") != 0) {
        return;
    }

    const char* commandId    = cmdDoc["command_id"] | "unknown";
    const char* targetNodeId = cmdDoc["target_node_id"] | "unknown";
    const char* action       = cmdDoc["action"] | "";

    // Xử lý lệnh điều khiển quạt
    if (strcmp(action, "fan.set") == 0) {
        if (strcmp(targetNodeId, GRAIN_NODE_ID) == 0) {
            bool enabled = cmdDoc["parameters"]["enabled"] | false;
            fanEnabled = enabled;
            digitalWrite(LED_BUILTIN, fanEnabled ? HIGH : LOW);
            sendCommandAck(
                commandId,
                targetNodeId,
                true,
                enabled ? "Fan turned ON" : "Fan turned OFF"
            );
        } else {
            sendCommandAck(commandId, targetNodeId, false, "Target node not found");
        }
    }
    // Xử lý giả lập lệnh OTA
    else if (strcmp(action, "system.ota_update") == 0) {
        sendCommandAck(commandId, targetNodeId, true, "OTA update simulated OK");
    }
    // Lệnh không hỗ trợ
    else {
        sendCommandAck(commandId, targetNodeId, false, "Unsupported action");
    }
}

// ==========================================
// SETUP & LOOP
// ==========================================
void setup() {
    Serial.begin(115200);
    pinMode(GPIO_NUM_2, OUTPUT);
    Serial.setTimeout(50); // Tránh block vòng lặp khi chờ \n
    randomSeed(analogRead(0));
    delay(1000);
}

void loop() {
    // 1. Liên tục lắng nghe lệnh từ PC Gateway gửi xuống
    handleIncomingSerial();

    // 2. Định kỳ gửi dữ liệu telemetry lên PC Gateway
    unsigned long now = millis();
    if (now - lastSend >= SEND_INTERVAL) {
        lastSend = now;
        sendOutdoorTelemetry();
        delay(50); // Giãn cách nhẹ 50ms giữa 2 gói ESP-NOW
        sendGrainTelemetry();
    }
}