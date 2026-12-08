#include "PcBridge.h"
#include <cmath>
#include <cstring>
#include "mbedtls/base64.h"

void PcBridge::begin() {
  Serial.setRxBufferSize(1024);
  Serial.begin(115200);
  Serial.setTimeout(50);
}

void PcBridge::sendJsonLine(const JsonDocument &doc) {
  serializeJson(doc, Serial);
  Serial.println();
}

void PcBridge::setRoundedOrNull(JsonObject obj, const char *key, float value) {
  if (std::isnan(value)) {
    obj[key] = nullptr;
  } else {
    obj[key] = std::roundf(value * 100.0f) / 100.0;
  }
}

JsonObject PcBridge::beginTelemetryDoc(JsonDocument &doc, const char *nodeId, uint32_t seq) {
  doc["type"]       = "telemetry";
  doc["version"]    = Protocol::VERSION;
  doc["gateway_id"] = Protocol::GATEWAY_ID;
  doc["node_id"]    = nodeId;
  doc["sequence"]   = seq;
  doc["timestamp"]  = clock_.isoTimestamp();
  return doc["data"].to<JsonObject>();
}

void PcBridge::emitAck(const char *cmdId, const char *nodeId, const char *status,
                       const char *message) {
  JsonDocument doc;
  doc["type"]           = "command_ack";
  doc["version"]        = Protocol::VERSION;
  doc["command_id"]     = cmdId;
  doc["target_node_id"] = nodeId;
  doc["status"]         = status;
  doc["timestamp"]      = clock_.isoTimestamp();
  doc["message"]        = message;
  sendJsonLine(doc);
}

void PcBridge::emitGrainTelemetry(const Protocol::GrainTelemetryPacket &pkt) {
  JsonDocument doc;
  JsonObject   data = beginTelemetryDoc(doc, Protocol::GRAIN_NODE_ID, pkt.seq);
  setRoundedOrNull(data, "temperature", pkt.airTemp);
  setRoundedOrNull(data, "humidity", pkt.airHum);
  setRoundedOrNull(data, "temperature_object", pkt.grainTemp);
  setRoundedOrNull(data, "air_quality", pkt.airQualityPpm);
  data["fan_status"] = (pkt.fanState == 1) ? "ON" : "OFF";
  sendJsonLine(doc);
}

void PcBridge::emitOutdoorTelemetry(const Protocol::OutdoorTelemetryPacket &pkt) {
  JsonDocument doc;
  JsonObject   data = beginTelemetryDoc(doc, Protocol::OUTDOOR_NODE_ID, pkt.seq);
  setRoundedOrNull(data, "temperature_out", pkt.tempOut);
  setRoundedOrNull(data, "humidity_out", pkt.humOut);
  sendJsonLine(doc);
}

void PcBridge::poll() {
  if (Serial.available() <= 0) return;

  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.isEmpty()) return;

  if (line.startsWith("{")) {
    handleJsonLine(line);
  } else if (line == "1" || line == "0") {
    sendManualFanTest(line == "1");
  }
}

void PcBridge::sendManualFanTest(bool enabled) {
  const char *cmdId  = enabled ? "manual-on" : "manual-off";
  const char *target = Protocol::GRAIN_NODE_ID;

  if (!hub_.isNodeOnline(target)) {
    emitAck(cmdId, target, "failed", "target_node_offline");
    return;
  }

  Protocol::FanCommandPacket pkt{};
  pkt.fanEnabled = enabled ? 1 : 0;
  pkt.duration_s = enabled ? 10 : 0;
  sendCommandPacket(cmdId, target, pkt);
}

void PcBridge::handleJsonLine(const String &line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) {
    emitAck("unknown", "gateway", "failed", "invalid_json");
    return;
  }

  const char *type   = doc["type"] | "";
  const char *cmdId  = doc["command_id"] | "";
  const char *target = doc["target_node_id"] | Protocol::GRAIN_NODE_ID;
  const char *action = doc["action"] | "";

  if (std::strcmp(type, "command") != 0) return;

  JsonVariantConst params = doc["parameters"];

  if (std::strcmp(action, "time.sync") == 0) {
    time_t epoch = params["epoch"] | 0;
    if (clock_.syncEpoch(epoch)) {
      emitAck(cmdId, target, "acknowledged", "time_synced");
    }
    return;
  }

  if (std::strcmp(action, "alert.set") == 0) {
    handleAlertSet(cmdId, target, params);
    return;
  }

  if (!hub_.isNodeOnline(target)) {
    emitAck(cmdId, target, "failed", "target_node_offline");
    return;
  }

  if (std::strcmp(action, "fan.set") == 0) {
    handleFanSet(cmdId, target, params);
  } else if (std::strcmp(action, "ota.begin") == 0) {
    handleOtaBegin(cmdId, target, params);
  } else if (std::strcmp(action, "ota.chunk") == 0) {
    handleOtaChunk(cmdId, target, doc);
  } else if (std::strcmp(action, "ota.end") == 0) {
    handleOtaEnd(cmdId, target);
  }
}

void PcBridge::handleFanSet(const char *cmdId, const char *target, JsonVariantConst params) {
  Protocol::FanCommandPacket pkt{};
  pkt.fanEnabled = (params["enabled"] | false) ? 1 : 0;
  pkt.duration_s = params["duration_s"] | 0u;
  sendCommandPacket(cmdId, target, pkt);
}

void PcBridge::handleOtaBegin(const char *cmdId, const char *target, JsonVariantConst params) {
  Protocol::OtaBeginPacket pkt{};
  Protocol::copyStr(pkt.firmwareVer, params["firmware_version"] | "1.0.0");
  Protocol::copyStr(pkt.md5, params["md5"] | "");

  pkt.totalSize   = params["size"] | (params["total_size"] | 0u);
  pkt.chunkSize   = params["chunk_size"] | static_cast<uint16_t>(Protocol::OTA_MAX_CHUNK);
  pkt.totalChunks = params["chunks"] | (params["total_chunks"] | 0u);

  sendCommandPacket(cmdId, target, pkt);
}

void PcBridge::handleOtaChunk(const char *cmdId, const char *target, JsonVariantConst doc) {
  JsonVariantConst params  = doc["parameters"];
  const char      *b64Data = params["d"] | (doc["data"] | "");

  Protocol::OtaChunkPacket pkt{};
  pkt.index = params["i"] | (doc["index"] | 0u);

  size_t outLen = 0;
  int    rc     = mbedtls_base64_decode(
      pkt.data, Protocol::OTA_MAX_CHUNK, &outLen,
      reinterpret_cast<const unsigned char *>(b64Data), std::strlen(b64Data));

  if (rc != 0 || outLen == 0) {
    emitAck(cmdId, target, "failed", "base64_decode_failed");
    return;
  }

  pkt.dataLen = static_cast<uint8_t>(outLen);
  sendCommandPacket(cmdId, target, pkt);
}

void PcBridge::handleOtaEnd(const char *cmdId, const char *target) {
  Protocol::OtaEndPacket pkt{};
  sendCommandPacket(cmdId, target, pkt);
}

void PcBridge::reportSendError(const char *cmdId, const char *target, EspNowHub::SendResult result) {
  if (result == EspNowHub::SendResult::NodeOffline) {
    emitAck(cmdId, target, "failed", "target_node_offline");
  } else if (result == EspNowHub::SendResult::SendFailed) {
    emitAck(cmdId, target, "failed", "esp_now_send_failed");
  }
}

void PcBridge::handleAlertSet(const char *cmdId, const char *target, JsonVariantConst params) {
  const char *levelStr = params["level"] | "";

  if (strcasecmp(levelStr, "off") == 0) {
    alert_.setLevel(AlertIndicator::Level::Off);
  } else if (strcasecmp(levelStr, "safe") == 0) {
    alert_.setLevel(AlertIndicator::Level::Safe);
  } else if (strcasecmp(levelStr, "warning") == 0) {
    alert_.setLevel(AlertIndicator::Level::Warning);
  } else if (strcasecmp(levelStr, "danger") == 0) {
    alert_.setLevel(AlertIndicator::Level::Danger);
  } else {
    emitAck(cmdId, target, "failed", "invalid_alert_level");
    return;
  }

  char msg[24];
  std::snprintf(msg, sizeof(msg), "alert_%s", levelStr);
  emitAck(cmdId, target, "acknowledged", msg);
}