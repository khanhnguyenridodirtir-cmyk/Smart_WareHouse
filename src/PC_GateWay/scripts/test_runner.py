import argparse
import json
import logging
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SUPPORTED_MODES = ("rf", "cmd", "ota", "ai", "health", "e2e")

# Logger prefixes allowed on console for each measurement mode
MODE_ALLOWED_LOGGERS: dict[str, tuple[str, ...]] = {
    "rf": (
        "test_runner",
        "app.communication.serial_client",
        "app.core.pipeline",
        "app.processing",
    ),
    "cmd": (
        "test_runner",
        "app.core.command_manager",
        "app.core.pipeline",
    ),
    "ota": (
        "test_runner",
        "app.ota.ota_manager",
    ),
    "ai": (
        "test_runner",
        "app.ai.controller",
        "app.ai.predictor",
    ),
    "health": (
        "test_runner",
        "app.core.health_monitor",
        "app.cloud.core_iot_cuc",
        "app.cloud.cloud_core_iot",
    ),
    "e2e": (
        "test_runner",
        "app.cloud.cloud_core_iot",
        "app.cloud.core_iot_cuc",
        "app.cloud.command_rpc",
        "app.core.command_manager",
    ),
}


class ModeLogFilter(logging.Filter):
    """Lọc log hiển thị trên terminal theo chế độ đo (--mode) và tùy chọn --node."""

    def __init__(self, mode: str, node_filter: Optional[str] = None) -> None:
        super().__init__()
        if mode not in MODE_ALLOWED_LOGGERS:
            raise ValueError(f"Unsupported mode: {mode}")
        self.mode = mode
        self.node_filter = node_filter
        self.allowed_prefixes = MODE_ALLOWED_LOGGERS[mode]

    def filter(self, record: logging.LogRecord) -> bool:
        name = record.name or ""
        if not any(name == p or name.startswith(p + ".") for p in self.allowed_prefixes):
            return False

        # Luôn giữ log của chính test_runner
        if name == "test_runner":
            return True

        msg = record.getMessage()
        if self.node_filter and self.node_filter not in msg:
            # Trong mode cmd/ota/health vẫn giữ log hệ thống chung nếu không nhắc node cụ thể
            if self.mode in ("rf", "ai"):
                return False
        return True


class MetricsCollector:
    """Thu thập và tính toán bảng số liệu tóm tắt cho từng chế độ đo."""

    def __init__(self, mode: str, node_filter: Optional[str] = None) -> None:
        self.mode = mode
        self.node_filter = node_filter
        self.started_at = time.monotonic()

        # RF metrics
        self.rf_received = 0
        self.rf_duplicates = 0
        self.rf_dropped = 0
        self.rf_serial_text = 0
        self.rf_lost_seqs = 0
        self.rf_last_seq: dict[str, int] = {}
        self.rf_last_ts: dict[str, float] = {}

        # CMD metrics
        self.cmd_sent = 0
        self.cmd_acked = 0
        self.cmd_failed = 0
        self.cmd_retries = 0
        self.cmd_sent_time: dict[str, float] = {}
        self.cmd_rtts_ms: list[float] = []

        # OTA metrics (supports N sessions)
        self.ota_started_at: Optional[float] = None
        self.ota_finished_at: Optional[float] = None
        self.ota_total_bytes = 0
        self.ota_total_chunks = 0
        self.ota_last_pct_milestone = -1
        self.ota_retries = 0
        self.ota_status = "N/A"
        self.ota_current_node = ""
        self.ota_current_file = ""
        self.ota_current_md5 = ""
        self.ota_sessions: list[dict[str, Any]] = []

        # E2E CoreIoT metrics (Test 4)
        self.e2e_tel_latencies_ms: list[float] = []
        self.e2e_tel_pending: dict[int, float] = {}
        self.e2e_rpc_sent = 0
        self.e2e_rpc_acked = 0
        self.e2e_rpc_failed = 0
        self.e2e_rpc_latencies_ms: list[float] = []
        self.e2e_rpc_local_rtts_ms: list[float] = []
        self.e2e_rpc_pending: dict[str, tuple[float, float]] = {}  # cmd_id -> (t_rpc_rx, t_cmd_tx)

        # AI metrics
        self.ai_count = 0
        self.ai_risk_counts: Counter[str] = Counter()
        self.ai_infer_times_ms: list[float] = []
        self.ai_last_infer_ms: float = 0.0

        # Health metrics
        self.health_transitions = 0
        self.health_offline_events = 0
        self.health_online_events = 0
        self.health_total_telemetry = 0
        self.health_offline_telemetry_saved = 0
        self.cloud_disconnect_count = 0
        self.cloud_reconnect_count = 0
        self.cloud_last_disconnect_ts: Optional[float] = None
        self.cloud_downtimes_s: list[float] = []
        self.health_event_logs: list[str] = []

    def record_rf_packet(self, node_id: str, seq: int, now: Optional[float] = None) -> tuple[float, int]:
        if self.node_filter and node_id != self.node_filter:
            return 0.0, 0
        ts = now if now is not None else time.monotonic()
        self.rf_received += 1

        dt = ts - self.rf_last_ts[node_id] if node_id in self.rf_last_ts else 0.0
        self.rf_last_ts[node_id] = ts

        lost = 0
        if node_id in self.rf_last_seq:
            prev = self.rf_last_seq[node_id]
            if seq > prev + 1:
                lost = seq - prev - 1
                self.rf_lost_seqs += lost
        self.rf_last_seq[node_id] = seq
        return dt, lost

    def record_rf_duplicate(self) -> None:
        self.rf_duplicates += 1

    def record_rf_dropped(self) -> None:
        self.rf_dropped += 1

    def record_rf_serial_text(self) -> None:
        self.rf_serial_text += 1

    def record_cmd_sent(self, command_id: str, now: Optional[float] = None) -> None:
        ts = now if now is not None else time.monotonic()
        self.cmd_sent += 1
        self.cmd_sent_time[command_id] = ts

    def record_cmd_ack(self, command_id: str, now: Optional[float] = None) -> Optional[float]:
        ts = now if now is not None else time.monotonic()
        self.cmd_acked += 1
        sent_ts = self.cmd_sent_time.pop(command_id, None)
        if sent_ts is None:
            return None
        rtt_ms = (ts - sent_ts) * 1000.0
        self.cmd_rtts_ms.append(rtt_ms)
        return rtt_ms

    def record_cmd_failed(self, count: int = 1) -> None:
        self.cmd_failed += count

    def record_ai_result(self, result: Any, infer_ms: float) -> None:
        if self.node_filter and result.node_id != self.node_filter:
            return
        self.ai_count += 1
        self.ai_risk_counts[result.mold_risk_label] += 1
        self.ai_infer_times_ms.append(infer_ms)

    def record_health_change(self, online: bool, node_id: str = "") -> None:
        self.health_transitions += 1
        ts = datetime.now().strftime("%H:%M:%S")
        if online:
            self.health_online_events += 1
            if node_id:
                self.health_event_logs.append(f"{ts} | NODE {node_id} -> ONLINE")
        else:
            self.health_offline_events += 1
            if node_id:
                self.health_event_logs.append(f"{ts} | NODE {node_id} -> OFFLINE")

    def record_cloud_disconnect(self, now: Optional[float] = None) -> None:
        ts_mono = now if now is not None else time.monotonic()
        if self.cloud_last_disconnect_ts is None:
            self.cloud_last_disconnect_ts = ts_mono
            self.cloud_disconnect_count += 1
            self.health_event_logs.append(f"{datetime.now().strftime('%H:%M:%S')} | CLOUD -> DISCONNECTED")

    def record_cloud_reconnect(self, now: Optional[float] = None) -> Optional[float]:
        ts_mono = now if now is not None else time.monotonic()
        if self.cloud_last_disconnect_ts is None:
            return None
        downtime = ts_mono - self.cloud_last_disconnect_ts
        self.cloud_last_disconnect_ts = None
        self.cloud_reconnect_count += 1
        self.cloud_downtimes_s.append(downtime)
        self.health_event_logs.append(
            f"{datetime.now().strftime('%H:%M:%S')} | CLOUD -> RECONNECTED (mất mạng {downtime:.2f}s)"
        )
        return downtime

    def record_health_telemetry(self, cloud_connected: bool) -> None:
        self.health_total_telemetry += 1
        if not cloud_connected:
            self.health_offline_telemetry_saved += 1

    def record_ota_start(
        self, node_id: str, firmware_path: str, size_bytes: int, total_chunks: int, md5_hash: str, now: Optional[float] = None
    ) -> None:
        self.ota_started_at = now if now is not None else time.monotonic()
        self.ota_finished_at = None
        self.ota_total_bytes = size_bytes
        self.ota_total_chunks = total_chunks
        self.ota_last_pct_milestone = -1
        self.ota_retries = 0
        self.ota_status = "RUNNING"
        self.ota_current_node = node_id
        self.ota_current_file = Path(firmware_path).name
        self.ota_current_md5 = md5_hash

    def record_ota_finish(self, status: str, now: Optional[float] = None) -> dict[str, Any]:
        ts = now if now is not None else time.monotonic()
        self.ota_finished_at = ts
        self.ota_status = status
        dur = (ts - self.ota_started_at) if self.ota_started_at is not None else 0.0
        speed = (self.ota_total_bytes / dur) if dur > 0 else 0.0
        session = {
            "run": len(self.ota_sessions) + 1,
            "node_id": self.ota_current_node,
            "file": self.ota_current_file,
            "size_bytes": self.ota_total_bytes,
            "chunks": self.ota_total_chunks,
            "md5": self.ota_current_md5,
            "retries": self.ota_retries,
            "status": status,
            "duration_s": dur,
            "speed_bps": speed,
        }
        self.ota_sessions.append(session)
        return session

    def record_e2e_tel_pub(self, mid: int, now: Optional[float] = None) -> None:
        self.e2e_tel_pending[mid] = now if now is not None else time.monotonic()

    def record_e2e_tel_puback(self, mid: int, now: Optional[float] = None) -> Optional[float]:
        sent_ts = self.e2e_tel_pending.pop(mid, None)
        if sent_ts is None:
            return None
        lat_ms = ((now if now is not None else time.monotonic()) - sent_ts) * 1000.0
        self.e2e_tel_latencies_ms.append(lat_ms)
        return lat_ms

    def record_e2e_rpc_cmd(self, command_id: str, t_rpc_rx: float, t_cmd_tx: Optional[float] = None) -> None:
        self.e2e_rpc_sent += 1
        self.e2e_rpc_pending[command_id] = (t_rpc_rx, t_cmd_tx if t_cmd_tx is not None else t_rpc_rx)

    def record_e2e_rpc_ack(self, command_id: str, now: Optional[float] = None) -> Optional[tuple[float, float]]:
        pair = self.e2e_rpc_pending.pop(command_id, None)
        if pair is None:
            return None
        ts = now if now is not None else time.monotonic()
        t_rpc_rx, t_cmd_tx = pair
        e2e_ms = (ts - t_rpc_rx) * 1000.0
        local_ms = (ts - t_cmd_tx) * 1000.0
        self.e2e_rpc_acked += 1
        self.e2e_rpc_latencies_ms.append(e2e_ms)
        self.e2e_rpc_local_rtts_ms.append(local_ms)
        return e2e_ms, local_ms

    def record_e2e_rpc_fail(self, command_id: str) -> None:
        if self.e2e_rpc_pending.pop(command_id, None) is not None:
            self.e2e_rpc_failed += 1

    def build_summary(self) -> str:
        elapsed = time.monotonic() - self.started_at
        lines = [
            "============================================================",
            f"BẢNG TÓM TẮT ĐO ĐẠC - MODE: {self.mode.upper()}",
            f"Thời gian chạy: {elapsed:.2f} s | Node lọc: {self.node_filter or 'ALL'}",
            "------------------------------------------------------------",
        ]

        if self.mode == "rf":
            expected = self.rf_received + self.rf_lost_seqs
            pdr = (self.rf_received / expected * 100.0) if expected > 0 else 0.0
            lines.extend([
                f"Tổng gói hợp lệ nhận được : {self.rf_received}",
                f"Số sequence bị nhảy/mất   : {self.rf_lost_seqs}",
                f"Gói trùng lặp (duplicate) : {self.rf_duplicates}",
                f"Gói JSON lỗi (dropped)    : {self.rf_dropped}",
                f"Dòng text Serial (bỏ qua) : {self.rf_serial_text}",
                f"Tỷ lệ nhận thành công PDR : {pdr:.2f}%",
            ])
        elif self.mode == "cmd":
            ack_rate = (self.cmd_acked / self.cmd_sent * 100.0) if self.cmd_sent > 0 else 0.0
            if self.cmd_rtts_ms:
                rtt_min = min(self.cmd_rtts_ms)
                rtt_avg = sum(self.cmd_rtts_ms) / len(self.cmd_rtts_ms)
                rtt_max = max(self.cmd_rtts_ms)
            else:
                rtt_min = rtt_avg = rtt_max = 0.0
            lines.extend([
                f"Tổng lệnh đã gửi          : {self.cmd_sent}",
                f"Số lệnh nhận ACK          : {self.cmd_acked}",
                f"Số lệnh timeout/fail      : {self.cmd_failed}",
                f"Tỷ lệ ACK thành công      : {ack_rate:.2f}%",
                f"RTT min / avg / max (ms)  : {rtt_min:.2f} / {rtt_avg:.2f} / {rtt_max:.2f}",
            ])
        elif self.mode == "ota":
            if self.ota_sessions:
                durs = [s["duration_s"] for s in self.ota_sessions]
                avg_d = sum(durs) / len(durs)
                min_d = min(durs)
                max_d = max(durs)
                lines.extend([
                    f"Số lần nạp OTA hoàn tất   : {len(self.ota_sessions)}",
                    f"Thời gian nạp TB / Min/Max: {avg_d:.2f} / {min_d:.2f} / {max_d:.2f} s",
                    "Chi tiết từng lần nạp:",
                ])
                for s in self.ota_sessions:
                    lines.append(
                        f"  - Lần {s['run']}: node={s['node_id']} | file={s['file']} ({s['size_bytes']}B, {s['chunks']} chunks) "
                        f"| time={s['duration_s']:.2f}s | speed={s['speed_bps']:.1f} B/s | retry={s['retries']} | status={s['status']} | md5={s['md5'][:10]}..."
                    )
            else:
                dur = (
                    (self.ota_finished_at or time.monotonic()) - self.ota_started_at
                    if self.ota_started_at is not None
                    else 0.0
                )
                speed = (self.ota_total_bytes / dur) if dur > 0 else 0.0
                lines.extend([
                    f"Trạng thái OTA            : {self.ota_status}",
                    f"Kích thước firmware       : {self.ota_total_bytes} bytes ({self.ota_total_chunks} chunks)",
                    f"Số lần retry/fail         : {self.ota_retries}",
                    f"Tổng thời gian nạp        : {dur:.2f} s",
                    f"Tốc độ trung bình         : {speed:.1f} bytes/s",
                ])
        elif self.mode == "e2e":
            if self.e2e_tel_latencies_ms:
                t_min = min(self.e2e_tel_latencies_ms)
                t_avg = sum(self.e2e_tel_latencies_ms) / len(self.e2e_tel_latencies_ms)
                t_max = max(self.e2e_tel_latencies_ms)
            else:
                t_min = t_avg = t_max = 0.0

            rpc_rate = (self.e2e_rpc_acked / self.e2e_rpc_sent * 100.0) if self.e2e_rpc_sent > 0 else 0.0
            if self.e2e_rpc_latencies_ms:
                r_min = min(self.e2e_rpc_latencies_ms)
                r_avg = sum(self.e2e_rpc_latencies_ms) / len(self.e2e_rpc_latencies_ms)
                r_max = max(self.e2e_rpc_latencies_ms)
                l_avg = sum(self.e2e_rpc_local_rtts_ms) / len(self.e2e_rpc_local_rtts_ms)
            else:
                r_min = r_avg = r_max = l_avg = 0.0

            lines.extend([
                f"[Telemetry -> CoreIoT PUBACK] Số mẫu (N) : {len(self.e2e_tel_latencies_ms)}",
                f"[Telemetry -> CoreIoT PUBACK] Min/Avg/Max: {t_min:.2f} / {t_avg:.2f} / {t_max:.2f} ms",
                "------------------------------------------------------------",
                f"[CoreIoT RPC -> Quạt ACK]     Số lệnh    : {self.e2e_rpc_sent} (ACK: {self.e2e_rpc_acked}, Fail: {self.e2e_rpc_failed}, Rate: {rpc_rate:.2f}%)",
                f"[CoreIoT RPC -> Quạt ACK]     Min/Avg/Max: {r_min:.2f} / {r_avg:.2f} / {r_max:.2f} ms",
                f"[Chặng cục bộ Gateway <-> Node] Avg RTT  : {l_avg:.2f} ms",
            ])
        elif self.mode == "ai":
            avg_ms = (
                sum(self.ai_infer_times_ms) / len(self.ai_infer_times_ms)
                if self.ai_infer_times_ms
                else 0.0
            )
            max_ms = max(self.ai_infer_times_ms) if self.ai_infer_times_ms else 0.0
            lines.extend([
                f"Tổng số lần suy luận      : {self.ai_count}",
                f"Phân bố SAFE/WARN/DANGER  : {self.ai_risk_counts.get('SAFE', 0)} / {self.ai_risk_counts.get('WARNING', 0)} / {self.ai_risk_counts.get('DANGER', 0)}",
                f"Thời gian suy luận avg/max: {avg_ms:.2f} / {max_ms:.2f} ms",
            ])
        elif self.mode == "health":
            avg_down = (
                sum(self.cloud_downtimes_s) / len(self.cloud_downtimes_s)
                if self.cloud_downtimes_s
                else 0.0
            )
            lines.extend([
                f"Tổng gói telemetry nhận   : {self.health_total_telemetry}",
                f"Lưu đệm SQLite khi offline: {self.health_offline_telemetry_saved}",
                f"Số lần mất kết nối Cloud  : {self.cloud_disconnect_count}",
                f"Số lần reconnect Cloud    : {self.cloud_reconnect_count} (TB mất mạng: {avg_down:.2f} s)",
                f"Node đổi trạng thái       : {self.health_transitions} (OFFLINE: {self.health_offline_events} | ONLINE: {self.health_online_events})",
            ])
            if self.health_event_logs:
                lines.append("Nhật ký chuyển trạng thái :")
                for ev in self.health_event_logs:
                    lines.append(f"  - {ev}")

        lines.append("============================================================")
        return "\n".join(lines)


def setup_logging_for_mode(mode: str, node_filter: Optional[str], log_dir: Path) -> tuple[Path, logging.Logger]:
    log_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_log_path = log_dir / f"raw_{mode}_{ts}.log"

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")

    # 1. File handler: ghi toàn bộ log thô (không lọc)
    fh = logging.FileHandler(raw_log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    root.addHandler(fh)

    # 2. Console handler: chỉ in log phù hợp với --mode
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    ch.addFilter(ModeLogFilter(mode, node_filter=node_filter))
    root.addHandler(ch)

    # Tắt log ồn của uvicorn nếu có
    for noisy in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return raw_log_path, logging.getLogger("test_runner")


def attach_measurement_wrappers(
    mode: str,
    collector: MetricsCollector,
    runner_logger: logging.Logger,
    pipeline: Any,
    command_manager: Any,
    ota_manager: Any,
    ai_controller: Any,
    coreiot_cuc: Any = None,
) -> None:
    """Gắn wrapper/hook nhẹ lên các module hiện có mà không sửa logic gốc."""
    dispatcher = pipeline.dispatcher

    if mode == "rf":
        orig_process = pipeline.process

        def wrapped_process(raw_message: str):
            res = orig_process(raw_message)
            stripped = raw_message.lstrip()
            if not stripped.startswith("{"):
                # Dòng log/boot text từ Serial ESP32, không phải gói JSON
                collector.record_rf_serial_text()
                return res
            try:
                pkt = json.loads(raw_message)
            except Exception:
                collector.record_rf_dropped()
                runner_logger.warning("[RF] DROPPED malformed JSON packet")
                return res

            if pkt.get("type") == "telemetry":
                node_id = str(pkt.get("node_id", ""))
                seq = pkt.get("sequence")
                if res is None and isinstance(seq, int):
                    collector.record_rf_duplicate()
                    runner_logger.info("[RF] DUPLICATE/DROPPED node=%s seq=%s", node_id, seq)
                elif res is not None and isinstance(seq, int):
                    dt, lost = collector.record_rf_packet(node_id, seq)
                    if not collector.node_filter or node_id == collector.node_filter:
                        runner_logger.info(
                            "[RF] RX node=%s | seq=%d | dt=%.3fs | lost=%d",
                            node_id,
                            seq,
                            dt,
                            lost,
                        )
            return res

        pipeline.process = wrapped_process

    elif mode == "cmd":
        orig_send = command_manager.send_command
        orig_timeouts = command_manager.process_timeouts

        def wrapped_send(target_node_id, action, parameters=None, source="gateway_local", ttl_seconds=None):
            cmd = orig_send(target_node_id, action, parameters=parameters, source=source, ttl_seconds=ttl_seconds)
            if cmd is not None:
                if not collector.node_filter or target_node_id == collector.node_filter:
                    collector.record_cmd_sent(cmd.command_id)
                    runner_logger.info(
                        "[CMD] TX id=%s | node=%s | action=%s | params=%s",
                        cmd.command_id,
                        target_node_id,
                        action,
                        parameters,
                    )
            return cmd

        def on_ack_event(ack):
            if collector.node_filter and ack.target_node_id != collector.node_filter:
                return
            if ack.command_id not in collector.cmd_sent_time:
                return
            rtt = collector.record_cmd_ack(ack.command_id)
            runner_logger.info(
                "[CMD] ACK id=%s | node=%s | status=%s | RTT=%s",
                ack.command_id,
                ack.target_node_id,
                getattr(ack.status, "value", ack.status),
                f"{rtt:.2f}ms" if rtt is not None else "N/A",
            )

        def wrapped_timeouts():
            failed = orig_timeouts()
            if failed:
                relevant = [
                    c for c in failed
                    if not collector.node_filter or getattr(c, "target_node_id", None) == collector.node_filter
                ]
                if relevant:
                    collector.record_cmd_failed(len(relevant))
                    runner_logger.warning("[CMD] TIMEOUT/FAIL count=%d", len(relevant))
            return failed

        command_manager.send_command = wrapped_send
        command_manager.process_timeouts = wrapped_timeouts
        dispatcher.register("command_ack_received", on_ack_event)

    elif mode == "ota":
        orig_start = ota_manager.start_ota
        orig_on_ack = ota_manager.on_ack
        orig_on_fail = ota_manager.on_commands_failed

        def wrapped_start(node_id: str, firmware_path: str):
            ok = orig_start(node_id, firmware_path)
            if ok:
                chunks = int(getattr(ota_manager, "total_chunks", 0) or 0)
                fw = Path(firmware_path)
                size_b = fw.stat().st_size if fw.is_file() else 0
                md5_h = str(getattr(ota_manager, "md5_hash", "") or "")
                collector.record_ota_start(node_id, firmware_path, size_b, chunks, md5_h)
                runner_logger.info(
                    "[OTA] START #%d node=%s | file=%s | size=%d bytes | chunks=%d | md5=%s",
                    len(collector.ota_sessions) + 1,
                    node_id,
                    fw.name,
                    size_b,
                    chunks,
                    md5_h,
                )
            return ok

        def on_ota_ack_event(ack):
            if collector.ota_status != "RUNNING":
                return
            total = max(1, int(getattr(ota_manager, "total_chunks", 1) or 1))
            idx = int(getattr(ota_manager, "current_chunk_idx", 0) or 0)
            pct = int((idx / total) * 100)
            milestone = (pct // 10) * 10
            if milestone > collector.ota_last_pct_milestone and milestone > 0:
                collector.ota_last_pct_milestone = milestone
                runner_logger.info("[OTA] PROGRESS %d%% (%d/%d chunks)", milestone, idx, total)
            if not getattr(ota_manager, "is_busy", True):
                status = str(getattr(ota_manager, "last_result", "DONE") or "DONE")
                sess = collector.record_ota_finish(status)
                runner_logger.info(
                    "[OTA] FINISHED #%d status=%s | time=%.2fs | speed=%.1f B/s | retries=%d | md5=%s",
                    sess["run"],
                    status,
                    sess["duration_s"],
                    sess["speed_bps"],
                    sess["retries"],
                    sess["md5"],
                )

        def wrapped_on_fail(failed):
            if failed:
                collector.ota_retries += len(failed)
                if collector.ota_status == "RUNNING" and not getattr(ota_manager, "is_busy", True):
                    collector.record_ota_finish(str(getattr(ota_manager, "last_result", "FAILED") or "FAILED"))
            return orig_on_fail(failed)

        ota_manager.start_ota = wrapped_start
        ota_manager.on_commands_failed = wrapped_on_fail
        dispatcher.register("command_ack_received", on_ota_ack_event)

    elif mode == "ai":
        orig_predict = ai_controller.predictor.predict

        def wrapped_predict(*args, **kwargs):
            t0 = time.perf_counter()
            out = orig_predict(*args, **kwargs)
            collector.ai_last_infer_ms = (time.perf_counter() - t0) * 1000.0
            return out

        ai_controller.predictor.predict = wrapped_predict

        def on_ai_evaluated(event: dict[str, Any]) -> None:
            res = event.get("result")
            if res is None:
                return
            collector.record_ai_result(res, collector.ai_last_infer_ms)
            if collector.node_filter and res.node_id != collector.node_filter:
                return
            runner_logger.info(
                "[AI] node=%s | risk=%s (%d) | SSL=%.1fd | EMC=%.2f%% | AH=%.2f/%.2f | fan=%s | infer=%.2fms | %s",
                res.node_id,
                res.mold_risk_label,
                res.mold_risk_level,
                res.ssl_days,
                res.emc,
                res.ah_in,
                res.ah_out or 0.0,
                "ON" if res.fan_recommended else "OFF",
                collector.ai_last_infer_ms,
                res.reason,
            )

        dispatcher.register("ai_evaluated", on_ai_evaluated)

    elif mode == "health":
        def on_status_changed(event: dict[str, Any]) -> None:
            node_id = str(event.get("node_id", ""))
            online = bool(event.get("online", False))
            collector.record_health_change(online, node_id=node_id)
            runner_logger.info(
                "[HEALTH] node=%s -> %s",
                node_id,
                "ONLINE" if online else "OFFLINE",
            )

        def on_health_telemetry(event: dict[str, Any]) -> None:
            telemetry = event.get("telemetry")
            if telemetry is None:
                return
            if collector.node_filter and telemetry.device_id != collector.node_filter:
                return
            cloud_ok = bool(coreiot_cuc.cloud.is_connected()) if (coreiot_cuc and hasattr(coreiot_cuc, "cloud")) else True
            collector.record_health_telemetry(cloud_connected=cloud_ok)

        dispatcher.register("node_status_changed", on_status_changed)
        dispatcher.register("telemetry_received", on_health_telemetry)

        if coreiot_cuc is not None and hasattr(coreiot_cuc, "cloud"):
            cloud = coreiot_cuc.cloud
            orig_on_connect = cloud._on_connect
            orig_on_disconnect = cloud._on_disconnect

            def wrapped_on_connect(client, userdata, flags, reason_code, properties=None):
                orig_on_connect(client, userdata, flags, reason_code, properties)
                if cloud.is_connected():
                    downtime = collector.record_cloud_reconnect()
                    if downtime is not None:
                        runner_logger.info("[HEALTH] Cloud RECONNECTED (sau %.2fs)", downtime)

            def wrapped_on_disconnect(client, userdata, flags, reason_code, properties=None):
                orig_on_disconnect(client, userdata, flags, reason_code, properties)
                collector.record_cloud_disconnect()
                runner_logger.warning("[HEALTH] Cloud DISCONNECTED (code=%s)", reason_code)

            cloud._on_connect = wrapped_on_connect
            cloud._on_disconnect = wrapped_on_disconnect
            cloud._client.on_connect = wrapped_on_connect
            cloud._client.on_disconnect = wrapped_on_disconnect

    elif mode == "e2e":
        if coreiot_cuc is not None and hasattr(coreiot_cuc, "cloud"):
            cloud = coreiot_cuc.cloud
            orig_client_pub = cloud._client.publish
            orig_on_pub = getattr(cloud._client, "on_publish", None)
            orig_on_msg = cloud._on_message
            rpc_rx_state: dict[str, Optional[float]] = {"last_ts": None}

            def wrapped_client_publish(topic, payload=None, qos=0, retain=False, properties=None):
                t_pub = time.monotonic()
                info = orig_client_pub(topic, payload, qos=qos, retain=retain, properties=properties)
                if "telemetry" in str(topic) and getattr(info, "mid", None) is not None:
                    collector.record_e2e_tel_pub(info.mid, now=t_pub)
                return info

            def wrapped_on_publish(client, userdata, mid, reason_code=None, properties=None):
                lat_ms = collector.record_e2e_tel_puback(mid)
                if lat_ms is not None:
                    runner_logger.info(
                        "[E2E-TEL] PUBACK mid=%s | latency=%.2fms (N=%d)",
                        mid,
                        lat_ms,
                        len(collector.e2e_tel_latencies_ms),
                    )
                if orig_on_pub is not None:
                    orig_on_pub(client, userdata, mid, reason_code, properties)

            def wrapped_on_message(client, userdata, msg):
                if "rpc" in str(getattr(msg, "topic", "")):
                    rpc_rx_state["last_ts"] = time.monotonic()
                return orig_on_msg(client, userdata, msg)

            cloud._client.publish = wrapped_client_publish
            cloud._client.on_publish = wrapped_on_publish
            cloud._on_message = wrapped_on_message
            cloud._client.on_message = wrapped_on_message

            orig_send = command_manager.send_command
            orig_timeouts = command_manager.process_timeouts

            def wrapped_e2e_send(target_node_id, action, parameters=None, source="gateway_local", ttl_seconds=None):
                t_rx = rpc_rx_state["last_ts"]
                cmd = orig_send(target_node_id, action, parameters=parameters, source=source, ttl_seconds=ttl_seconds)
                is_coreiot_rpc = (source == "coreiot_rpc") or (
                    isinstance(parameters, dict) and "CoreIoT RPC" in str(parameters.get("reason", ""))
                )
                if cmd is not None and is_coreiot_rpc:
                    if not collector.node_filter or target_node_id == collector.node_filter:
                        t_tx = time.monotonic()
                        collector.record_e2e_rpc_cmd(cmd.command_id, t_rpc_rx=t_rx or t_tx, t_cmd_tx=t_tx)
                        rpc_rx_state["last_ts"] = None
                        runner_logger.info(
                            "[E2E-RPC] TX id=%s | node=%s | action=%s",
                            cmd.command_id,
                            target_node_id,
                            action,
                        )
                return cmd

            def on_e2e_ack(ack):
                res = collector.record_e2e_rpc_ack(ack.command_id)
                if res is not None:
                    e2e_ms, local_ms = res
                    runner_logger.info(
                        "[E2E-RPC] ACK id=%s | node=%s | E2E=%.2fms | local_RTT=%.2fms (N=%d)",
                        ack.command_id,
                        ack.target_node_id,
                        e2e_ms,
                        local_ms,
                        collector.e2e_rpc_acked,
                    )

            def wrapped_e2e_timeouts():
                failed = orig_timeouts()
                for c in failed:
                    collector.record_e2e_rpc_fail(c.command_id)
                return failed

            command_manager.send_command = wrapped_e2e_send
            command_manager.process_timeouts = wrapped_e2e_timeouts
            dispatcher.register("command_ack_received", on_e2e_ack)


def run_dry_simulation(mode: str, collector: MetricsCollector, runner_logger: logging.Logger) -> None:
    """Chạy giả lập nhanh không cần Serial/CoreIoT để kiểm tra bộ lọc và thống kê."""
    runner_logger.info("[DRY-RUN] Bắt đầu giả lập cho mode='%s'...", mode)
    if mode == "rf":
        for seq in (1, 2, 4, 4, 5):
            if seq == 4 and collector.rf_last_seq.get("grain-01") == 4:
                collector.record_rf_duplicate()
                runner_logger.info("[RF] DUPLICATE node=grain-01 seq=4")
            else:
                dt, lost = collector.record_rf_packet("grain-01", seq)
                runner_logger.info("[RF] RX node=grain-01 | seq=%d | dt=%.3fs | lost=%d", seq, dt, lost)
            time.sleep(0.05)
    elif mode == "cmd":
        collector.record_cmd_sent("cmd-demo-1")
        runner_logger.info("[CMD] TX id=cmd-demo-1 | node=grain-01 | action=fan.set")
        time.sleep(0.03)
        rtt = collector.record_cmd_ack("cmd-demo-1")
        runner_logger.info("[CMD] ACK id=cmd-demo-1 | status=acknowledged | RTT=%.2fms", rtt or 0.0)
    elif mode == "ota":
        for run_idx in range(1, 4):
            collector.record_ota_start("grain-01", "grain_v2.bin", 720656, 3754, "3eec4f7d3b2af82f31278a4e7f1a9d60")
            runner_logger.info("[OTA] START #%d node=grain-01 | size=720656 bytes | chunks=3754", run_idx)
            time.sleep(0.05)
            sess = collector.record_ota_finish("completed")
            runner_logger.info("[OTA] FINISHED #%d status=completed | time=%.2fs", run_idx, sess["duration_s"])
    elif mode == "e2e":
        for mid in (101, 102, 103):
            collector.record_e2e_tel_pub(mid, now=time.monotonic())
            time.sleep(0.04)
            lat = collector.record_e2e_tel_puback(mid)
            runner_logger.info("[E2E-TEL] PUBACK mid=%d | latency=%.2fms", mid, lat or 0.0)
        for cid in ("cmd-e2e-1", "cmd-e2e-2"):
            t_rx = time.monotonic()
            collector.record_e2e_rpc_cmd(cid, t_rpc_rx=t_rx, t_cmd_tx=t_rx + 0.005)
            time.sleep(0.03)
            res = collector.record_e2e_rpc_ack(cid)
            if res is not None:
                runner_logger.info("[E2E-RPC] ACK id=%s | E2E=%.2fms | local_RTT=%.2fms", cid, res[0], res[1])
    elif mode == "ai":
        from app.ai.controller import AIController
        from app.core import DataflowTraffic, Dispatcher
        from app.models.telemetry import GrainTelemetry, OutdoorTelemetry

        sent_cmds: list[tuple[str, str, Any]] = []

        class _MockCmdMgr:
            def send_command(self, target_node_id, action, parameters=None, source="ai_auto", ttl_seconds=None):
                sent_cmds.append((target_node_id, action, parameters))
                return object()

        dispatcher = Dispatcher()
        traffic = DataflowTraffic(default_manual_hold_s=120)
        ai_ctrl = AIController(
            command_manager=_MockCmdMgr(),
            dispatcher=dispatcher,
            fan_cooldown_s=0,
            dataflow_traffic=traffic,
        )

        orig_predict = ai_ctrl.predictor.predict

        def timed_predict(*args, **kwargs):
            t0 = time.perf_counter()
            out = orig_predict(*args, **kwargs)
            collector.ai_last_infer_ms = (time.perf_counter() - t0) * 1000.0
            return out

        ai_ctrl.predictor.predict = timed_predict

        scenarios = [
            ("1. SAFE (Kho an toàn)", (25.0, 50.0), (26.0, 55.0, 26.5, 320.0, "OFF"), False),
            ("2. DANGER + Ngoài trời khô", (26.0, 45.0), (35.0, 89.0, 37.5, 1900.0, "OFF"), False),
            ("3. Khóa ẩm (Ngoài trời ẩm hơn)", (33.0, 90.0), (31.0, 78.0, 32.0, 950.0, "OFF"), False),
            ("4. Xả nhiệt khẩn cấp (>=40°C)", (32.0, 85.0), (41.0, 60.0, 42.0, 900.0, "OFF"), False),
            ("5. Chế độ MANUAL (Nhường quyền)", (26.0, 45.0), (35.0, 89.0, 37.5, 1900.0, "OFF"), True),
        ]

        for idx, (label, (t_out, rh_out), (t_air, rh_in, t_obj, aq, fan_st), is_manual) in enumerate(scenarios, 1):
            sent_cmds.clear()
            if is_manual:
                traffic.request_manual_override("grain-01", duration_s=120)
            else:
                traffic.clear_manual_override("grain-01")

            ts = datetime.now(timezone.utc).isoformat()
            ai_ctrl.on_telemetry({"telemetry": OutdoorTelemetry(device_id="outdoor-01", timestamp=ts, temperature_out=t_out, humidity_out=rh_out)})
            ai_ctrl.on_telemetry({"telemetry": GrainTelemetry(device_id="grain-01", timestamp=ts, temperature=t_air, humidity=rh_in, temperature_object=t_obj, air_quality=aq, fan_status=fan_st)})

            res = ai_ctrl.latest_results["grain-01"]
            collector.record_ai_result(res, collector.ai_last_infer_ms)
            fan_cmds = [c for c in sent_cmds if c[1] == "fan.set"]
            runner_logger.info(
                "[AI] %s | risk=%s | SSL=%.1fd | EMC=%.2f%% | AH=%.2f/%.2f | fan_rec=%s | fan_tx=%d | infer=%.2fms | %s",
                label,
                res.mold_risk_label,
                res.ssl_days,
                res.emc,
                res.ah_in,
                res.ah_out or 0.0,
                "ON" if res.fan_recommended else "OFF",
                len(fan_cmds),
                collector.ai_last_infer_ms,
                res.reason,
            )
    elif mode == "health":
        collector.record_health_change(False)
        runner_logger.info("[HEALTH] node=grain-01 -> OFFLINE")
        collector.record_health_change(True)
        runner_logger.info("[HEALTH] node=grain-01 -> ONLINE")


def main() -> None:
    parser = argparse.ArgumentParser(description="PC_GateWay Measurement & Log Filter Runner")
    parser.add_argument("--mode", required=True, choices=SUPPORTED_MODES, help="Chế độ đo log & thống kê")
    parser.add_argument("--duration", type=int, default=0, help="Thời gian chạy tối đa (giây), 0 = chạy đến Ctrl+C")
    parser.add_argument("--node", type=str, default=None, help="Lọc theo node_id cụ thể (vd: grain-01)")
    parser.add_argument("--dry-run", action="store_true", help="Chạy giả lập nhanh không cần Serial/CoreIoT")
    args = parser.parse_args()

    log_dir = Path(__file__).resolve().parents[1] / "logs"
    raw_log_path, runner_logger = setup_logging_for_mode(args.mode, args.node, log_dir)
    collector = MetricsCollector(mode=args.mode, node_filter=args.node)

    if args.dry_run:
        run_dry_simulation(args.mode, collector, runner_logger)
    else:
        from app import main as gw_main

        (
            db,
            serial_client,
            pipeline,
            command_manager,
            ota_manager,
            health_monitor,
            ai_controller,
            coreiot_cuc,
            dashboard_cuc,
        ) = gw_main.setup()

        attach_measurement_wrappers(
            mode=args.mode,
            collector=collector,
            runner_logger=runner_logger,
            pipeline=pipeline,
            command_manager=command_manager,
            ota_manager=ota_manager,
            ai_controller=ai_controller,
            coreiot_cuc=coreiot_cuc,
        )

        runner_logger.info(
            "TestRunner started | mode=%s | duration=%ss | node=%s | raw_log=%s",
            args.mode,
            args.duration or "inf",
            args.node or "ALL",
            raw_log_path.name,
        )

        start_ts = time.monotonic()
        try:
            gw_main.start_cli_trigger(ota_manager, ai_controller)
            while True:
                if args.duration > 0 and (time.monotonic() - start_ts) >= args.duration:
                    break

                if not serial_client.is_connected():
                    if not serial_client.connect():
                        time.sleep(2)
                        continue

                raw_line = serial_client.receive()
                if raw_line:
                    pipeline.process(raw_line)

                health_monitor.check_nodes()
                failed_commands = command_manager.process_timeouts()
                ota_manager.on_commands_failed(failed_commands)
                coreiot_cuc.process_timeouts(failed_commands)
        except KeyboardInterrupt:
            runner_logger.info("Dừng đo đạc theo yêu cầu người dùng (Ctrl+C).")
        finally:
            serial_client.disconnect()
            coreiot_cuc.stop()
            dashboard_cuc.stop()
            db.close()

    summary_text = collector.build_summary()
    ts_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    summary_path = log_dir / f"summary_{args.mode}_{ts_str}.txt"
    summary_path.write_text(summary_text, encoding="utf-8")

    print("\n" + summary_text)
    print(f"Raw log saved    : {raw_log_path}")
    print(f"Summary saved    : {summary_path}")


if __name__ == "__main__":
    main()
