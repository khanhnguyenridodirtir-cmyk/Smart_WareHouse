#pragma once

#include <Arduino.h>
#include <ModbusMaster.h>
#include <cmath>

class ModbusSensor {
private:
  static constexpr uint16_t REG_HUMIDITY         = 0;
  static constexpr uint16_t REG_TEMPERATURE      = 1;
  static constexpr uint32_t INTER_FRAME_DELAY_MS = 100;

  HardwareSerial &serial_;
  ModbusMaster    node_;
  uint8_t         slaveId_;
  uint32_t        baudRate_;
  int8_t          rxPin_;
  int8_t          txPin_;

  void clearRxBuffer() {
    while (serial_.available() > 0) {
      serial_.read();
    }
  }

  bool readHoldingRegister(uint16_t regAddr, uint16_t &rawOut) {
    clearRxBuffer();
    const uint8_t result = node_.readHoldingRegisters(regAddr, 1);
    if (result != node_.ku8MBSuccess) {
      Serial.printf("[MODBUS] Loi doc Reg[%u], ma loi: 0x%02X\n", regAddr, result);
      return false;
    }
    rawOut = node_.getResponseBuffer(0);
    return true;
  }

public:
  struct Reading {
    float temperature = NAN;
    float humidity    = NAN;
    bool  tempValid   = false;
    bool  humValid    = false;
  };

  ModbusSensor(HardwareSerial &serial, uint8_t slaveId,
               uint32_t baudRate, int8_t rxPin, int8_t txPin)
      : serial_(serial),
        slaveId_(slaveId),
        baudRate_(baudRate),
        rxPin_(rxPin),
        txPin_(txPin) {}

  void begin() {
    serial_.begin(baudRate_, SERIAL_8N1, rxPin_, txPin_);
    node_.begin(slaveId_, serial_);
  }

  Reading read() {
    Reading out{};
    uint16_t raw = 0;

    if (readHoldingRegister(REG_TEMPERATURE, raw)) {
      out.temperature = static_cast<int16_t>(raw) / 10.0f;
      out.tempValid   = true;
    }
    vTaskDelay(pdMS_TO_TICKS(INTER_FRAME_DELAY_MS));

    if (readHoldingRegister(REG_HUMIDITY, raw)) {
      out.humidity = static_cast<float>(raw) / 10.0f;
      out.humValid = true;
    }
    vTaskDelay(pdMS_TO_TICKS(INTER_FRAME_DELAY_MS));

    return out;
  }
};