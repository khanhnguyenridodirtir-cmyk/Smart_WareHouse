#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include "../AlertIndicator/AlertIndicator.h"
#include "../EspNowHub/EspNowHub.h"
#include "../SystemClock.h"
#include "protocol.h"

class PcBridge {
private:
  EspNowHub      &hub_;
  SystemClock    &clock_;
  AlertIndicator &alert_;

  static void sendJsonLine(const JsonDocument &doc);
  static void setRoundedOrNull(JsonObject obj, const char *key, float value);

  JsonObject beginTelemetryDoc(JsonDocument &doc, const char *nodeId, uint32_t seq);
  void reportSendError(const char *cmdId, const char *target, EspNowHub::SendResult result);

  template <typename TPacket>
  void sendCommandPacket(const char *cmdId, const char *target, TPacket &pkt) {
    Protocol::copyStr(pkt.commandId, cmdId);
    reportSendError(cmdId, target, hub_.sendTo(target, pkt));
  }

  void sendManualFanTest(bool enabled);
  void handleJsonLine(const String &line);
  void handleAlertSet(const char *cmdId, const char *target, JsonVariantConst params);
  void handleFanSet(const char *cmdId, const char *target, JsonVariantConst params);
  void handleOtaBegin(const char *cmdId, const char *target, JsonVariantConst params);
  void handleOtaChunk(const char *cmdId, const char *target, JsonVariantConst doc);
  void handleOtaEnd(const char *cmdId, const char *target);

public:
  PcBridge(EspNowHub &hub, SystemClock &clock, AlertIndicator &alert)
      : hub_(hub), clock_(clock), alert_(alert) {}

  void begin();
  void poll();

  void emitGrainTelemetry(const Protocol::GrainTelemetryPacket &pkt);
  void emitOutdoorTelemetry(const Protocol::OutdoorTelemetryPacket &pkt);
  void emitAck(const char *cmdId, const char *nodeId, const char *status, const char *message);
};