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

  static float estimateAirQualityPpmFromMv(uint32_t adcMilliVolts, uint32_t cleanMilliVolts = 156) {
    constexpr float VCC           = 5.0f;
    constexpr float DIVIDER_RATIO = (470.0f + 1000.0f) / 1000.0f;  // 1.47f
    constexpr float MQ135_PARA    = 116.6020682f;
    constexpr float MQ135_PARB    = 2.769034857f;
    constexpr float CLEAN_AIR_PPM = 400.0f;

    static const float V_RL_CLEAN = (static_cast<float>(cleanMilliVolts) / 1000.0f) * DIVIDER_RATIO;
    static const float R0_NORM    = ((VCC / V_RL_CLEAN) - 1.0f) * std::pow(CLEAN_AIR_PPM / MQ135_PARA, 1.0f / MQ135_PARB);

    float vRl = (static_cast<float>(adcMilliVolts) / 1000.0f) * DIVIDER_RATIO;
    if (vRl >= VCC - 0.05f) vRl = VCC - 0.05f;
    if (vRl < 0.05f) vRl = 0.05f;

    const float rsNorm = (VCC / vRl) - 1.0f;
    const float ppm    = MQ135_PARA * std::pow(rsNorm / R0_NORM, -MQ135_PARB);

    if (ppm < 350.0f) return 350.0f;
    if (ppm > 5000.0f) return 5000.0f;
    return ppm;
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
    data.airQualityPpm = estimateAirQualityPpmFromMv(data.mqRaw);

    return data;
  }
};