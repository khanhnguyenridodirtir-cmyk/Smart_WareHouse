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
    // 400-600 ppm: khong khi sach | 600-1000 ppm: hoi nhieu nguoi/bi | >1000 ppm: o nhiem/khi manh
    constexpr int   CLEAN_ADC     = 1550;    // Moc ADC nen phong hien tai (~1450-1700)
    constexpr int   CROWDED_ADC   = 2400;    // Moc bat dau vuot 1000 ppm
    constexpr float BASE_PPM      = 480.0f;  // Gia tri giua dai sach 400-600 ppm
    constexpr float CROWDED_PPM   = 990.0f;  // 480 + (2400 - 1550) * 0.6

    if (adcRaw <= CLEAN_ADC) {
      float ppm = BASE_PPM - (CLEAN_ADC - static_cast<int>(adcRaw)) * 0.15f;
      return (ppm < 300.0f) ? 300.0f : ppm;
    }

    if (adcRaw <= CROWDED_ADC) {
      return BASE_PPM + (static_cast<int>(adcRaw) - CLEAN_ADC) * 0.6f;
    }

    float ppm = CROWDED_PPM + (static_cast<int>(adcRaw) - CROWDED_ADC) * 1.8f;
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