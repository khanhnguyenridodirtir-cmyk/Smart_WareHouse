
#ifndef CONFIG_H
#define CONFIG_H

// ==========================================
// DEVELOPMENT MODE
// ==========================================

#define DEVELOPMENT_MODE  1

// 0: Production
// 1: Development
// 2: Testing
#define DEBUG_MODE        1

// ==========================================
// DEBUG FEATURES
// ==========================================

#define DEBUG_SERIAL      1
#define DEBUG_SENSOR      1
#define DEBUG_COMM        1
#define DEBUG_CONTROL     1

// ==========================================
// FEATURE FLAGS
// ==========================================

#define ENABLE_DHT20      1
#define ENABLE_DS18B20    1
#define ENABLE_MQ135      1
#define ENABLE_ODR        1

#define ENABLE_ESP_NOW    1
#define ENABLE_RS485      1
#define ENABLE_FAN        1

// ==========================================
// SYSTEM CONFIGURATION
// ==========================================

#define SENSOR_READ_INTERVAL_MS  2000
#define TELEMETRY_INTERVAL_MS    5000

#endif
