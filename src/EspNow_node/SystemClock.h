#pragma once

#include <Arduino.h>
#include <sys/time.h>
#include <time.h>

class SystemClock {
private:
  static constexpr time_t MIN_VALID_EPOCH = 1735689600;  // 2025-01-01T00:00:00Z
  static constexpr time_t FALLBACK_EPOCH  = 1796256000;  // Moc du phong khi chua sync PC

public:
  bool syncEpoch(time_t epoch) {
    if (epoch <= 0) return false;
    timeval tv = {.tv_sec = epoch, .tv_usec = 0};
    return settimeofday(&tv, nullptr) == 0;
  }

  String isoTimestamp() const {
    time_t now;
    time(&now);
    if (now < MIN_VALID_EPOCH) {
      now = FALLBACK_EPOCH + (millis() / 1000);
    }

    struct tm timeinfo;
    gmtime_r(&now, &timeinfo);

    char buf[25];
    strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &timeinfo);
    return String(buf);
  }
};