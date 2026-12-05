import json
import time
import paho.mqtt.client as mqtt
from PC_GateWay.app.config import(
    COREIOT_ACCESS_TOKEN,
    COREIOT_HOST,
    COREIOT_PORT
)   
HOST = COREIOT_HOST
PORT = COREIOT_PORT
ACCESS_TOKEN = COREIOT_ACCESS_TOKEN


def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[MQTT] Connected, code={reason_code}")
    # Đăng ký nghe mọi lệnh RPC từ Dashboard của bạn kia
    client.subscribe("v1/devices/me/rpc/request/+")


def on_message(client, userdata, msg):
    request_id = msg.topic.split("/")[-1]
    payload = json.loads(msg.payload.decode())
    print(f"[RPC RX] id={request_id} | payload={payload}")

    # Trả lời xác nhận RPC và cập nhật lại trạng thái quạt để test nút bấm
    if payload.get("method") == "fan.set":
        enabled = bool(payload.get("params", {}).get("enabled", False))
        client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"ok": True}))
        client.publish("v1/devices/me/telemetry", json.dumps({"fan_status": enabled}))
        print(f"[RPC ACK] Đã phản hồi fan_status={enabled}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(ACCESS_TOKEN)
client.on_connect = on_connect
client.on_message = on_message

client.connect(HOST, PORT, keepalive=60)
client.loop_start()

time.sleep(1)
# Đẩy thử 1 gói dữ liệu giả lên Dashboard
sample = {
    "air_temperature_c": 29.5,
    "grain_temperature_c": 30.2,
    "air_humidity_pct": 55.0,
    "outdoor_temperature_c": 33.0,
    "outdoor_humidity_pct": 60.0,
    "mold_risk": "LOW",
    "fan_status": False,
    "node_status": "ONLINE",
}
client.publish("v1/devices/me/telemetry", json.dumps(sample))
print("[MQTT TX] Đã gửi dữ liệu mẫu. Nhờ bạn kia bấm nút quạt trên Dashboard (Ctrl+C để dừng)...")

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    client.loop_stop()
    client.disconnect()