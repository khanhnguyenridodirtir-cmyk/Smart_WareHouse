
#ifndef BOARD_PINS_H
#define BOARD_PINS_H
/*======================================================
    FILE DÙNG ĐỂ CẤU HÌNH PIN
- Với các cấu hình pin cần thiết hãy đưa vào trong khoảng project của mình
- Ví dụ cần PIN x y ở grain node thì thêm vào phần pin Định nghĩa của DEVICE_GRAIN_NODE bên dưới
- Cấu hình biên dịch tại platformio.ini có bao gồm cờ để khởi động các define này.
 
*///======================================================
// ==========================================
// GRAIN NODE - YOLO UNO
// ==========================================

#if defined(DEVICE_GRAIN_NODE)

#define PIN_DS18B20       4
#define PIN_MQ135         1

// DHT20 sử dụng I2C
// Chân I2C cần xác nhận theo board.

// ==========================================
// OUTDOOR NODE - YOLO UNO
// ==========================================

#elif defined(DEVICE_OUTDOOR_NODE)

// RS485 UART pins
// TODO: xác nhận pin thực tế

// ==========================================
// GATEWAY - ESP32 DEVKIT
// ==========================================

#elif defined(DEVICE_GATEWAY)

// ESP-NOW không cần chân GPIO riêng.

#endif

#endif
