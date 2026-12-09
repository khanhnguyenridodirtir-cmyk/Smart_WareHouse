#include <Arduino.h>
#include "AlertIndicator.h"
#include "EspNowHub.h"
#include "PcBridge.h"
#include "SystemClock.h"

namespace {
template <size_t N>
inline void terminateStr(char (&buf)[N]) {
  buf[N - 1] = '\0';
}
}  // namespace

SystemClock    sysClock;
EspNowHub      espNow;
AlertIndicator alert;
PcBridge       pcBridge(espNow, sysClock, alert);

void setup() {
  alert.begin();
  pcBridge.begin();
  pinMode(PIN_TLED1,OUTPUT);
  pinMode(PIN_TLED2,OUTPUT);

  digitalWrite(PIN_TLED1,LOW);
  digitalWrite(PIN_TLED2,HIGH);
  delay(500);
  if (!espNow.begin()) {
    pcBridge.emitAck("init", Protocol::GATEWAY_ID, "failed", "esp_now_init_failed");
  }
}

void loop() {
  
  Protocol::GrainTelemetryPacket grainPkt{};
  if (espNow.popGrainTelemetry(grainPkt)) {
    pcBridge.emitGrainTelemetry(grainPkt);
  }

  Protocol::OutdoorTelemetryPacket outdoorPkt{};
  if (espNow.popOutdoorTelemetry(outdoorPkt)) {
    pcBridge.emitOutdoorTelemetry(outdoorPkt);
  }

  Protocol::CommandAckPacket ackPkt{};
  if (espNow.popCommandAck(ackPkt)) {
    terminateStr(ackPkt.commandId);
    terminateStr(ackPkt.nodeId);
    terminateStr(ackPkt.status);
    terminateStr(ackPkt.message);
    pcBridge.emitAck(ackPkt.commandId, ackPkt.nodeId, ackPkt.status, ackPkt.message);
  }

  pcBridge.poll();
  alert.update();
}