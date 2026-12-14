#pragma once

#include <Arduino.h>
#include <esp_idf_version.h>
#include <esp_now.h>
#include <cstring>
#include "protocol.h"

class EspNowHub {
public:
  enum class SendResult;

private:
  struct PeerEntry {
    uint8_t mac[6]     = {0};
    bool    registered = false;
  };

  template <typename TPacket>
  struct RxSlot {
    bool    ready  = false;
    uint8_t mac[6] = {0};
    TPacket data{};
  };

  static EspNowHub *instance_;
  portMUX_TYPE      mux_ = portMUX_INITIALIZER_UNLOCKED;

  PeerEntry grainPeer_;
  PeerEntry outdoorPeer_;

  RxSlot<Protocol::GrainTelemetryPacket>   grainSlot_{};
  RxSlot<Protocol::OutdoorTelemetryPacket> outdoorSlot_{};
  RxSlot<Protocol::CommandAckPacket>       ackSlot_{};

  template <typename TPacket>
  void storeRxSlot(RxSlot<TPacket> &slot, const uint8_t *mac, const uint8_t *raw, int len) {
    TPacket pkt{};
    if (!Protocol::tryDecode(raw, len, pkt)) return;
    portENTER_CRITICAL_ISR(&mux_);
    slot.data  = pkt;
    std::memcpy(slot.mac, mac, 6);
    slot.ready = true;
    portEXIT_CRITICAL_ISR(&mux_);
  }

  template <typename TPacket>
  bool popRxSlot(RxSlot<TPacket> &slot, TPacket &out, uint8_t *macOut = nullptr) {
    portENTER_CRITICAL(&mux_);
    if (!slot.ready) {
      portEXIT_CRITICAL(&mux_);
      return false;
    }
    out = slot.data;
    if (macOut != nullptr) {
      std::memcpy(macOut, slot.mac, 6);
    }
    slot.ready = false;
    portEXIT_CRITICAL(&mux_);
    return true;
  }

  template <typename TPacket>
  bool popTelemetry(RxSlot<TPacket> &slot, PeerEntry &peer, TPacket &out) {
    uint8_t srcMac[6];
    if (!popRxSlot(slot, out, srcMac)) return false;
    ensurePeerRegistered(peer, srcMac);
    return true;
  }

  const uint8_t *resolveMac(const char *nodeId) const;
  void           ensurePeerRegistered(PeerEntry &peer, const uint8_t *mac);
  SendResult     sendRaw(const char *targetNodeId, const uint8_t *data, size_t len);
  void           handleReceive(const uint8_t *mac, const uint8_t *data, int len);

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
  static void onDataRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len);
#else
  static void onDataRecv(const uint8_t *mac, const uint8_t *data, int len);
#endif

public:
  enum class SendResult { Ok, NodeOffline, SendFailed };

  bool begin();
  bool isNodeOnline(const char *nodeId) const;

  bool popGrainTelemetry(Protocol::GrainTelemetryPacket &out) {
    return popTelemetry(grainSlot_, grainPeer_, out);
  }
  bool popOutdoorTelemetry(Protocol::OutdoorTelemetryPacket &out) {
    return popTelemetry(outdoorSlot_, outdoorPeer_, out);
  }
  bool popCommandAck(Protocol::CommandAckPacket &out) {
    return popRxSlot(ackSlot_, out);
  }

  template <typename TPacket>
  SendResult sendTo(const char *targetNodeId, TPacket &pkt) {
    Protocol::seal(pkt);
    return sendRaw(targetNodeId, reinterpret_cast<const uint8_t *>(&pkt), sizeof(TPacket));
  }
};