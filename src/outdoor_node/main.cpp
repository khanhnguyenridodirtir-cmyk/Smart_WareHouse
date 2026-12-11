#include <Arduino.h>
#include "Board_Pins.h"
#include "ModbusSensor.h"
#include "GatewayLink.h"
#include "OtaUpdater.h"
#include "system.h"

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
  delay(600);
  pinMode(PIN_TLED1,OUTPUT);
  pinMode(PIN_TLED2 ,OUTPUT);
  digitalWrite(PIN_TLED1,LOW);
  digitalWrite(PIN_TLED2,LOW);    
  Serial.printf("Version-2");
  gateway.begin();
  sensor.begin();
}

void loop() {
  ota.poll();

  const uint32_t now = millis();
  if (!ota.isBusy() && (now - lastSensorMs >= Config::SENSOR_INTERVAL_MS)) {
    lastSensorMs = now;

    const ModbusSensor::Reading reading = sensor.read();
    ++packetSeq;
#ifdef DEBUG_MODE
    if (reading.tempValid && reading.humValid) {
      Serial.printf("[OUTDOOR] Seq=%lu | Temp=%.1f C | Hum=%.1f %%\n",
                    static_cast<unsigned long>(packetSeq),
                    reading.temperature, reading.humidity);
      digitalWrite(PIN_TLED1,HIGH);
      digitalWrite(PIN_TLED2,LOW);  
      
    } else {
      digitalWrite(PIN_TLED1,LOW);
      digitalWrite(PIN_TLED2,HIGH); 
           
      Serial.printf("[OUTDOOR] Seq=%lu | Loi doc thanh ghi (TempOk=%u, HumOk=%u)\n",
                    static_cast<unsigned long>(packetSeq),
                    reading.tempValid, reading.humValid);
    }
#endif    
    gateway.sendOutdoorTelemetry(packetSeq, reading.temperature, reading.humidity);
  }
}