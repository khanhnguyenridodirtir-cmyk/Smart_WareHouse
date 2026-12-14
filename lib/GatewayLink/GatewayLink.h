#pragma once
#include <Arduino.h>
#include <esp_idf_version.h>
#include <esp_now.h>
#include "protocol.h"

class GatewayLink {
 public:
  explicit GatewayLink(const char *nodeId);

  bool begin();
  const char *nodeId() const { return nodeId_; }

  template <typename TPacket>
  bool sendPacket(TPacket &pkt) {
    Protocol::seal(pkt);
    return sendRaw(reinterpret_cast<const uint8_t *>(&pkt), sizeof(TPacket));
  }

  bool sendOutdoorTelemetry(uint32_t seq, float tempOut, float humOut);
  bool sendGrainTelemetry(uint32_t seq, float airTemp, float airHum, float grainTemp,
                          uint16_t mqRaw, float airQualityPpm, bool fanOn);

  bool sendAck(const char *cmdId, const char *status, const char *message);

  bool popFanCommand(Protocol::FanCommandPacket &out) { return popSlot(fanCmdSlot_, out); }
  bool popOtaBegin(Protocol::OtaBeginPacket &out)     { return popSlot(otaBeginSlot_, out); }
  bool popOtaChunk(Protocol::OtaChunkPacket &out)     { return popSlot(otaChunkSlot_, out); }
  bool popOtaEnd(Protocol::OtaEndPacket &out)         { return popSlot(otaEndSlot_, out); }

 private:
  template <typename TPacket>
  struct PacketSlot {
    bool    ready = false;
    TPacket data{};
  };

  char nodeId_[sizeof(Protocol::CommandAckPacket::nodeId)];
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;

  PacketSlot<Protocol::FanCommandPacket> fanCmdSlot_{};
  PacketSlot<Protocol::OtaBeginPacket>   otaBeginSlot_{};
  PacketSlot<Protocol::OtaChunkPacket>   otaChunkSlot_{};
  PacketSlot<Protocol::OtaEndPacket>     otaEndSlot_{};

  static GatewayLink *instance_;

  template <typename TPacket>
  void storeSlot(PacketSlot<TPacket> &slot, const uint8_t *raw, int len) {
    TPacket pkt{};
    if (!Protocol::tryDecode(raw, len, pkt)) return;
    portENTER_CRITICAL(&mux_);
    slot.data  = pkt;
    slot.ready = true;
    portEXIT_CRITICAL(&mux_);
  }

  template <typename TPacket>
  bool popSlot(PacketSlot<TPacket> &slot, TPacket &out) {
    portENTER_CRITICAL(&mux_);
    if (!slot.ready) {
      portEXIT_CRITICAL(&mux_);
      return false;
    }
    out        = slot.data;
    slot.ready = false;
    portEXIT_CRITICAL(&mux_);
    return true;
  }

  bool sendRaw(const uint8_t *data, size_t len);
  void handleReceive(const uint8_t *data, int len);

  static void onDataSent(const uint8_t *macAddr, esp_now_send_status_t status);
#if ESP_IDF_VERSION_MAJOR >= 5
  static void onDataRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len);
#else
  static void onDataRecv(const uint8_t *macAddr, const uint8_t *data, int len);
#endif
};