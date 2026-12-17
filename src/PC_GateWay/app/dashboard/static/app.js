const state = {
  zones: {},
  zoneOrder: [],
  selectedNodeId: null,
  outdoor: { online: false, temperature: null, humidity: null },
  commandLogs: [],
  chart: null,
};

function initChart() {
  const ctx = document.getElementById("zone-chart");
  if (!ctx || typeof Chart === "undefined") return;
  state.chart = new Chart(ctx, {
    type: "line",
    data: {
      labels: [],
      datasets: [
        {
          label: "Nhiệt khối hạt (°C)",
          data: [],
          borderColor: "#d97706",
          backgroundColor: "rgba(217, 119, 6, 0.1)",
          tension: 0.25,
        },
        {
          label: "Nhiệt ngoài trời (°C)",
          data: [],
          borderColor: "#2563eb",
          borderDash: [5, 5],
          tension: 0.25,
        },
        {
          label: "Độ ẩm trong kho (%)",
          data: [],
          borderColor: "#059669",
          tension: 0.25,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      scales: {
        y: { beginAtZero: false },
      },
    },
  });
}

async function loadChartHistory(nodeId) {
  if (!state.chart || !nodeId) return;
  try {
    const res = await fetch(`/api/history/${encodeURIComponent(nodeId)}`);
    const data = await res.json();
    const pts = data.points || [];
    state.chart.data.labels = pts.map((p) => p.time);
    state.chart.data.datasets[0].data = pts.map((p) => p.temperature_object ?? p.temperature);
    state.chart.data.datasets[1].data = pts.map((p) => p.outdoor_temperature);
    state.chart.data.datasets[2].data = pts.map((p) => p.humidity);
    state.chart.update();
  } catch (err) {
    console.error("Lỗi tải lịch sử biểu đồ:", err);
  }
}

function upsertZone(zone) {
  if (!zone || !zone.node_id) return;
  if (!state.zones[zone.node_id]) {
    state.zoneOrder.push(zone.node_id);
  }
  state.zones[zone.node_id] = zone;

  const isVisible = zone.visible !== false;
  if (!state.selectedNodeId && isVisible) {
    state.selectedNodeId = zone.node_id;
  } else if (state.selectedNodeId === zone.node_id && !isVisible) {
    const nextVisible = state.zoneOrder.find((id) => state.zones[id]?.visible !== false);
    state.selectedNodeId = nextVisible || null;
  }
}

function syncOtaNodeDropdown() {
  const select = document.getElementById("ota-node-select");
  if (!select) return;
  const currentVal = select.value;
  const options = [...state.zoneOrder.map((id) => ({
    value: id,
    label: `${state.zones[id].display_name} (${id})`,
  }))];
  options.push({ value: "outdoor-01", label: "Trạm ngoài trời (outdoor-01)" });

  select.innerHTML = options
    .map((o) => `<option value="${o.value}">${o.label}</option>`)
    .join("");
  if (options.some((o) => o.value === currentVal)) {
    select.value = currentVal;
  }
}

function renderOutdoor() {
  const badge = document.getElementById("outdoor-status");
  badge.textContent = state.outdoor.online ? "ONLINE" : "OFFLINE";
  badge.className = `badge ${state.outdoor.online ? "badge-online" : "badge-offline"}`;

  document.getElementById("outdoor-temp").textContent =
    state.outdoor.temperature !== null ? `${state.outdoor.temperature} °C` : "--.- °C";
  document.getElementById("outdoor-hum").textContent =
    state.outdoor.humidity !== null ? `${state.outdoor.humidity} %` : "--.- %";
}

function renderZoneStrip() {
  const container = document.getElementById("zone-strip");
  const hiddenBar = document.getElementById("hidden-zones-bar");
  const visibleIds = state.zoneOrder.filter((id) => state.zones[id]?.visible !== false);
  const hiddenIds = state.zoneOrder.filter((id) => state.zones[id]?.visible === false);

  document.getElementById("zone-count").textContent =
    hiddenIds.length > 0 ? `${visibleIds.length}/${state.zoneOrder.length}` : `${visibleIds.length}`;

  container.innerHTML = visibleIds
    .map((nodeId) => {
      const z = state.zones[nodeId];
      const risk = (z.ai?.mold_risk_label || "SAFE").toLowerCase();
      const isSelected = nodeId === state.selectedNodeId;
      const tempText = z.temperature_object !== null ? `${z.temperature_object}°C` : "--.-°C";
      const humText = z.humidity !== null ? `${z.humidity}%` : "--.-%";

      return `
        <button class="zone-tab risk-${risk} ${isSelected ? "active" : ""}" onclick="selectZone('${nodeId}')">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
            <strong style="font-size:1.05rem; color:#0f172a;">${z.display_name} <span style="font-weight:500; color:#64748b;">(${nodeId})</span></strong>
            <span class="badge ${z.online ? "badge-online" : "badge-offline"}">${z.online ? "ONLINE" : "OFFLINE"}</span>
          </div>
          <div style="display:flex; justify-content:space-between; font-size:0.9rem; color:#334155; margin-bottom:8px;">
            <span>Hạt: <strong>${tempText}</strong></span>
            <span>Ẩm: <strong>${humText}</strong></span>
            <span>Quạt: <strong>${z.fan_status ? "BẬT" : "TẮT"}</strong></span>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span class="badge badge-${risk}">${z.ai?.mold_risk_label || "SAFE"}</span>
            <span style="font-size:0.78rem; font-weight:700; color:#475569;">${z.control?.mode || "AUTO"}</span>
          </div>
        </button>
      `;
    })
    .join("");

  if (hiddenBar) {
    if (hiddenIds.length === 0) {
      hiddenBar.style.display = "none";
      hiddenBar.innerHTML = "";
    } else {
      hiddenBar.style.display = "flex";
      hiddenBar.innerHTML =
        `<strong style="color:#475569;">Kho đang ẩn:</strong>` +
        hiddenIds
          .map((id) => {
            const z = state.zones[id];
            return `
              <span style="display:inline-flex; align-items:center; gap:6px; background:#ffffff; border:1px solid #cbd5e1; border-radius:6px; padding:4px 8px;">
                <span>${z.display_name} (${id})</span>
                <button class="btn btn-auto" style="padding:2px 8px; font-size:0.78rem;" onclick="toggleZoneVisibility('${id}', true)">Hiện</button>
                <button class="btn btn-off" style="padding:2px 8px; font-size:0.78rem;" onclick="removeZoneById('${id}')">Xóa</button>
              </span>
            `;
          })
          .join("");
    }
  }
}

function renderFocusedZone() {
  const removeBtn = document.getElementById("btn-remove-zone");
  const hideBtn = document.getElementById("btn-hide-zone");
  const workspace = document.getElementById("focused-workspace");
  const emptyBanner = document.getElementById("empty-zone-banner");

  const z = state.zones[state.selectedNodeId];
  const hasVisibleZone = Boolean(z && z.visible !== false);

  if (removeBtn) removeBtn.disabled = !hasVisibleZone;
  if (hideBtn) hideBtn.disabled = !hasVisibleZone;
  if (workspace) workspace.style.display = hasVisibleZone ? "block" : "none";
  if (emptyBanner) emptyBanner.style.display = hasVisibleZone ? "none" : "block";

  if (!hasVisibleZone) {
    return;
  }

  document.getElementById("active-zone-title").textContent = `${z.display_name} (${z.node_id})`;
  const onlineBadge = document.getElementById("active-zone-online");
  onlineBadge.textContent = z.online ? "ONLINE" : "OFFLINE";
  onlineBadge.className = `badge ${z.online ? "badge-online" : "badge-offline"}`;

  const simBadge = document.getElementById("active-zone-sim");
  simBadge.style.display = z.ai?.is_simulated ? "inline-flex" : "none";
  document.getElementById("active-zone-updated").textContent = z.updated_at || "--:--:--";

  document.getElementById("kpi-air-temp").textContent =
    z.temperature !== null ? `${z.temperature} °C` : "--.- °C";
  document.getElementById("kpi-grain-temp").textContent =
    z.temperature_object !== null ? `${z.temperature_object} °C` : "--.- °C";
  document.getElementById("kpi-humidity").textContent =
    z.humidity !== null ? `${z.humidity} %` : "--.- %";
  document.getElementById("kpi-air-quality").textContent =
    z.air_quality !== null ? `${z.air_quality} ppm` : "-- ppm";

  const riskLabel = z.ai?.mold_risk_label || "SAFE";
  const riskBadge = document.getElementById("ai-risk-badge");
  riskBadge.textContent = riskLabel;
  riskBadge.className = `badge badge-${riskLabel.toLowerCase()}`;

  document.getElementById("ai-ssl").textContent =
    z.ai?.ssl_days !== null ? `${z.ai.ssl_days} ngày` : "-- ngày";
  document.getElementById("ai-emc").textContent =
    z.ai?.emc !== null ? `${z.ai.emc} %` : "-- %";
  document.getElementById("ai-ah").textContent =
    z.ai?.ah_in !== null ? `${z.ai.ah_in} / ${z.ai.ah_out ?? "--"} g/m³` : "-- / -- g/m³";
  document.getElementById("ai-reason").textContent =
    z.ai?.reason || "Chờ dữ liệu đánh giá từ mô hình AI...";

  const fanText = document.getElementById("fan-state-text");
  fanText.textContent = z.fan_status ? "ĐANG BẬT" : "ĐANG TẮT";
  fanText.style.color = z.fan_status ? "#16a34a" : "#475569";

  const mode = z.control?.mode || "AUTO";
  const modeBadge = document.getElementById("control-mode-badge");
  modeBadge.textContent = mode === "MANUAL" ? "MANUAL (THỦ CÔNG)" : "AUTO (AI)";
  modeBadge.className = `badge ${mode === "MANUAL" ? "badge-warning" : "badge-safe"}`;

  const countdown = document.getElementById("manual-countdown");
  countdown.textContent =
    mode === "MANUAL" && z.control.remaining_s > 0
      ? `Khóa tự động AI còn ${z.control.remaining_s}s`
      : "";
}

function renderOtaStatus(ota) {
  if (!ota) return;
  const label = document.getElementById("ota-status-label");
  const pctLabel = document.getElementById("ota-percent-label");
  const bar = document.getElementById("ota-progress-bar");
  const btn = document.getElementById("btn-ota-start");

  btn.disabled = !!ota.is_busy;
  if (!ota.is_busy) {
    if (ota.last_result === "completed") {
      const target = ota.last_target_node_id || "";
      const chunks = ota.last_total_chunks || 0;
      label.textContent = `Hoàn thành nạp OTA cho ${target} (${chunks}/${chunks} gói — ${ota.last_message || "Thành công"})`;
      label.style.color = "#15803d";
      pctLabel.textContent = "100%";
      bar.style.width = "100%";
      bar.style.background = "#16a34a";
    } else if (ota.last_result === "failed") {
      const target = ota.last_target_node_id || "";
      label.textContent = `Nạp OTA cho ${target} thất bại (${ota.last_message || "Lỗi truyền"})`;
      label.style.color = "#b91c1c";
      pctLabel.textContent = "0%";
      bar.style.width = "0%";
      bar.style.background = "#dc2626";
    } else {
      label.textContent = "Trạng thái: Sẵn sàng (IDLE)";
      label.style.color = "";
      pctLabel.textContent = "0%";
      bar.style.width = "0%";
      bar.style.background = "";
    }
    return;
  }

  label.style.color = "";
  bar.style.background = "";
  label.textContent = `Đang nạp cho ${ota.target_node_id} (${ota.state} — gói ${ota.current_chunk}/${ota.total_chunks})`;
  pctLabel.textContent = `${ota.percent}%`;
  bar.style.width = `${ota.percent}%`;
}

function renderCommandLogs() {
  const tbody = document.getElementById("command-log-body");
  tbody.innerHTML = state.commandLogs
    .map(
      (item) => `
      <tr>
        <td>${item.time}</td>
        <td><strong>${item.node_id}</strong></td>
        <td><code>${item.action}</code></td>
        <td>${item.detail}</td>
        <td>${item.source}</td>
        <td><strong>${item.status}</strong></td>
      </tr>
    `
    )
    .join("");
}

function renderGatewayStatus(gw) {
  if (!gw) return;
  document.getElementById("gw-serial").textContent = `Serial: ${gw.serial_connected ? "ONLINE" : "DISCONNECTED"}`;
  document.getElementById("gw-cloud").textContent = `CoreIoT: ${gw.cloud_connected ? "CONNECTED" : "OFFLINE"}`;
}

function selectZone(nodeId) {
  state.selectedNodeId = nodeId;
  renderZoneStrip();
  renderFocusedZone();
  loadChartHistory(nodeId);
}

async function sendFanControl(enabled) {
  const feedback = document.getElementById("fan-feedback");
  if (!state.selectedNodeId) {
    feedback.textContent = "Chưa có kho nào hoạt động để điều khiển.";
    feedback.style.color = "#b45309";
    return;
  }
  const duration_s = parseInt(document.getElementById("hold-duration").value, 10) || 120;
  try {
    const res = await fetch("/api/fan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: state.selectedNodeId, enabled, duration_s }),
    });
    const data = await res.json();
    feedback.textContent = data.message || "";
    feedback.style.color = data.ok ? "#15803d" : "#b91c1c";
  } catch (err) {
    feedback.textContent = "Lỗi kết nối tới Local Server";
  }
}

async function releaseAutoMode() {
  const feedback = document.getElementById("fan-feedback");
  if (!state.selectedNodeId) {
    feedback.textContent = "Chưa có kho nào hoạt động.";
    feedback.style.color = "#b45309";
    return;
  }
  const res = await fetch("/api/fan/auto", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node_id: state.selectedNodeId }),
  });
  const data = await res.json();
  feedback.textContent = data.message || "";
  feedback.style.color = "#1d4ed8";
}

async function applySimulation(enabled) {
  const feedback = document.getElementById("fan-feedback");
  if (!state.selectedNodeId) {
    feedback.textContent = "Chưa có kho nào để chạy giả lập (bật DEBUG_MODE=True để tạo kho mẫu).";
    feedback.style.color = "#b45309";
    return;
  }
  const overrides = {
    temperature: parseFloat(document.getElementById("sim-temp").value),
    humidity: parseFloat(document.getElementById("sim-hum").value),
    temperature_object: parseFloat(document.getElementById("sim-grain-temp").value),
    air_quality: parseFloat(document.getElementById("sim-air").value),
  };
  await fetch("/api/simulation", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ node_id: state.selectedNodeId, enabled, overrides }),
  });
}

async function uploadAndStartOTA() {
  const targetNodeId = document.getElementById("ota-node-select").value;
  const fileInput = document.getElementById("ota-file-input");
  const label = document.getElementById("ota-status-label");

  if (!fileInput.files || fileInput.files.length === 0) {
    label.textContent = "Vui lòng chọn file firmware (.bin) trước khi nạp!";
    return;
  }

  const formData = new FormData();
  formData.append("target_node_id", targetNodeId);
  formData.append("firmware_file", fileInput.files[0]);

  const res = await fetch("/api/ota/upload", {
    method: "POST",
    body: formData,
  });
  const data = await res.json();
  label.textContent = data.message || "";
}

async function registerWarehouseNode() {
  const input = document.getElementById("new-node-id");
  const feedback = document.getElementById("register-node-feedback");
  const nodeId = (input.value || "").trim();
  if (!nodeId) {
    feedback.textContent = "Nhập mã node (VD: grain-02)";
    feedback.style.color = "#b45309";
    return;
  }
  try {
    const res = await fetch("/api/nodes/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId }),
    });
    const data = await res.json();
    feedback.textContent = data.message || "";
    feedback.style.color = data.ok ? "#15803d" : "#b91c1c";
    if (data.ok) {
      input.value = "";
      if (data.zone) {
        upsertZone(data.zone);
        syncOtaNodeDropdown();
        selectZone(data.zone.node_id);
      }
    }
  } catch (err) {
    feedback.textContent = "Lỗi kết nối Local Server";
    feedback.style.color = "#b91c1c";
  }
}

async function toggleSelectedZoneVisibility(visible) {
  if (!state.selectedNodeId) return;
  await toggleZoneVisibility(state.selectedNodeId, visible);
}

async function toggleZoneVisibility(nodeId, visible) {
  const feedback = document.getElementById("register-node-feedback");
  try {
    const res = await fetch("/api/nodes/visibility", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId, visible: Boolean(visible) }),
    });
    const data = await res.json();
    feedback.textContent = data.message || "";
    feedback.style.color = data.ok ? "#15803d" : "#b91c1c";
    if (data.ok && data.zone) {
      upsertZone(data.zone);
      if (visible) {
        selectZone(nodeId);
      } else {
        renderZoneStrip();
        renderFocusedZone();
        if (state.selectedNodeId) loadChartHistory(state.selectedNodeId);
      }
    }
  } catch (err) {
    feedback.textContent = "Lỗi kết nối Local Server";
    feedback.style.color = "#b91c1c";
  }
}

async function removeSelectedZone() {
  const feedback = document.getElementById("register-node-feedback");
  const nodeId = state.selectedNodeId;
  if (!nodeId) {
    feedback.textContent = "Vui lòng chọn một kho để xóa.";
    feedback.style.color = "#b45309";
    return;
  }
  await removeZoneById(nodeId);
}

async function removeZoneById(nodeId) {
  const feedback = document.getElementById("register-node-feedback");
  try {
    const res = await fetch("/api/nodes/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ node_id: nodeId }),
    });
    const data = await res.json();
    feedback.textContent = data.message || "";
    feedback.style.color = data.ok ? "#15803d" : "#b91c1c";
    if (data.ok) {
      removeZoneLocal(nodeId);
    }
  } catch (err) {
    feedback.textContent = "Lỗi kết nối Local Server";
    feedback.style.color = "#b91c1c";
  }
}

function removeZoneLocal(nodeId) {
  delete state.zones[nodeId];
  state.zoneOrder = state.zoneOrder.filter((id) => id !== nodeId);
  if (state.selectedNodeId === nodeId) {
    const nextVisible = state.zoneOrder.find((id) => state.zones[id]?.visible !== false);
    state.selectedNodeId = nextVisible || null;
  }
  syncOtaNodeDropdown();
  renderZoneStrip();
  renderFocusedZone();
  if (state.selectedNodeId) {
    loadChartHistory(state.selectedNodeId);
  } else if (state.chart) {
    state.chart.data.labels = [];
    state.chart.data.datasets.forEach((ds) => (ds.data = []));
    state.chart.update();
  }
}

function connectWebSocket() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${window.location.host}/ws`);
  const wsBadge = document.getElementById("gw-ws");

  ws.onopen = () => {
    wsBadge.textContent = "Live WS: Đã kết nối";
  };

  ws.onclose = () => {
    wsBadge.textContent = "Live WS: Mất kết nối, đang thử lại...";
    setTimeout(connectWebSocket, 2000);
  };

  ws.onmessage = (evt) => {
    const msg = JSON.parse(evt.data);
    if (msg.event === "snapshot") {
      const snap = msg.data;
      state.outdoor = snap.outdoor;
      state.commandLogs = snap.command_logs || [];
      (snap.zones || []).forEach(upsertZone);
      syncOtaNodeDropdown();
      renderGatewayStatus(snap.gateway);
      renderOutdoor();
      renderZoneStrip();
      renderFocusedZone();
      renderOtaStatus(snap.ota);
      renderCommandLogs();
      loadChartHistory(state.selectedNodeId);
    } else if (msg.event === "telemetry_updated" || msg.event === "node_status_updated") {
      if (msg.data.type === "outdoor") {
        state.outdoor = msg.data.outdoor;
        renderOutdoor();
      } else if (msg.data.type === "zone") {
        const prevSelected = state.selectedNodeId;
        const isNew = !state.zones[msg.data.zone.node_id];
        upsertZone(msg.data.zone);
        if (isNew) syncOtaNodeDropdown();
        renderZoneStrip();
        if (msg.data.zone.node_id === state.selectedNodeId || prevSelected !== state.selectedNodeId) {
          renderFocusedZone();
          if (state.selectedNodeId) loadChartHistory(state.selectedNodeId);
        }
      }
    } else if (msg.event === "ai_updated") {
      upsertZone(msg.data);
      renderZoneStrip();
      if (msg.data.node_id === state.selectedNodeId) {
        renderFocusedZone();
      }
    } else if (msg.event === "modes_updated") {
      (msg.data || []).forEach((m) => {
        if (state.zones[m.node_id]) {
          state.zones[m.node_id].control = { mode: m.mode, remaining_s: m.remaining_s };
        }
      });
      renderZoneStrip();
      renderFocusedZone();
    } else if (msg.event === "zone_removed") {
      if (msg.data?.node_id) {
        removeZoneLocal(msg.data.node_id);
      }
    } else if (msg.event === "ota_progress") {
      renderOtaStatus(msg.data);
    } else if (msg.event === "command_log") {
      const idx = state.commandLogs.findIndex(
        (x) => x.command_id && x.command_id === msg.data.command_id
      );
      if (idx >= 0) {
        state.commandLogs[idx] = msg.data;
      } else {
        state.commandLogs.unshift(msg.data);
      }
      renderCommandLogs();
    } else if (msg.event === "gateway_status") {
      renderGatewayStatus(msg.data);
    }
  };
}

window.addEventListener("DOMContentLoaded", () => {
  initChart();
  connectWebSocket();
});