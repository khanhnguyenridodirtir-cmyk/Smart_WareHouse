#pragma once

#include <Arduino.h>

class FanController {
private:
  uint8_t  pin_;
  bool     activeHigh_;
  bool     isOn_      = false;
  bool     hasTimer_  = false;
  uint32_t autoOffMs_ = 0;

  void applyState(bool enabled) {
    isOn_ = enabled;
    const uint8_t level = (enabled == activeHigh_) ? HIGH : LOW;
    digitalWrite(pin_, level);
  }

public:
  explicit FanController(uint8_t pin, bool activeHigh = true)
      : pin_(pin), activeHigh_(activeHigh) {}

  void begin() {
    pinMode(pin_, OUTPUT);
    applyState(false);
  }

  // Bật/tắt quạt; nếu durationSec > 0 thì tự động tắt sau khi hết thời gian
  void set(bool enabled, uint16_t durationSec = 0) {
    applyState(enabled);
    if (enabled && durationSec > 0) {
      autoOffMs_ = millis() + static_cast<uint32_t>(durationSec) * 1000UL;
      hasTimer_  = true;
    } else {
      hasTimer_ = false;
    }
  }

  // Gọi trong loop() để tự động ngắt quạt khi hết thời gian hẹn giờ
  void update() {
    if (isOn_ && hasTimer_ && static_cast<int32_t>(millis() - autoOffMs_) >= 0) {
      applyState(false);
      hasTimer_ = false;
    }
  }

  bool isOn() const { return isOn_; }
};