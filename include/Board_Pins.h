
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

// Cảm biến nhiệt độ lương thực DS18B20 (1-Wire)
#define PIN_DS18B20       5   // Chân D2 trên YoloUNO

// Cảm biến chất lượng không khí MQ-135 (ADC qua cầu phân áp)
#define PIN_MQ135         1   // Chân A0 trên YoloUNO

// Cảm biến nhiệt độ & độ ẩm không khí DHT20 (I2C)
#define PIN_I2C_SDA       11  // G11 - Cổng Grove I2C
#define PIN_I2C_SCL       12  // G12 - Cổng Grove I2C

// Module Mini Relay điều khiển quạt thông gió
#define PIN_FAN_RELAY     6   // Chân D3 trên YoloUNO


// ==========================================
// OUTDOOR NODE - YOLO UNO
// ==========================================

#elif defined(DEVICE_OUTDOOR_NODE)

// Cảm biến nhiệt độ & độ ẩm ngoài trời qua RS485 (UART1)
#define PIN_RS485_TX      6   // Chân D3 trên YoloUNO -> chân TX module RS485
#define PIN_RS485_RX      7   // Chân D4 trên YoloUNO -> chân RX module RS485
#define PIN_LED           1

// ==========================================
// GATEWAY - ESP32 DEVKIT
// ==========================================

#elif defined(DEVICE_GATEWAY)

// ESP-NOW không cần chân GPIO riêng.

#endif

#endif
