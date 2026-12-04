#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <Arduino.h>

#define PROTOCOL_MAGIC    0xA5
#define PROTOCOL_VERSION  1
#define GATEWAY_ID        "gw-01"
#define GRAIN_NODE_ID     "grain-01"
#define OUTDOOR_NODE_ID   "outdoor-01"
#define OTA_MAX_CHUNK     128

// Địa chỉ MAC cố định của ESP32 DevKit (Gateway): 6C:C8:40:8C:CB:80
static const uint8_t GATEWAY_MAC[6] = {0x6C, 0xC8, 0x40, 0x8C, 0xCB, 0x80};

enum PacketType : uint8_t {
  PKT_GRAIN_TELEMETRY   = 0x01,
  PKT_OUTDOOR_TELEMETRY = 0x02,
  PKT_FAN_COMMAND       = 0x10,
  PKT_OTA_BEGIN         = 0x20,
  PKT_OTA_CHUNK         = 0x21,
  PKT_OTA_END           = 0x22,
  PKT_COMMAND_ACK       = 0x30
};

// 1. Telemetry từ Grain Node (26 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;          // PKT_GRAIN_TELEMETRY
  uint8_t  magic;         // PROTOCOL_MAGIC
  uint32_t seq;
  float    airTemp;
  float    airHum;
  float    grainTemp;
  uint16_t mqRaw;
  float    airQualityPpm;
  uint8_t  fanState;      // 1 = ON, 0 = OFF
  uint8_t  checksum;
} GrainTelemetryPacket;

// 2. Telemetry từ Outdoor Node (15 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;          // PKT_OUTDOOR_TELEMETRY
  uint8_t  magic;         // PROTOCOL_MAGIC
  uint32_t seq;
  float    tempOut;
  float    humOut;
  uint8_t  checksum;
} OutdoorTelemetryPacket;

// 3. Lệnh điều khiển quạt: action = "fan.set" (38 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;          // PKT_FAN_COMMAND
  uint8_t  magic;         // PROTOCOL_MAGIC
  char     commandId[32]; // VD: "cmd-20261202-a1b2c3"
  uint8_t  fanEnabled;    // 1 = true, 0 = false
  uint16_t duration_s;    // Thời gian chạy (giây)
  uint8_t  checksum;
} FanCommandPacket;

// 4. Lệnh bắt đầu OTA: action = "ota.begin" (92 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;            // PKT_OTA_BEGIN
  uint8_t  magic;           // PROTOCOL_MAGIC
  char     commandId[32];
  char     firmwareVer[16];
  uint32_t totalSize;
  uint16_t chunkSize;
  uint16_t totalChunks;
  char     md5[33];
  uint8_t  checksum;
} OtaBeginPacket;

// 5. Gói dữ liệu OTA từng mảnh: type = "ota_chunk" (166 bytes < 250 bytes ESP-NOW)
typedef struct __attribute__((packed)) {
  uint8_t  type;                 // PKT_OTA_CHUNK
  uint8_t  magic;                // PROTOCOL_MAGIC
  char     commandId[32];
  uint16_t index;
  uint8_t  dataLen;              // Số byte thực tế trong data (tối đa 128)
  uint8_t  data[OTA_MAX_CHUNK];  // Dữ liệu nhị phân đã giải mã Base64
  uint8_t  checksum;
} OtaChunkPacket;

// 6. Gói phản hồi xác nhận từ Node gửi về Gateway (99 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;          // PKT_COMMAND_ACK
  uint8_t  magic;         // PROTOCOL_MAGIC
  char     commandId[32];
  char     nodeId[16];    // "grain-01" hoặc "outdoor-01"
  char     status[16];    // "acknowledged" hoặc "error"
  char     message[32];   // VD: "Fan turned ON", "chunk_0_ok"
  uint8_t  checksum;
} CommandAckPacket;

// 7. Gói kết thúc OTA: action = "ota.end" (35 bytes)
typedef struct __attribute__((packed)) {
  uint8_t  type;          // PKT_OTA_END
  uint8_t  magic;         // PROTOCOL_MAGIC
  char     commandId[32]; // Khớp 32 bytes với OtaBeginPacket
  uint8_t  checksum;      // Khớp 1 byte với calcChecksum()
} OtaEndPacket;

inline uint8_t calcChecksum(const uint8_t *data, size_t len) {
  uint8_t sum = 0;
  for (size_t i = 0; i + 1 < len; i++) {
    sum ^= data[i];
  }
  return sum;
}

#endif // PROTOCOL_H