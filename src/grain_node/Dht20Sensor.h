#pragma once

#include <Arduino.h>
#include <Wire.h>
#include <cmath>

class Dht20Sensor {
private:
  TwoWire &wire_;
  uint8_t  addr_;

  static uint8_t crc8(const uint8_t *data, uint8_t len) {
    uint8_t crc = 0xFF;
    while (len--) {
      crc ^= *data++;
      for (uint8_t i = 0; i < 8; ++i) {
        crc = (crc & 0x80) ? ((crc << 1) ^ 0x31) : (crc << 1);
      }
    }
    return crc;
  }

public:
  struct Reading {
    bool  valid       = false;
    float temperature = NAN;
    float humidity    = NAN;
  };

  explicit Dht20Sensor(TwoWire &wire = Wire, uint8_t addr = 0x38)
      : wire_(wire), addr_(addr) {}

  bool begin(int sda = -1, int scl = -1) {
    if (sda >= 0 && scl >= 0) {
      wire_.begin(sda, scl);
    } else {
      wire_.begin();
    }
    return isConnected();
  }

  bool isConnected() {
    wire_.beginTransmission(addr_);
    return wire_.endTransmission() == 0;
  }

  Reading read() {
    Reading out{};
    if (!isConnected()) return out;

    wire_.beginTransmission(addr_);
    wire_.write(0xAC);
    wire_.write(0x33);
    wire_.write(0x00);
    if (wire_.endTransmission() != 0) return out;

    const unsigned long startMs = millis();
    bool ready = false;
    while (millis() - startMs < 120) {
      delay(10);
      if (wire_.requestFrom(addr_, static_cast<uint8_t>(1)) == 1) {
        if ((wire_.read() & 0x80) == 0) {
          ready = true;
          break;
        }
      }
    }
    if (!ready) return out;

    uint8_t buf[7] = {0};
    if (wire_.requestFrom(addr_, static_cast<uint8_t>(7)) != 7) return out;
    for (uint8_t i = 0; i < 7; ++i) {
      buf[i] = wire_.read();
    }

    if (crc8(buf, 6) != buf[6]) return out;

    const uint32_t rawHum  = (static_cast<uint32_t>(buf[1]) << 12) |
                             (static_cast<uint32_t>(buf[2]) << 4)  |
                             (buf[3] >> 4);

    const uint32_t rawTemp = (static_cast<uint32_t>(buf[3] & 0x0F) << 16) |
                             (static_cast<uint32_t>(buf[4]) << 8)         |
                             buf[5];

    out.humidity    = rawHum * 100.0f / 1048576.0f;
    out.temperature = rawTemp * 200.0f / 1048576.0f - 50.0f;
    out.valid       = true;
    return out;
  }
};