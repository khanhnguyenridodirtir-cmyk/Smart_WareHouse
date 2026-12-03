import serial

from app.config import (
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
        if self.is_connected():
            return True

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
            self.connection = None
            print(f"[SERIAL ERROR] {error}")
            return False

    # --------------------------------------
    # Check connection
    # --------------------------------------
    def is_connected(self):
        return (
            self.connection is not None
            and self.connection.is_open
        )

    # --------------------------------------
    # Receive raw JSON string
    # --------------------------------------
    def receive(self):
        if not self.is_connected():
            return None

        try:
            raw_data = self.connection.readline(MAX_LINE_SIZE)

            if not raw_data:
                return None

            # A complete packet must end with newline
            if not raw_data.endswith(b"\n"):
                if DEBUG_MODE:
                    print("[SERIAL ERROR] Incomplete packet")
                return None

            message = raw_data.decode("utf-8", errors="strict").strip()

            if not message:
                return None

            if DEBUG_MODE:
                print(f"[SERIAL RX] {message}")

            return message

        except UnicodeDecodeError:
            print("[SERIAL ERROR] Invalid UTF-8 data")
            return None

        except serial.SerialException as error:
            print(f"[SERIAL ERROR] {error}")
            self.disconnect()
            self.running = False
            return None

    # --------------------------------------
    # Send pre-packed JSON string
    # --------------------------------------
    def send(self, message):
        if not self.is_connected():
            print("[SERIAL ERROR] Connection is not open")
            return False

        if not isinstance(message, str):
            print("[SERIAL ERROR] Message must be a string")
            return False

        try:
            # Ensure one packet occupies one line
            if "\n" in message or "\r" in message:
                print("[SERIAL ERROR] Message contains newline")
                return False

            raw_data = (message + "\n").encode("utf-8")

            if len(raw_data) > MAX_LINE_SIZE:
                print("[SERIAL ERROR] Packet exceeds maximum size")
                return False

            self.connection.write(raw_data)

            if DEBUG_MODE:
                print(f"[SERIAL TX] {message}")

            return True

        except (serial.SerialException, UnicodeEncodeError) as error:
            print(f"[SERIAL ERROR] Failed to send data: {error}")
            return False

    # --------------------------------------
    # Disconnect
    # --------------------------------------
    def disconnect(self):
        self.running = False

        if self.connection is not None:
            if self.connection.is_open:
                self.connection.close()

            self.connection = None

        print("[SERIAL] Disconnected")
