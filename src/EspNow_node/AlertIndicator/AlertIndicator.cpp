#include "AlertIndicator.h"

void AlertIndicator::begin() {
  pinMode(PIN_LED_A, OUTPUT);
  pinMode(PIN_LED_B, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  setLevel(Level::Off);
}

void AlertIndicator::applyTrafficLight(bool pinA, bool pinB) {
  digitalWrite(PIN_LED_A, pinA ? HIGH : LOW);
  digitalWrite(PIN_LED_B, pinB ? HIGH : LOW);
}

void AlertIndicator::setBuzzer(bool on) {
  buzzerState_ = on;
  // digitalWrite(PIN_BUZZER, on ? HIGH : LOW);
}

void AlertIndicator::setLevel(Level newLevel) {
  if (level_ == newLevel) return;
  level_      = newLevel;
  lastToggle_ = millis();

  // Bảng chân trị module LED giao thông 2 dây (A, B):
  // (0,0)=Tắt | (1,0)=Xanh | (0,1)=Vàng | (1,1)=Đỏ
  switch (level_) {
    case Level::Off:
      applyTrafficLight(false, false);
      setBuzzer(false);
      break;
    case Level::Safe:
      applyTrafficLight(true, false);
      setBuzzer(false);
      break;
    case Level::Warning:
      applyTrafficLight(false, true);
      setBuzzer(true);
      break;
    case Level::Danger:
      applyTrafficLight(true, true);
      setBuzzer(true);
      break;
  }
}

void AlertIndicator::update() {
  if (level_ != Level::Warning) return;

  // Chế độ Cảnh báo: còi bíp 200ms mỗi 2 giây
  const uint32_t interval = buzzerState_ ? 200 : 1800;
  if (millis() - lastToggle_  >= interval) {
    lastToggle_ = millis();
    setBuzzer(!buzzerState_);
  }
}