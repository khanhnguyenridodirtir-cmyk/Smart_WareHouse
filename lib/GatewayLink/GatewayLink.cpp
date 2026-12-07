#include "GatewayLink.h"
#include <WiFi.h>
#include <cstring>

GatewayLink *GatewayLink::instance_ = nullptr;

GatewayLink::GatewayLink(const char *nodeId) {
  Protocol::copyStr(nodeId_, nodeId ? nodeId : "unknown");
}

bool GatewayLink::begin() {
  instance_ = this;

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  if (esp_now_init() != ESP_OK) {
    Serial.printf("[%s] Loi khoi tao ESP-NOW!\n", nodeId_);
    return false;
  }

  esp_now_register_send_cb(onDataSent);
  esp_now_register_recv_cb(onDataRecv);

  esp_now_peer_info_t peerInfo{};
  std::memcpy(peerInfo.peer_addr, Protocol::GATEWAY_MAC, 6);
  peerInfo.channel = 0;
  peerInfo.encrypt = false;

  if (!esp_now_is_peer_exist(Protocol::GATEWAY_MAC)) {
    if (esp_now_add_peer(&peerInfo) != ESP_OK) {
      Serial.printf("[%s] Loi dang ky Gateway peer!\n", nodeId_);
      return false;
    }
  }

  Serial.printf("[%s] MAC: %s -> Ket noi Gateway san sang\n",
                nodeId_, WiFi.macAddress().c_str());
  return true;
}

bool GatewayLink::sendRaw(const uint8_t *data, size_t len) {
  return esp_now_send(Protocol::GATEWAY_MAC, data, len) == ESP_OK;
}

bool GatewayLink::sendOutdoorTelemetry(uint32_t seq, float tempOut, float humOut) {
  Protocol::OutdoorTelemetryPacket pkt{};
  pkt.seq     = seq;
  pkt.tempOut = tempOut;
  pkt.humOut  = humOut;
  return sendPacket(pkt);
}

bool GatewayLink::sendGrainTelemetry(uint32_t seq, float airTemp, float airHum, float grainTemp,
                                       uint16_t mqRaw, float airQualityPpm, bool fanOn) {
  Protocol::GrainTelemetryPacket pkt{};
  pkt.seq           = seq;
  pkt.airTemp       = airTemp;
  pkt.airHum        = airHum;
  pkt.grainTemp     = grainTemp;
  pkt.mqRaw         = mqRaw;
  pkt.airQualityPpm = airQualityPpm;
  pkt.fanState      = fanOn ? 1 : 0;
  return sendPacket(pkt);
}

bool GatewayLink::sendAck(const char *cmdId, const char *status, const char *message) {
  Protocol::CommandAckPacket ack{};
  Protocol::copyStr(ack.commandId, cmdId);
  Protocol::copyStr(ack.nodeId, nodeId_);
  Protocol::copyStr(ack.status, status);
  Protocol::copyStr(ack.message, message);
  return sendPacket(ack);
}

void GatewayLink::onDataSent(const uint8_t * /*macAddr*/, esp_now_send_status_t status) {
  if (status != ESP_NOW_SEND_SUCCESS && instance_ != nullptr) {
    Serial.printf("[%s][ESP-NOW] Canh bao: Gui goi tin sang Gateway that bai!\n",
                  instance_->nodeId_);
  }
}

#if ESP_IDF_VERSION_MAJOR >= 5
void GatewayLink::onDataRecv(const esp_now_recv_info_t * /*info*/, const uint8_t *data, int len) {
  if (instance_ != nullptr && data != nullptr && len >= 2) {
    instance_->handleReceive(data, len);
  }
}
#else
void GatewayLink::onDataRecv(const uint8_t * /*macAddr*/, const uint8_t *data, int len) {
  if (instance_ != nullptr && data != nullptr && len >= 2) {
    instance_->handleReceive(data, len);
  }
}
#endif

void GatewayLink::handleReceive(const uint8_t *data, int len) {
  switch (static_cast<Protocol::PacketType>(data[0])) {
    case Protocol::PacketType::FanCommand: storeSlot(fanCmdSlot_, data, len);   break;
    case Protocol::PacketType::OtaBegin:   storeSlot(otaBeginSlot_, data, len); break;
    case Protocol::PacketType::OtaChunk:   storeSlot(otaChunkSlot_, data, len); break;
    case Protocol::PacketType::OtaEnd:     storeSlot(otaEndSlot_, data, len);   break;
    default: break;
  }
}