#pragma once

#include <Arduino.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <cmath>
#include "Dht20Sensor.h"
#include "Board_Pins.h"

class SensorHub {
private:
  Dht20Sensor       dht_;
  OneWire           oneWire_;
  DallasTemperature grainSensor_;

  static float estimateAirQualityPpm(uint16_t adcRaw) {
    if (adcRaw < 200) adcRaw = 200;
    return 400.0f + (static_cast<int>(adcRaw) - 500) * 1.0f;
  }

public:
  struct Snapshot {
    float    airTemp       = NAN;
    float    airHum        = NAN;
    float    grainTemp     = NAN;
    uint16_t mqRaw         = 0;
    float    airQualityPpm = 0.0f;
  };

  SensorHub() : oneWire_(PIN_DS18B20), grainSensor_(&oneWire_) {}

  void begin() {
    dht_.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    grainSensor_.begin();
  }

  Snapshot readAll() {
    Snapshot data{};

    const Dht20Sensor::Reading air = dht_.read();
    data.airTemp = air.temperature;
    data.airHum  = air.humidity;

    grainSensor_.requestTemperatures();
    data.grainTemp     = grainSensor_.getTempCByIndex(0);
    data.mqRaw         = static_cast<uint16_t>(analogRead(PIN_MQ135));
    data.airQualityPpm = estimateAirQualityPpm(data.mqRaw);

    return data;
  }
};