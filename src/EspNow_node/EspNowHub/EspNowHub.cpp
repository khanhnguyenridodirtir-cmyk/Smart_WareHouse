#include "EspNowHub.h"
#include <WiFi.h>

EspNowHub *EspNowHub::instance_ = nullptr;

bool EspNowHub::begin() {
  instance_ = this;

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  if (esp_now_init() != ESP_OK) return false;
  esp_now_register_recv_cb(onDataRecv);
  return true;
}

bool EspNowHub::isNodeOnline(const char *nodeId) const {
  return resolveMac(nodeId) != nullptr;
}

const uint8_t *EspNowHub::resolveMac(const char *nodeId) const {
  if (!nodeId) return nullptr;
  if (std::strcmp(nodeId, Protocol::GRAIN_NODE_ID) == 0 && grainPeer_.registered) {
    return grainPeer_.mac;
  }
  if (std::strcmp(nodeId, Protocol::OUTDOOR_NODE_ID) == 0 && outdoorPeer_.registered) {
    return outdoorPeer_.mac;
  }
  return nullptr;
}

void EspNowHub::ensurePeerRegistered(PeerEntry &peer, const uint8_t *mac) {
  if (peer.registered && std::memcmp(peer.mac, mac, 6) == 0) return;

  std::memcpy(peer.mac, mac, 6);
  if (esp_now_is_peer_exist(mac)) {
    peer.registered = true;
    return;
  }

  esp_now_peer_info_t peerInfo{};
  std::memcpy(peerInfo.peer_addr, mac, 6);
  peerInfo.channel = 0;
  peerInfo.encrypt = false;
  if (esp_now_add_peer(&peerInfo) == ESP_OK) {
    peer.registered = true;
  }
}

EspNowHub::SendResult EspNowHub::sendRaw(const char *targetNodeId, const uint8_t *data, size_t len) {
  const uint8_t *destMac = resolveMac(targetNodeId);
  if (destMac == nullptr) return SendResult::NodeOffline;
  return (esp_now_send(destMac, data, len) == ESP_OK) ? SendResult::Ok : SendResult::SendFailed;
}

void EspNowHub::handleReceive(const uint8_t *mac, const uint8_t *data, int len) {
  if (len < 2 || data[1] != Protocol::MAGIC) return;

  switch (static_cast<Protocol::PacketType>(data[0])) {
    case Protocol::PacketType::GrainTelemetry:   storeRxSlot(grainSlot_, mac, data, len);   break;
    case Protocol::PacketType::OutdoorTelemetry: storeRxSlot(outdoorSlot_, mac, data, len); break;
    case Protocol::PacketType::CommandAck:       storeRxSlot(ackSlot_, mac, data, len);     break;
    default: break;
  }
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void EspNowHub::onDataRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (instance_ && info) instance_->handleReceive(info->src_addr, data, len);
}
#else
void EspNowHub::onDataRecv(const uint8_t *mac, const uint8_t *data, int len) {
  if (instance_ && mac) instance_->handleReceive(mac, data, len);
}
#endif