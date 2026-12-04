#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <Wire.h>
#include <Update.h>
#include "DHT20.h"
#include <OneWire.h>
#include <DallasTemperature.h>
#include "Board_Pins.h"
#include "protocol.h"

volatile bool hasOtaEnd = false;
OtaEndPacket rxOtaEnd;

int32_t lastWrittenChunkIndex = -1;
bool pendingRestart = false;
unsigned long restartAtMs = 0;

// ================= CẤU HÌNH LED TEST OTA (1 Hz = ĐẢO MỖI 500ms) =================
#define TEST_LED_PIN        10    // Chân D7 (GPIO 10) trên YoloUNO

DHT20 dht;
OneWire oneWire(PIN_DS18B20);
DallasTemperature grainSensor(&oneWire);

const unsigned long SENSOR_INTERVAL = 5000;
unsigned long lastSensorTime = 0;
uint32_t packetSeq = 0;

bool fanEnabled = false;
bool fanHasTimer = false;
unsigned long fanOffTime = 0;

// Cờ nhận lệnh từ ISR ESP-NOW
volatile bool hasFanCmd = false;
FanCommandPacket rxFanCmd;

volatile bool hasOtaBegin = false;
OtaBeginPacket rxOtaBegin;

volatile bool hasOtaChunk = false;
OtaChunkPacket rxOtaChunk;

// Trạng thái phiên OTA hiện tại
bool otaInProgress = false;
uint16_t otaTotalChunks = 0;
bool shouldRestartAfterAck = false;

void sendCommandAck(const char *cmdId, const char *status, const char *msg) {
  CommandAckPacket ack = {};
  ack.type  = PKT_COMMAND_ACK;
  ack.magic = PROTOCOL_MAGIC;
  strncpy(ack.commandId, cmdId, sizeof(ack.commandId) - 1);
  strncpy(ack.nodeId, GRAIN_NODE_ID, sizeof(ack.nodeId) - 1);
  strncpy(ack.status, status, sizeof(ack.status) - 1);
  strncpy(ack.message, msg, sizeof(ack.message) - 1);
  ack.checksum = calcChecksum((uint8_t *)&ack, sizeof(ack));

  esp_now_send(GATEWAY_MAC, (uint8_t *)&ack, sizeof(ack));
}

void setFan(bool enabled, uint16_t duration_s) {
  fanEnabled = enabled;
  digitalWrite(PIN_FAN_RELAY, fanEnabled ? HIGH : LOW);

  if (fanEnabled && duration_s > 0) {
    fanHasTimer = true;
    fanOffTime = millis() + (unsigned long)duration_s * 1000UL;
  } else {
    fanHasTimer = false;
  }
}

float estimateAirQualityPPM(uint16_t adcRaw) {
  if (adcRaw < 200) adcRaw = 200;
  return 400.0f + ((int)adcRaw - 500) * 1.0f;
}

void onDataSent(const uint8_t *mac_addr, esp_now_send_status_t status) {
  if (status != ESP_NOW_SEND_SUCCESS) {
    Serial.println("[ESP-NOW] Canh bao: Gui goi tin sang Gateway that bai!");
  }
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onDataRecv(const esp_now_recv_info_t *info, const uint8_t *incomingData, int len) {
#else
void onDataRecv(const uint8_t *mac, const uint8_t *incomingData, int len) {
#endif
  if (len < 2 || incomingData[1] != PROTOCOL_MAGIC) return;

  uint8_t pktType = incomingData[0];
  if (pktType == PKT_FAN_COMMAND && len == sizeof(FanCommandPacket)) {
    FanCommandPacket temp;
    memcpy(&temp, incomingData, sizeof(FanCommandPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&rxFanCmd, &temp, sizeof(FanCommandPacket));
      hasFanCmd = true;
    }
  } else if (pktType == PKT_OTA_BEGIN && len == sizeof(OtaBeginPacket)) {
    OtaBeginPacket temp;
    memcpy(&temp, incomingData, sizeof(OtaBeginPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&rxOtaBegin, &temp, sizeof(OtaBeginPacket));
      hasOtaBegin = true;
    }
  } else if (pktType == PKT_OTA_CHUNK && len == sizeof(OtaChunkPacket)) {
    OtaChunkPacket temp;
    memcpy(&temp, incomingData, sizeof(OtaChunkPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&rxOtaChunk, &temp, sizeof(OtaChunkPacket));
      hasOtaChunk = true;
    }
  } else if (pktType == PKT_OTA_END && len == sizeof(OtaEndPacket)) {
    OtaEndPacket temp;
    memcpy(&temp, incomingData, sizeof(OtaEndPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&rxOtaEnd, &temp, sizeof(OtaEndPacket));
      hasOtaEnd = true;
    }
  }
}

void sendTelemetry() {
  GrainTelemetryPacket pkt = {};
  pkt.type    = PKT_GRAIN_TELEMETRY;
  pkt.magic   = PROTOCOL_MAGIC;
  pkt.seq     = ++packetSeq;
  pkt.airTemp = NAN;
  pkt.airHum  = NAN;

  if (dht.isConnected() && dht.read() == DHT20_OK) {
    pkt.airTemp = dht.getTemperature();
    pkt.airHum  = dht.getHumidity();
  }

  grainSensor.requestTemperatures();
  pkt.grainTemp     = grainSensor.getTempCByIndex(0);
  pkt.mqRaw         = (uint16_t)analogRead(PIN_MQ135);
  pkt.airQualityPpm = estimateAirQualityPPM(pkt.mqRaw);
  pkt.fanState      = fanEnabled ? 1 : 0;
  pkt.checksum      = calcChecksum((uint8_t *)&pkt, sizeof(pkt));

  esp_now_send(GATEWAY_MAC, (uint8_t *)&pkt, sizeof(pkt));
}

void setup() {
  Serial.begin(115200);
  delay(500);

  pinMode(TEST_LED_PIN, OUTPUT);
  digitalWrite(TEST_LED_PIN, LOW);

  pinMode(PIN_FAN_RELAY, OUTPUT);
  digitalWrite(PIN_FAN_RELAY, LOW);

  dht.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  grainSensor.begin();

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  if (esp_now_init() != ESP_OK) return;

  esp_now_register_send_cb(onDataSent);
  esp_now_register_recv_cb(onDataRecv);

  esp_now_peer_info_t peerInfo = {};
  memcpy(peerInfo.peer_addr, GATEWAY_MAC, 6);
  peerInfo.channel = 0;
  peerInfo.encrypt = false;
  esp_now_add_peer(&peerInfo);
}

void loop() {
  unsigned long now = millis();

  // 1. Xử lý lệnh điều khiển quạt
  if (hasFanCmd) {
    hasFanCmd = false;
    bool targetState = (rxFanCmd.fanEnabled == 1);
    setFan(targetState, rxFanCmd.duration_s);
    sendCommandAck(rxFanCmd.commandId, "acknowledged",
                   targetState ? "Fan turned ON" : "Fan turned OFF");
  }

  // 0. Reboot an toàn trong loop() sau khi đã gửi xong ACK ota.end
if (pendingRestart && (millis() - restartAtMs >= 300)) {
  ESP.restart();
}

// 1. Xử lý ota.begin: Gọi Update.setMD5() SAU Update.begin()
if (hasOtaBegin) {
  hasOtaBegin = false;
  if (otaInProgress) Update.abort();
  lastWrittenChunkIndex = -1;

  rxOtaBegin.commandId[sizeof(rxOtaBegin.commandId) - 1] = '\0';
  rxOtaBegin.md5[sizeof(rxOtaBegin.md5) - 1] = '\0';
  otaTotalChunks = rxOtaBegin.totalChunks;

  if (rxOtaBegin.totalSize > 0 && Update.begin(rxOtaBegin.totalSize)) {
    if (strlen(rxOtaBegin.md5) == 32) {
      Update.setMD5(rxOtaBegin.md5); // Bắt buộc đặt SAU Update.begin()
    }
    otaInProgress = true;
    sendCommandAck(rxOtaBegin.commandId, "acknowledged", "ota_begin_ok");
  } else {
    otaInProgress = false;
    const char *err = (rxOtaBegin.totalSize == 0) ? "size_is_zero" : Update.errorString();
    sendCommandAck(rxOtaBegin.commandId, "failed", err);
  }
}

// 2. Xử lý ota.chunk: Chống ghi trùng khi PC retry và không tự gọi Update.end()
if (hasOtaChunk) {
  hasOtaChunk = false;
  char ackMsg[32];

  if (!otaInProgress) {
    sendCommandAck(rxOtaChunk.commandId, "failed", "ota_not_started");
  } else if ((int32_t)rxOtaChunk.index == lastWrittenChunkIndex) {
    // Gói retry do mất ACK trước đó -> không ghi đúp Flash, chỉ gửi lại ACK
    snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_ok", rxOtaChunk.index);
    sendCommandAck(rxOtaChunk.commandId, "acknowledged", ackMsg);
  } else if ((int32_t)rxOtaChunk.index != lastWrittenChunkIndex + 1) {
    snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_out_of_order", rxOtaChunk.index);
    sendCommandAck(rxOtaChunk.commandId, "failed", ackMsg);
  } else {
    size_t written = Update.write(rxOtaChunk.data, rxOtaChunk.dataLen);
    if (written == rxOtaChunk.dataLen) {
      lastWrittenChunkIndex = rxOtaChunk.index;
      snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_ok", rxOtaChunk.index);
      sendCommandAck(rxOtaChunk.commandId, "acknowledged", ackMsg);
    } else {
      otaInProgress = false;
      Update.abort();
      snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_write_fail", rxOtaChunk.index);
      sendCommandAck(rxOtaChunk.commandId, "failed", ackMsg);
    }
  }
}

// 3. Xử lý ota.end: Kiểm tra MD5, chốt Flash và hẹn giờ reboot trong loop()
if (hasOtaEnd) {
  hasOtaEnd = false;
  if (!otaInProgress) {
    sendCommandAck(rxOtaEnd.commandId, "failed", "ota_not_started");
  } else if (Update.end(true)) {
    otaInProgress = false;
    sendCommandAck(rxOtaEnd.commandId, "acknowledged", "ota_end_ok");
    pendingRestart = true;
    restartAtMs = millis();
  } else {
    otaInProgress = false;
    sendCommandAck(rxOtaEnd.commandId, "failed", Update.errorString());
  }
}

  // 4. Hẹn giờ tự tắt quạt
  if (fanEnabled && fanHasTimer && (long)(now - fanOffTime) >= 0) {
    setFan(false, 0);
  }

  // 5. Gửi dữ liệu cảm biến định kỳ 5 giây (tạm dừng lúc đang nạp OTA để tránh nghẽn sóng)
  if (!otaInProgress && (now - lastSensorTime >= SENSOR_INTERVAL)) {
    lastSensorTime = now;
    sendTelemetry();
  }
}