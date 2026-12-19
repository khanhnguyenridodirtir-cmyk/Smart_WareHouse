"""
TCP-to-Serial bridge chạy trên máy Windows (không cần quyền Admin hay usbipd),
giúp PC_GateWay bên trong Docker kết nối tới cổng COM qua:
    SERIAL_PORT=socket://host.docker.internal:7000
"""

import argparse
import socket
import threading
import time
from typing import Optional

import serial
from serial.tools import list_ports

_ESP_UART_KEYWORDS = ("cp210", "ch340", "ch9102", "ftdi", "usb jtag", "espressif", "usb-serial", "uart")


def detect_serial_port() -> Optional[str]:
    preferred: list[str] = []
    others: list[str] = []
    for info in list_ports.comports():
        desc = f"{info.description or ''} {info.manufacturer or ''} {info.hwid or ''}".lower()
        if any(kw in desc for kw in _ESP_UART_KEYWORDS):
            preferred.append(info.device)
        elif info.device:
            others.append(info.device)
    candidates = preferred + others
    return candidates[0] if candidates else None


def bridge_client(conn: socket.socket, ser: serial.Serial) -> None:
    stop_event = threading.Event()

    def tcp_to_serial() -> None:
        try:
            while not stop_event.is_set():
                data = conn.recv(1024)
                if not data:
                    break
                ser.write(data)
        except OSError:
            pass
        finally:
            stop_event.set()

    t = threading.Thread(target=tcp_to_serial, daemon=True)
    t.start()

    try:
        while not stop_event.is_set():
            waiting = ser.in_waiting
            chunk = ser.read(waiting if waiting > 0 else 1)
            if chunk:
                conn.sendall(chunk)
    except OSError:
        pass
    finally:
        stop_event.set()
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Windows TCP-to-Serial Bridge for PC_GateWay Docker")
    parser.add_argument("--port", default="auto", help="Cổng COM (vd: COM3) hoặc 'auto'")
    parser.add_argument("--baud", type=int, default=115200, help="Baudrate (mặc định: 115200)")
    parser.add_argument("--tcp-port", type=int, default=7000, help="Cổng TCP lắng nghe (mặc định: 7000)")
    args = parser.parse_args()

    target_port = detect_serial_port() if args.port.lower() == "auto" else args.port
    if not target_port:
        raise SystemExit("[BRIDGE ERROR] Không tìm thấy cổng COM nào. Hãy cắm ESP32 Gateway hoặc truyền --port COMx.")

    ser = serial.Serial(target_port, baudrate=args.baud, timeout=0.1)
    print(f"[BRIDGE] Opened Serial {target_port} @ {args.baud} baud")

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", args.tcp_port))
    srv.listen(1)
    print(f"[BRIDGE] Listening on 0.0.0.0:{args.tcp_port} -> Docker use SERIAL_PORT=socket://host.docker.internal:{args.tcp_port}")

    try:
        while True:
            conn, addr = srv.accept()
            print(f"[BRIDGE] Docker connected from {addr[0]}:{addr[1]}")
            bridge_client(conn, ser)
            print("[BRIDGE] Docker disconnected, waiting for reconnect...")
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\n[BRIDGE] Stopped.")
    finally:
        srv.close()
        ser.close()


if __name__ == "__main__":
    main()
