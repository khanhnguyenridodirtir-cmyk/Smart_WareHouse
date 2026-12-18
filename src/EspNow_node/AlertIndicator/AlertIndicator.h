#pragma once

#include <Arduino.h>
#include "Board_Pins.h"

class AlertIndicator {
public:
  enum class Level;

private:
  Level     level_       = Level::Off;
  uint32_t  lastToggle_  = 0;
  bool      buzzerState_ = false;

  void applyTrafficLight(bool pinA, bool pinB);
  void setBuzzer(bool on);

public:
  enum class Level {
    Off,      // Tắt hết
    Safe,     // Đèn Xanh - Còi tắt
    Warning,  // Đèn Vàng - Còi bíp ngắt quãng
    Danger    // Đèn Đỏ   - Còi kêu liên tục
  };

  void begin();
  void update();
  void setLevel(Level newLevel);
  Level level() const { return level_; }
};