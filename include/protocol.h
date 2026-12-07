#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <Arduino.h>
#include <cstring>

namespace Protocol {

// Địa chỉ MAC cố định của ESP32 DevKit (Gateway): 6C:C8:40:8C:CB:80
constexpr uint8_t  GATEWAY_MAC[6]    = {0x6C, 0xC8, 0x40, 0x8C, 0xCB, 0x80};

constexpr uint8_t  MAGIC             = 0xA5;
constexpr uint8_t  VERSION           = 1;
constexpr size_t   MAX_ESPNOW_BYTES  = 250;
constexpr size_t   OTA_MAX_CHUNK     = 192;

constexpr char     GATEWAY_ID[]      = "gw-01";
constexpr char     GRAIN_NODE_ID[]   = "grain-01";
constexpr char     OUTDOOR_NODE_ID[] = "outdoor-01";

enum class PacketType : uint8_t {
  GrainTelemetry   = 0x01,
  OutdoorTelemetry = 0x02,
  FanCommand       = 0x10,
  OtaBegin         = 0x20,
  OtaChunk         = 0x21,
  OtaEnd           = 0x22,
  CommandAck       = 0x30
};

inline uint8_t calcChecksum(const uint8_t *data, size_t len) {
  uint8_t sum = 0;
  for (size_t i = 0; i + 1 < len; ++i) {
    sum ^= data[i];
  }
  return sum;
}

template <size_t N>
inline void copyStr(char (&dst)[N], const char *src) {
  if (!src) {
    dst[0] = '\0';
    return;
  }
  std::strncpy(dst, src, N - 1);
  dst[N - 1] = '\0';
}

// 1. Telemetry từ Grain Node (26 bytes)
struct __attribute__((packed)) GrainTelemetryPacket {
  static constexpr PacketType TYPE = PacketType::GrainTelemetry;
  uint8_t  type;
  uint8_t  magic;
  uint32_t seq;
  float    airTemp;
  float    airHum;
  float    grainTemp;
  uint16_t mqRaw;
  float    airQualityPpm;
  uint8_t  fanState;
  uint8_t  checksum;
};

// 2. Telemetry từ Outdoor Node (15 bytes)
struct __attribute__((packed)) OutdoorTelemetryPacket {
  static constexpr PacketType TYPE = PacketType::OutdoorTelemetry;
  uint8_t  type;
  uint8_t  magic;
  uint32_t seq;
  float    tempOut;
  float    humOut;
  uint8_t  checksum;
};

// 3. Lệnh điều khiển quạt: action = "fan.set" (38 bytes)
struct __attribute__((packed)) FanCommandPacket {
  static constexpr PacketType TYPE = PacketType::FanCommand;
  uint8_t  type;
  uint8_t  magic;
  char     commandId[32];
  uint8_t  fanEnabled;
  uint16_t duration_s;
  uint8_t  checksum;
};

// 4. Lệnh bắt đầu OTA: action = "ota.begin" (92 bytes)
struct __attribute__((packed)) OtaBeginPacket {
  static constexpr PacketType TYPE = PacketType::OtaBegin;
  uint8_t  type;
  uint8_t  magic;
  char     commandId[32];
  char     firmwareVer[16];
  uint32_t totalSize;
  uint16_t chunkSize;
  uint16_t totalChunks;
  char     md5[33];
  uint8_t  checksum;
};

// 5. Gói dữ liệu OTA từng mảnh: action = "ota.chunk" (230 bytes <= 250 bytes)
struct __attribute__((packed)) OtaChunkPacket {
  static constexpr PacketType TYPE = PacketType::OtaChunk;
  uint8_t  type;
  uint8_t  magic;
  char     commandId[32];
  uint16_t index;
  uint8_t  dataLen;
  uint8_t  data[OTA_MAX_CHUNK];
  uint8_t  checksum;
};

// 6. Gói phản hồi xác nhận từ Node gửi về Gateway (99 bytes)
struct __attribute__((packed)) CommandAckPacket {
  static constexpr PacketType TYPE = PacketType::CommandAck;
  uint8_t  type;
  uint8_t  magic;
  char     commandId[32];
  char     nodeId[16];
  char     status[16];
  char     message[32];
  uint8_t  checksum;
};

// 7. Gói kết thúc OTA: action = "ota.end" (35 bytes)
struct __attribute__((packed)) OtaEndPacket {
  static constexpr PacketType TYPE = PacketType::OtaEnd;
  uint8_t  type;
  uint8_t  magic;
  char     commandId[32];
  uint8_t  checksum;
};

// Kiểm tra trần 250 byte của ESP-NOW ngay lúc biên dịch
static_assert(sizeof(GrainTelemetryPacket)   <= MAX_ESPNOW_BYTES, "GrainTelemetryPacket vuot 250B");
static_assert(sizeof(OutdoorTelemetryPacket) <= MAX_ESPNOW_BYTES, "OutdoorTelemetryPacket vuot 250B");
static_assert(sizeof(FanCommandPacket)       <= MAX_ESPNOW_BYTES, "FanCommandPacket vuot 250B");
static_assert(sizeof(OtaBeginPacket)         <= MAX_ESPNOW_BYTES, "OtaBeginPacket vuot 250B");
static_assert(sizeof(OtaChunkPacket)         <= MAX_ESPNOW_BYTES, "OtaChunkPacket vuot 250B");
static_assert(sizeof(CommandAckPacket)       <= MAX_ESPNOW_BYTES, "CommandAckPacket vuot 250B");
static_assert(sizeof(OtaEndPacket)           <= MAX_ESPNOW_BYTES, "OtaEndPacket vuot 250B");

// Đóng gói header & checksum trước khi gửi qua ESP-NOW
template <typename TPacket>
inline void seal(TPacket &pkt) {
  pkt.type     = static_cast<uint8_t>(TPacket::TYPE);
  pkt.magic    = MAGIC;
  pkt.checksum = calcChecksum(reinterpret_cast<const uint8_t *>(&pkt), sizeof(TPacket));
}

// Xác thực độ dài, magic byte và checksum khi nhận gói tin thô
template <typename TPacket>
inline bool tryDecode(const uint8_t *raw, int len, TPacket &out) {
  if (raw == nullptr || len != static_cast<int>(sizeof(TPacket))) return false;
  if (raw[0] != static_cast<uint8_t>(TPacket::TYPE) || raw[1] != MAGIC) return false;

  TPacket temp;
  std::memcpy(&temp, raw, sizeof(TPacket));
  if (temp.checksum != calcChecksum(reinterpret_cast<const uint8_t *>(&temp), sizeof(TPacket))) {
    return false;
  }
  out = temp;
  return true;
}

}  // namespace Protocol

#endif  // PROTOCOL_H