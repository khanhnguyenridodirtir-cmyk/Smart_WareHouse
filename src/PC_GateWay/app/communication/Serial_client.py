import serial
import json

from config.setting import (
    SERIAL_PORT,
    BAUD_RATE,
    SERIAL_TIMEOUT,
    DEBUG_MODE,
    MAX_LINE_SIZE
)


class SerialPC:
    def __init__(self):
        self.port = SERIAL_PORT
        self.baud_rate = BAUD_RATE
        self.timeout = SERIAL_TIMEOUT

        self.connection = None
        self.running = False

    # --------------------------------------
    # Connect to ESP32
    # --------------------------------------
    def connect(self):
        try:
            self.connection = serial.Serial(
                port=self.port,
                baudrate=self.baud_rate,
                timeout=self.timeout
            )

            self.running = True

            print(f"[SERIAL] Connected to {self.port}")
            return True

        except serial.SerialException as error:
            print(f"[SERIAL ERROR] {error}")
            return False

    # --------------------------------------
    # Receive one JSON line
    # --------------------------------------
    def receive(self):
        if self.connection is None or not self.connection.is_open:
            return None

        try:
            raw_data = self.connection.readline(
                MAX_LINE_SIZE
            )

            if not raw_data:
                return None

            message = raw_data.decode(
                "utf-8",
                errors="strict"
            ).strip()

            if not message:
                return None

            if DEBUG_MODE:
                print(f"[SERIAL RAW] {message}")

            # Convert JSON string to Python dictionary
            data = json.loads(message)

            return data

        except UnicodeDecodeError:
            print("[SERIAL ERROR] Invalid UTF-8 data")
            return None

        except json.JSONDecodeError:
            print("[SERIAL ERROR] Invalid JSON packet")
            return None

        except serial.SerialException as error:
            print(f"[SERIAL ERROR] {error}")
            self.running = False
            return None
        # --------------------------------------
    # Send JSON data to ESP32
    # --------------------------------------
    def send(self, data):
        if self.connection is None or not self.connection.is_open:
            print("[SERIAL ERROR] Connection is not open")
            return False

        try:
            # Convert Python dictionary to JSON string
            message = json.dumps(data, ensure_ascii=False)

            # Append newline as packet delimiter
            message += "\n"

            # Encode and transmit
            self.connection.write(message.encode("utf-8"))

            if DEBUG_MODE:
                print(f"[SERIAL TX] {message.strip()}")

            return True

        except (serial.SerialException, TypeError, ValueError) as error:
            print(f"[SERIAL ERROR] Failed to send data: {error}")
            return False
    # --------------------------------------
    # Disconnect
    # --------------------------------------
    def disconnect(self):
        self.running = False

        if self.connection and self.connection.is_open:
            self.connection.close()

        print("[SERIAL] Disconnected")
