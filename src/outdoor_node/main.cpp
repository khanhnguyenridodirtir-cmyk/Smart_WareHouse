#include <Arduino.h>
#include "Board_Pins.h"
#include "ModbusSensor.h"
#include "GatewayLink.h"
#include "OtaUpdater.h"

namespace Config {
constexpr uint8_t  MODBUS_SLAVE_ID    = 4;
constexpr uint32_t MODBUS_BAUD        = 9600;
constexpr uint32_t SENSOR_INTERVAL_MS = 6000;
}  // namespace Config

GatewayLink  gateway(Protocol::OUTDOOR_NODE_ID);
OtaUpdater   ota(gateway);
ModbusSensor sensor(Serial1, Config::MODBUS_SLAVE_ID, Config::MODBUS_BAUD,
                    PIN_RS485_RX, PIN_RS485_TX);

uint32_t lastSensorMs = 0;
uint32_t packetSeq    = 0;

void setup() {
  Serial.begin(115200);
  delay(800);

  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);

  gateway.begin();
  sensor.begin();
  Serial.println("[OUTDOOR] Khoi dong hoan tat, bat dau doc cam bien...");
}

void loop() {
  ota.poll();

  const uint32_t now = millis();
  if (!ota.isBusy() && (now - lastSensorMs >= Config::SENSOR_INTERVAL_MS)) {
    lastSensorMs = now;

    const ModbusSensor::Reading reading = sensor.read();
    ++packetSeq;

    if (reading.tempValid && reading.humValid) {
      Serial.printf("[OUTDOOR] Seq=%lu | Temp=%.1f C | Hum=%.1f %%\n",
                    static_cast<unsigned long>(packetSeq),
                    reading.temperature, reading.humidity);
    } else {
      Serial.printf("[OUTDOOR] Seq=%lu | Loi doc thanh ghi (TempOk=%u, HumOk=%u)\n",
                    static_cast<unsigned long>(packetSeq),
                    reading.tempValid, reading.humValid);
    }

    gateway.sendOutdoorTelemetry(packetSeq, reading.temperature, reading.humidity);
  }
}