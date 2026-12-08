import json
import time
import threading
import paho.mqtt.client as mqtt

HOST = "app.coreiot.io"
PORT = 1883
TOKEN = "6qS69Kvn0vYn8AbFoF8D"

state = {
    "fan_status": False,
    "control_mode": "AUTO",
    "manual_until": 0.0,
}

def on_connect(client, userdata, flags, rc):
    print(f"Connected to CoreIoT (rc={rc})")
    client.subscribe("v1/gateway/rpc")
    # Khai báo 2 node con để CoreIoT tự gắn đúng Profile
    client.publish("v1/gateway/connect", json.dumps({"device": "grain-01", "type": "Grain Node"}))
    client.publish("v1/gateway/connect", json.dumps({"device": "outdoor-01", "type": "Outdoor Station"}))

def on_message(client, userdata, msg):
    payload = json.loads(msg.payload.decode("utf-8"))
    print("RPC received:", payload)
    device = payload.get("device")
    data = payload.get("data", {})
    req_id = data.get("id")
    method = data.get("method")
    params = data.get("params", {})

    if device == "grain-01":
        if method == "fan.set":
            state["fan_status"] = bool(params.get("enabled", False))
        elif method == "mode.set":
            if params.get("manual"):
                dur = int(params.get("duration_s", 120))
                state["control_mode"] = "MANUAL"
                state["manual_until"] = time.time() + dur
            else:
                state["control_mode"] = "AUTO"
                state["manual_until"] = 0.0

    # Phản hồi xác nhận để UI không bị Request timeout
    if req_id is not None:
        resp = {"device": device, "id": req_id, "data": {"ok": True}}
        client.publish("v1/gateway/rpc", json.dumps(resp))

client = mqtt.Client()
client.username_pw_set(TOKEN)
client.on_connect = on_connect
client.on_message = on_message
client.connect(HOST, PORT, 60)
client.loop_start()

try:
    while True:
        # Kiểm tra hết giờ Manual thì tự về Auto
        if state["control_mode"] == "MANUAL" and time.time() >= state["manual_until"]:
            state["control_mode"] = "AUTO"
            state["manual_until"] = 0.0
            print("Manual timer expired -> Auto reverted to AUTO")

        ts = int(time.time() * 1000)
        telemetry = {
            "grain-01": [{
                "ts": ts,
                "values": {
                    "air_temperature_c": 27.4,
                    "grain_temperature_c": 28.6,
                    "air_humidity_pct": 61.5,
                    "mold_risk": "LOW",
                    "fan_status": state["fan_status"],
                    "node_status": "ONLINE",
                    "control_mode": state["control_mode"],
                }
            }],
            "outdoor-01": [{
                "ts": ts,
                "values": {
                    "outdoor_temperature_c": 31.0,
                    "outdoor_humidity_pct": 69.0,
                }
            }]
        }
        client.publish("v1/gateway/telemetry", json.dumps(telemetry))
        print("Published telemetry:", state)
        time.sleep(5)
except KeyboardInterrupt:
    client.loop_stop()
    client.disconnect()