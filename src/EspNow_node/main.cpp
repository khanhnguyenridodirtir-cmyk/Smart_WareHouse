#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <ArduinoJson.h>
#include <time.h>
#include <sys/time.h>
#include "mbedtls/base64.h"
#include "protocol.h"

uint8_t grainMac[6]   = {0};
bool hasGrainPeer     = false;

uint8_t outdoorMac[6] = {0};
bool hasOutdoorPeer   = false;

volatile bool hasGrainPkt = false;
GrainTelemetryPacket latestGrain;

volatile bool hasOutdoorPkt = false;
OutdoorTelemetryPacket latestOutdoor;

volatile bool hasAckPkt = false;
CommandAckPacket latestAck;

String getIsoTimestamp() {
  time_t now;
  time(&now);
  if (now < 1735689600) {
    now = 1796256000 + (millis() / 1000);
  }
  struct tm timeinfo;
  gmtime_r(&now, &timeinfo);
  char buf[25];
  strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &timeinfo);
  return String(buf);
}

void registerPeerIfNeeded(const uint8_t *mac, bool &flag) {
  if (!flag && !esp_now_is_peer_exist(mac)) {
    esp_now_peer_info_t peerInfo = {};
    memcpy(peerInfo.peer_addr, mac, 6);
    peerInfo.channel = 0;
    peerInfo.encrypt = false;
    if (esp_now_add_peer(&peerInfo) == ESP_OK) {
      flag = true;
    }
  }
}

const uint8_t *resolveTargetMac(const char *targetNodeId) {
  if (strcmp(targetNodeId, GRAIN_NODE_ID) == 0 && hasGrainPeer) return grainMac;
  if (strcmp(targetNodeId, OUTDOOR_NODE_ID) == 0 && hasOutdoorPeer) return outdoorMac;
  return nullptr;
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onDataRecv(const esp_now_recv_info_t *info, const uint8_t *incomingData, int len) {
  const uint8_t *mac = info->src_addr;
#else
void onDataRecv(const uint8_t *mac, const uint8_t *incomingData, int len) {
#endif
  if (len < 2 || incomingData[1] != PROTOCOL_MAGIC) return;

  uint8_t pktType = incomingData[0];
  if (pktType == PKT_GRAIN_TELEMETRY && len == sizeof(GrainTelemetryPacket)) {
    GrainTelemetryPacket temp;
    memcpy(&temp, incomingData, sizeof(GrainTelemetryPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&latestGrain, &temp, sizeof(GrainTelemetryPacket));
      memcpy(grainMac, mac, 6);
      hasGrainPkt = true;
    }
  } else if (pktType == PKT_OUTDOOR_TELEMETRY && len == sizeof(OutdoorTelemetryPacket)) {
    OutdoorTelemetryPacket temp;
    memcpy(&temp, incomingData, sizeof(OutdoorTelemetryPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&latestOutdoor, &temp, sizeof(OutdoorTelemetryPacket));
      memcpy(outdoorMac, mac, 6);
      hasOutdoorPkt = true;
    }
  } else if (pktType == PKT_COMMAND_ACK && len == sizeof(CommandAckPacket)) {
    CommandAckPacket temp;
    memcpy(&temp, incomingData, sizeof(CommandAckPacket));
    if (temp.checksum == calcChecksum((uint8_t *)&temp, sizeof(temp))) {
      memcpy((void *)&latestAck, &temp, sizeof(CommandAckPacket));
      hasAckPkt = true;
    }
  }
}

void emitAckJson(const char *cmdId, const char *nodeId, const char *status, const char *message) {
  JsonDocument doc;
  doc["type"]           = "command_ack";
  doc["version"]        = PROTOCOL_VERSION;
  doc["command_id"]     = cmdId;
  doc["target_node_id"] = nodeId;
  doc["status"]         = status;
  doc["timestamp"]      = getIsoTimestamp();
  doc["message"]        = message;
  serializeJson(doc, Serial);
  Serial.println();
}

void handlePcJsonLine(const String &line) {
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, line);
  if (err) {
    emitAckJson("unknown", "gateway", "failed", "invalid_json");
    return;
  }

  const char *type   = doc["type"] | "";
  const char *cmdId  = doc["command_id"] | "";
  const char *target = doc["target_node_id"] | GRAIN_NODE_ID;

  if (strcmp(type, "command") == 0 && strcmp(doc["action"] | "", "time.sync") == 0) {
    time_t epoch = doc["parameters"]["epoch"] | 0;
    if (epoch > 0) {
      struct timeval tv = {.tv_sec = epoch, .tv_usec = 0};
      settimeofday(&tv, nullptr);
      emitAckJson(cmdId, "gateway", "acknowledged", "time_synced");
    }
    return;
  }

  const uint8_t *destMac = resolveTargetMac(target);
  if (destMac == nullptr) {
    emitAckJson(cmdId, target, "failed", "target_node_offline");
    return;
  }

  if (strcmp(type, "command") == 0) {
    const char *action = doc["action"] | "";

    if (strcmp(action, "fan.set") == 0) {
      FanCommandPacket pkt = {};
      pkt.type       = PKT_FAN_COMMAND;
      pkt.magic      = PROTOCOL_MAGIC;
      strncpy(pkt.commandId, cmdId, sizeof(pkt.commandId) - 1);
      pkt.fanEnabled = (doc["parameters"]["enabled"] | false) ? 1 : 0;
      pkt.duration_s = doc["parameters"]["duration_s"] | 0;
      pkt.checksum   = calcChecksum((uint8_t *)&pkt, sizeof(pkt));

      if (esp_now_send(destMac, (uint8_t *)&pkt, sizeof(pkt)) != ESP_OK) {
        emitAckJson(cmdId, target, "failed", "esp_now_send_failed");
      }

    } else if (strcmp(action, "ota.begin") == 0) {
      OtaBeginPacket pkt = {};
      pkt.type        = PKT_OTA_BEGIN;
      pkt.magic       = PROTOCOL_MAGIC;
      strncpy(pkt.commandId, cmdId, sizeof(pkt.commandId) - 1);
      strncpy(pkt.firmwareVer, doc["parameters"]["firmware_version"] | "1.0.0", sizeof(pkt.firmwareVer) - 1);

      // Sửa Lỗi 2: Đọc đúng key "size" và "chunks" từ PC Gateway (có fallback key cũ)
      pkt.totalSize   = doc["parameters"]["size"] | (doc["parameters"]["total_size"] | 0);
      pkt.chunkSize   = doc["parameters"]["chunk_size"] | OTA_MAX_CHUNK;
      pkt.totalChunks = doc["parameters"]["chunks"] | (doc["parameters"]["total_chunks"] | 0);

      strncpy(pkt.md5, doc["parameters"]["md5"] | "", sizeof(pkt.md5) - 1);
      pkt.checksum    = calcChecksum((uint8_t *)&pkt, sizeof(pkt));

      if (esp_now_send(destMac, (uint8_t *)&pkt, sizeof(pkt)) != ESP_OK) {
        emitAckJson(cmdId, target, "failed", "esp_now_send_failed");
      }

    } else if (strcmp(action, "ota.chunk") == 0) {
      // Sửa Lỗi 1: PC gửi type="command", action="ota.chunk", parameters={"i":..., "d":...}
      JsonObject params = doc["parameters"];
      const char *b64Data = params["d"] | (doc["data"] | "");
      uint16_t chunkIdx   = params["i"] | (doc["index"] | 0);

      OtaChunkPacket pkt = {};
      pkt.type  = PKT_OTA_CHUNK;
      pkt.magic = PROTOCOL_MAGIC;
      strncpy(pkt.commandId, cmdId, sizeof(pkt.commandId) - 1);
      pkt.index = chunkIdx;

      size_t outLen = 0;
      int rc = mbedtls_base64_decode(pkt.data, OTA_MAX_CHUNK, &outLen,
                                     (const unsigned char *)b64Data, strlen(b64Data));
      if (rc != 0 || outLen == 0) {
        emitAckJson(cmdId, target, "failed", "base64_decode_failed");
        return;
      }

      pkt.dataLen  = (uint8_t)outLen;
      pkt.checksum = calcChecksum((uint8_t *)&pkt, sizeof(pkt));

      if (esp_now_send(destMac, (uint8_t *)&pkt, sizeof(pkt)) != ESP_OK) {
        emitAckJson(cmdId, target, "failed", "esp_now_send_failed");
      }

    } else if (strcmp(action, "ota.end") == 0) {
      // Sửa Lỗi 3: Chuyển tiếp lệnh kết thúc OTA xuống Node
      OtaEndPacket pkt = {};
      pkt.type  = PKT_OTA_END;
      pkt.magic = PROTOCOL_MAGIC;
      strncpy(pkt.commandId, cmdId, sizeof(pkt.commandId) - 1);
      pkt.checksum = calcChecksum((uint8_t *)&pkt, sizeof(pkt));

      if (esp_now_send(destMac, (uint8_t *)&pkt, sizeof(pkt)) != ESP_OK) {
        emitAckJson(cmdId, target, "failed", "esp_now_send_failed");
      }
    }
  }
}

void setup() {
  Serial.setRxBufferSize(1024);
  Serial.begin(115200);
  Serial.setTimeout(50);
  delay(500);

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();

  if (esp_now_init() != ESP_OK) return;
  esp_now_register_recv_cb(onDataRecv);
}

void loop() {
  if (hasGrainPkt) {
    hasGrainPkt = false;
    registerPeerIfNeeded(grainMac, hasGrainPeer);

    JsonDocument doc;
    doc["type"]       = "telemetry";
    doc["version"]    = PROTOCOL_VERSION;
    doc["gateway_id"] = GATEWAY_ID;
    doc["node_id"]    = GRAIN_NODE_ID;
    doc["sequence"]   = latestGrain.seq;
    doc["timestamp"]  = getIsoTimestamp();

    JsonObject data = doc["data"].to<JsonObject>();
    if (isnan(latestGrain.airTemp)) data["temperature"] = nullptr;
    else data["temperature"] = roundf(latestGrain.airTemp * 100) / 100.0;

    if (isnan(latestGrain.airHum)) data["humidity"] = nullptr;
    else data["humidity"] = roundf(latestGrain.airHum * 100) / 100.0;

    if (isnan(latestGrain.grainTemp)) data["temperature_object"] = nullptr;
    else data["temperature_object"] = roundf(latestGrain.grainTemp * 100) / 100.0;

    data["air_quality"] = roundf(latestGrain.airQualityPpm * 100) / 100.0;
    data["fan_status"]  = (latestGrain.fanState == 1) ? "ON" : "OFF";

    serializeJson(doc, Serial);
    Serial.println();
  }

  if (hasOutdoorPkt) {
    hasOutdoorPkt = false;
    registerPeerIfNeeded(outdoorMac, hasOutdoorPeer);

    JsonDocument doc;
    doc["type"]       = "telemetry";
    doc["version"]    = PROTOCOL_VERSION;
    doc["gateway_id"] = GATEWAY_ID;
    doc["node_id"]    = OUTDOOR_NODE_ID;
    doc["sequence"]   = latestOutdoor.seq;
    doc["timestamp"]  = getIsoTimestamp();

    JsonObject data = doc["data"].to<JsonObject>();
    data["temperature_out"] = roundf(latestOutdoor.tempOut * 100) / 100.0;
    data["humidity_out"]    = roundf(latestOutdoor.humOut * 100) / 100.0;

    serializeJson(doc, Serial);
    Serial.println();
  }

  if (hasAckPkt) {
    hasAckPkt = false;
    emitAckJson(latestAck.commandId, latestAck.nodeId, latestAck.status, latestAck.message);
  }

  if (Serial.available() > 0) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) return;

    if (line.startsWith("{")) {
      handlePcJsonLine(line);
    } else if (line == "1") {
      handlePcJsonLine("{\"type\":\"command\",\"version\":1,\"command_id\":\"manual-on\",\"target_node_id\":\"grain-01\",\"action\":\"fan.set\",\"parameters\":{\"enabled\":true,\"duration_s\":10}}");
    } else if (line == "0") {
      handlePcJsonLine("{\"type\":\"command\",\"version\":1,\"command_id\":\"manual-off\",\"target_node_id\":\"grain-01\",\"action\":\"fan.set\",\"parameters\":{\"enabled\":false,\"duration_s\":0}}");
    }
  }
}