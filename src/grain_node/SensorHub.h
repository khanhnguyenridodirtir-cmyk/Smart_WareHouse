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

  static uint16_t readMq135Averaged(uint8_t samples = 16) {
    uint32_t sum = 0;
    uint16_t minVal = 4095;
    uint16_t maxVal = 0;

    for (uint8_t i = 0; i < samples; ++i) {
      const uint16_t v = static_cast<uint16_t>(analogRead(PIN_MQ135));
      sum += v;
      if (v < minVal) minVal = v;
      if (v > maxVal) maxVal = v;
      if (i + 1 < samples) delay(2);
    }

    if (samples > 2) {
      return static_cast<uint16_t>((sum - minVal - maxVal) / (samples - 2));
    }
    return static_cast<uint16_t>(sum / samples);
  }

  static float estimateAirQualityPpm(uint16_t adcRaw) {
    constexpr int   CLEAN_ADC = 1010;    // Mốc ADC không khí phòng hiện tại (~2256 ppm cũ => adcRaw ~ 1012)
    constexpr float BASE_PPM  = 420.0f;  // Mốc PPM chuẩn quốc tế (CO2 không khí sạch)
    constexpr float SCALE     = 2.0f;    // Độ nhạy vừa phải để ổn định ở nền và lên WARNING/DANGER khi có khí

    if (adcRaw <= CLEAN_ADC) {
      float ppm = BASE_PPM - (CLEAN_ADC - static_cast<int>(adcRaw)) * 0.1f;
      return (ppm < 380.0f) ? 380.0f : ppm;
    }

    float ppm = BASE_PPM + (static_cast<int>(adcRaw) - CLEAN_ADC) * SCALE;
    return (ppm > 5000.0f) ? 5000.0f : ppm;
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
    data.mqRaw         = readMq135Averaged(16);
    data.airQualityPpm = estimateAirQualityPpm(data.mqRaw);

    return data;
  }
};