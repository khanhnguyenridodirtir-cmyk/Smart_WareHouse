#include <Arduino.h>
#include "Board_Pins.h"
#include "FanController.h"
#include "SensorHub.h"
#include "GatewayLink.h"
#include "OtaUpdater.h"

constexpr unsigned long TELEMETRY_PERIOD_MS = 5000;

GatewayLink   gateway(Protocol::GRAIN_NODE_ID);
OtaUpdater    ota(gateway);
SensorHub     sensors;
FanController fan(PIN_FAN_RELAY);

unsigned long lastTelemetryMs = 0;
uint32_t      packetSeq       = 0;

void publishTelemetry() {
  const SensorHub::Snapshot snap = sensors.readAll();

  gateway.sendGrainTelemetry(
      ++packetSeq,
      snap.airTemp,
      snap.airHum,
      snap.grainTemp,
      snap.mqRaw,
      snap.airQualityPpm,
      fan.isOn());
}

void setup() {
  Serial.begin(115200);
  delay(500);

  fan.begin();
  sensors.begin();
  gateway.begin();
}

void loop() {
  Protocol::FanCommandPacket fanCmd{};
  if (gateway.popFanCommand(fanCmd)) {
    const bool on = (fanCmd.fanEnabled == 1);
    fan.set(on, fanCmd.duration_s);
    gateway.sendAck(fanCmd.commandId, "acknowledged",
                    on ? "Fan turned ON" : "Fan turned OFF");
  }

  ota.poll();
  fan.update();

  const unsigned long now = millis();
  if (!ota.isBusy() && (now - lastTelemetryMs >= TELEMETRY_PERIOD_MS)) {
    lastTelemetryMs = now;
    publishTelemetry();
  }
}