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

SUPPORTED_MODES = ("rf", "cmd", "ota", "ai", "health")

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

        # OTA metrics
        self.ota_started_at: Optional[float] = None
        self.ota_finished_at: Optional[float] = None
        self.ota_total_bytes = 0
        self.ota_total_chunks = 0
        self.ota_last_pct_milestone = -1
        self.ota_retries = 0
        self.ota_status = "N/A"

        # AI metrics
        self.ai_count = 0
        self.ai_risk_counts: Counter[str] = Counter()
        self.ai_infer_times_ms: list[float] = []
        self.ai_last_infer_ms: float = 0.0

        # Health metrics
        self.health_transitions = 0
        self.health_offline_events = 0
        self.health_online_events = 0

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

    def record_health_change(self, online: bool) -> None:
        self.health_transitions += 1
        if online:
            self.health_online_events += 1
        else:
            self.health_offline_events += 1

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
            lines.extend([
                f"Tổng số lần đổi trạng thái: {self.health_transitions}",
                f"Số lần mất kết nối OFFLINE: {self.health_offline_events}",
                f"Số lần khôi phục ONLINE   : {self.health_online_events}",
            ])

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
                collector.ota_started_at = time.monotonic()
                collector.ota_total_chunks = int(getattr(ota_manager, "total_chunks", 0) or 0)
                fw = Path(firmware_path)
                collector.ota_total_bytes = fw.stat().st_size if fw.is_file() else 0
                collector.ota_status = "RUNNING"
                runner_logger.info(
                    "[OTA] START node=%s | file=%s | size=%d bytes | chunks=%d",
                    node_id,
                    firmware_path,
                    collector.ota_total_bytes,
                    collector.ota_total_chunks,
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
                collector.ota_finished_at = time.monotonic()
                collector.ota_status = str(getattr(ota_manager, "last_result", "DONE") or "DONE")
                runner_logger.info("[OTA] FINISHED status=%s", collector.ota_status)

        def wrapped_on_fail(failed):
            if failed:
                collector.ota_retries += len(failed)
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
            online = bool(event.get("online", False))
            collector.record_health_change(online)
            runner_logger.info(
                "[HEALTH] node=%s -> %s",
                event.get("node_id"),
                "ONLINE" if online else "OFFLINE",
            )

        dispatcher.register("node_status_changed", on_status_changed)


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
        collector.ota_started_at = time.monotonic()
        collector.ota_total_bytes = 20480
        collector.ota_total_chunks = 20
        runner_logger.info("[OTA] START node=grain-01 | size=20480 bytes | chunks=20")
        time.sleep(0.1)
        collector.ota_finished_at = time.monotonic()
        collector.ota_status = "DONE"
        runner_logger.info("[OTA] PROGRESS 100%% (20/20 chunks) | status=DONE")
    elif mode == "ai":
        from app.ai.predictor import MoldPredictor

        predictor = MoldPredictor()
        t0 = time.perf_counter()
        risk, ssl = predictor.predict(34.0, 82.0, 36.5, 1100.0, 0.2)
        infer_ms = (time.perf_counter() - t0) * 1000.0

        class _MockRes:
            node_id = "grain-01"
            mold_risk_label = {0: "SAFE", 1: "WARNING", 2: "DANGER"}[risk]
            mold_risk_level = risk
            ssl_days = ssl

        collector.record_ai_result(_MockRes(), infer_ms)
        runner_logger.info(
            "[AI] node=grain-01 | risk=%s (%d) | SSL=%.1fd | infer=%.2fms",
            _MockRes.mold_risk_label,
            risk,
            ssl,
            infer_ms,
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
