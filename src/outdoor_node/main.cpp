#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <Update.h>
#include "protocol.h"
#include "Read_Temp_Hum.h"

// ================= CẤU HÌNH CẢM BIẾN RS485 =================
#define YOLO_UART_TX_PIN  6     // Chân D3 của YoloUNO -> nối thẳng chân TX của module RS485
#define YOLO_UART_RX_PIN  7     // Chân D4 của YoloUNO -> nối thẳng chân RX của module RS485

#define MODBUS_SLAVE_ID   4     // Slave ID của cảm biến
#define MODBUS_BAUD       9600  // Đổi thành 4800 nếu cảm biến dùng tốc độ 4800
#define MODBUS_NUM_REG    2     // Index 0: Nhiệt độ, Index 1: Độ ẩm

// Khởi tạo đối tượng cảm biến theo đúng thứ tự tham số của Read_Temp_Hum.h:
// (SlaveID, BAUDRATE, TX_PIN, RX_PIN, NUM_REG, &Serial1)
RS485_SENSOR_TO_UART rs485Sensor(
  MODBUS_SLAVE_ID,
  MODBUS_BAUD,
  YOLO_UART_TX_PIN,
  YOLO_UART_RX_PIN,
  MODBUS_NUM_REG,
  &Serial1
);

const unsigned long SENSOR_INTERVAL = 6000; // Chu kỳ đọc & gửi dữ liệu: 6 giây
unsigned long lastSensorTime = 0;
uint32_t packetSeq = 0;

// ================= BIẾN TRẠNG THÁI OTA KHÔNG DÂY =================
volatile bool hasOtaBegin = false;
OtaBeginPacket rxOtaBegin;

volatile bool hasOtaChunk = false;
OtaChunkPacket rxOtaChunk;

bool otaInProgress = false;
uint16_t otaTotalChunks = 0;
bool shouldRestartAfterAck = false;

// ================= GỬI PHẢN HỒI ACK QUA ESP-NOW =================
void sendCommandAck(const char *cmdId, const char *status, const char *msg) {
  CommandAckPacket ack = {};
  ack.type  = PKT_COMMAND_ACK;
  ack.magic = PROTOCOL_MAGIC;
  strncpy(ack.commandId, cmdId, sizeof(ack.commandId) - 1);
  strncpy(ack.nodeId, OUTDOOR_NODE_ID, sizeof(ack.nodeId) - 1);
  strncpy(ack.status, status, sizeof(ack.status) - 1);
  strncpy(ack.message, msg, sizeof(ack.message) - 1);
  ack.checksum = calcChecksum((uint8_t *)&ack, sizeof(ack));

  esp_now_send(GATEWAY_MAC, (uint8_t *)&ack, sizeof(ack));
}

void onDataSent(const uint8_t *mac_addr, esp_now_send_status_t status) {
  if (status != ESP_NOW_SEND_SUCCESS) {
    Serial.println("[ESP-NOW] Canh bao: Gui goi tin sang Gateway that bai!");
  }
  if (shouldRestartAfterAck) {
    delay(200);
    ESP.restart();
  }
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onDataRecv(const esp_now_recv_info_t *info, const uint8_t *incomingData, int len) {
#else
void onDataRecv(const uint8_t *mac, const uint8_t *incomingData, int len) {
#endif
  if (len < 2 || incomingData[1] != PROTOCOL_MAGIC) return;

  uint8_t pktType = incomingData[0];
  if (pktType == PKT_OTA_BEGIN && len == sizeof(OtaBeginPacket)) {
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
  }
}

// ================= ĐỌC CẢM BIẾN & GỬI TELEMETRY =================
void sendTelemetry() {
  rs485Sensor.ReadSensor();

  DataFormSensor tempReg = rs485Sensor.GetData(0); // Index 0: Nhiệt độ
  DataFormSensor humReg  = rs485Sensor.GetData(1); // Index 1: Độ ẩm

  OutdoorTelemetryPacket pkt = {};
  pkt.type    = PKT_OUTDOOR_TELEMETRY;
  pkt.magic   = PROTOCOL_MAGIC;
  pkt.seq     = ++packetSeq;
  pkt.tempOut = (tempReg.flag == 1) ? tempReg.Data : NAN;
  pkt.humOut  = (humReg.flag  == 1) ? humReg.Data  : NAN;

  if (tempReg.flag == 1 && humReg.flag == 1) {
    Serial.printf("[OUTDOOR] Seq=%lu | Temp=%.1f C | Hum=%.1f %%\n",
                  (unsigned long)pkt.seq, pkt.tempOut, pkt.humOut);
  } else {
    Serial.printf("[OUTDOOR] Seq=%lu | Loi doc thanh ghi (TempFlag=%u, HumFlag=%u)\n",
                  (unsigned long)pkt.seq, tempReg.flag, humReg.flag);
  }

  pkt.checksum = calcChecksum((uint8_t *)&pkt, sizeof(pkt));
  esp_now_send(GATEWAY_MAC, (uint8_t *)&pkt, sizeof(pkt));
}

void setup() {
  Serial.begin(115200);
  delay(800);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  Serial.print("MAC Outdoor Node (outdoor-01): ");
  Serial.println(WiFi.macAddress());

  if (esp_now_init() != ESP_OK) {
    Serial.println("[LOI] Khoi tao ESP-NOW that bai!");
    return;
  }

  esp_now_register_send_cb(onDataSent);
  esp_now_register_recv_cb(onDataRecv);

  esp_now_peer_info_t peerInfo = {};
  memcpy(peerInfo.peer_addr, GATEWAY_MAC, 6);
  peerInfo.channel = 0;
  peerInfo.encrypt = false;
  esp_now_add_peer(&peerInfo);

  // Khởi tạo cổng Serial1 cho cảm biến RS485
  rs485Sensor.begin();
  Serial.println("[OUTDOOR] Khoi dong hoan tat, bat dau doc cam bien...");
}

void loop() {
  unsigned long now = millis();

  // 1. Khởi tạo OTA không dây (ota.begin)
  if (hasOtaBegin) {
    hasOtaBegin = false;
    if (otaInProgress) Update.abort();

    // Đảm bảo chuỗi luôn có ký tự kết thúc null để tránh tràn bộ nhớ gây reset
    rxOtaBegin.commandId[sizeof(rxOtaBegin.commandId) - 1] = '\0';
    rxOtaBegin.md5[sizeof(rxOtaBegin.md5) - 1] = '\0';

    Serial.printf("[OTA] Nhan ota.begin: size=%lu bytes | chunks=%u | md5=%s\n",
                  (unsigned long)rxOtaBegin.totalSize,
                  rxOtaBegin.totalChunks,
                  rxOtaBegin.md5);

    otaTotalChunks = rxOtaBegin.totalChunks;
    if (strlen(rxOtaBegin.md5) == 32) {
      Update.setMD5(rxOtaBegin.md5);
    }

    if (rxOtaBegin.totalSize > 0 && Update.begin(rxOtaBegin.totalSize)) {
      otaInProgress = true;
      Serial.println("[OTA] Update.begin OK -> Gui acknowledged");
      sendCommandAck(rxOtaBegin.commandId, "acknowledged", "ota_begin_ok");
    } else {
      otaInProgress = false;
      const char *errStr = (rxOtaBegin.totalSize == 0) ? "size_is_zero" : Update.errorString();
      Serial.printf("[OTA] Update.begin THAT BAI: %s\n", errStr);
      sendCommandAck(rxOtaBegin.commandId, "failed", errStr);
    }
  }

  // 2. Ghi từng mảnh firmware OTA (ota_chunk)
  if (hasOtaChunk) {
    hasOtaChunk = false;
    char ackMsg[32];

    if (!otaInProgress) {
      sendCommandAck(rxOtaChunk.commandId, "error", "ota_not_started");
    } else {
      size_t written = Update.write(rxOtaChunk.data, rxOtaChunk.dataLen);
      if (written == rxOtaChunk.dataLen) {
        if (rxOtaChunk.index + 1 >= otaTotalChunks) {
          if (Update.end(true)) {
            otaInProgress = false;
            snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_ok", rxOtaChunk.index);
            shouldRestartAfterAck = true;
            Serial.println("[OTA] Hoan tat 100%! Dang khoi dong lai...");
            sendCommandAck(rxOtaChunk.commandId, "acknowledged", ackMsg);
          } else {
            otaInProgress = false;
            sendCommandAck(rxOtaChunk.commandId, "error", "ota_md5_or_end_failed");
          }
        } else {
          snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_ok", rxOtaChunk.index);
          sendCommandAck(rxOtaChunk.commandId, "acknowledged", ackMsg);
        }
      } else {
        otaInProgress = false;
        Update.abort();
        snprintf(ackMsg, sizeof(ackMsg), "chunk_%u_write_fail", rxOtaChunk.index);
        sendCommandAck(rxOtaChunk.commandId, "error", ackMsg);
      }
    }
  }

  // 3. Đọc cảm biến RS485 và gửi ESP-NOW mỗi 6 giây
  if (!otaInProgress && (now - lastSensorTime >= SENSOR_INTERVAL)) {
    lastSensorTime = now;
    sendTelemetry();
  }
}