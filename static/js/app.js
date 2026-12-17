/* BeforeSiren Control Room Frontend Controller */

(function () {
  const el = (id) => document.getElementById(id);

  const accelCanvas = el("accelChart");
  const gyroSpeedCanvas = el("gyroSpeedChart");
  const gaugeCanvas = el("severityGauge");
  const mapCanvas = el("mapCanvas");

  let latestState = null;
  let ws = null;
  let reconnectTimer = null;

  function fmtSimTime(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  async function postJson(url, body) {
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : "{}",
      });
      if (!res.ok) return null;
      const data = await res.json();
      if (data && data.state) {
        applyState(data.state);
      }
      return data;
    } catch (e) {
      console.error("API call failed:", url, e);
      return null;
    }
  }

  function applyState(state) {
    latestState = state;
    if (!state) return;

    const sm = state.state_machine || {};
    const det = state.detection || {};
    const net = state.network || {};
    const disp = state.dispatch || {};
    const pkt = state.active_packet;
    const sec = state.security || {};
    const demo = state.demo || {};

    const badge = el("stateBadge");
    badge.textContent = sm.state || "IDLE";
    badge.className = `state-badge state-${sm.state || "IDLE"}`;
    el("simClock").textContent = `SIM T+${fmtSimTime(state.sim_t)}`;

    const timerPill = el("timerPill");
    if (sm.state === "HOLD" && sm.hold_remaining_sim_sec > 0) {
      timerPill.style.display = "inline-block";
      timerPill.textContent = `HOLD ${fmtSimTime(sm.hold_remaining_sim_sec)} (sim)`;
      timerPill.style.borderColor = "rgba(245, 158, 11, 0.55)";
      timerPill.style.color = "#FCD34D";
    } else if (sm.recall_remaining_sim_sec > 0 && sm.state !== "IDLE" && sm.state !== "CANCELLED") {
      timerPill.style.display = "inline-block";
      timerPill.textContent = `RECALL ${fmtSimTime(sm.recall_remaining_sim_sec)} (sim)`;
      timerPill.style.borderColor = "rgba(56, 189, 248, 0.5)";
      timerPill.style.color = "#7DD3FC";
    } else {
      timerPill.style.display = "none";
    }

    el("btnPause").textContent = state.paused ? "Resume" : "Pause";

    const demoBanner = el("demoBanner");
    if (demo.active) {
      demoBanner.classList.remove("hidden");
      el("demoPhase").textContent = (demo.caption && demo.caption.phase) || "DEMO MODE";
      el("demoTitle").textContent = (demo.caption && demo.caption.title) || "BeforeSiren Showcase";
      el("demoBody").textContent = (demo.caption && demo.caption.body) || "";
      const pct = Math.min(100, ((demo.elapsed || 0) / (demo.duration || 100)) * 100);
      el("demoProgressFill").style.width = `${pct.toFixed(1)}%`;
      el("demoTimerText").textContent = `${(demo.elapsed || 0).toFixed(1)} / ${demo.duration || 100}s`;
    } else {
      demoBanner.classList.add("hidden");
    }

    // Left panel: Charts, Severity, ML vs Rule
    const samples = state.sensor_samples || [];
    window.BeforeSirenCharts.drawAccelChart(accelCanvas, samples);
    window.BeforeSirenCharts.drawGyroSpeedChart(gyroSpeedCanvas, samples);

    if (samples.length > 0) {
      const last = samples[samples.length - 1];
      el("accelReadout").textContent = `az: ${last.az.toFixed(2)} g`;
      el("speedReadout").textContent = `${last.speed_kmh.toFixed(1)} km/h`;
    }

    const sev = det.severity_score || 0;
    window.BeforeSirenCharts.drawSeverityGauge(gaugeCanvas, sev);
    el("severityNum").textContent = Math.round(sev);

    const modelActive = det.model_active;
    el("mlModelTag").textContent = modelActive ? `(${state.ml_model_name})` : "(Rule Fallback)";
    el("mlClass").textContent = det.ml_class || det.predicted_class || "NORMAL";
    el("mlConf").textContent = det.ml_confidence != null ? `${Math.round(det.ml_confidence * 100)}%` : "N/A";
    el("ruleClass").textContent = det.rule_class || "NORMAL";
    el("ruleConf").textContent = det.rule_confidence != null ? `${Math.round(det.rule_confidence * 100)}%` : "--%";

    const probs = det.class_probs || {};
    const probWrap = el("probBars");
    const order = ["SEVERE", "MINOR", "POTHOLE", "HARD_BRAKING", "SPEED_BREAKER", "NORMAL"];
    probWrap.innerHTML = order
      .map((cls) => {
        const p = Math.round((probs[cls] || 0) * 100);
        const barCol = cls === "SEVERE" ? "#D62839" : cls === "MINOR" ? "#F59E0B" : "#38BDF8";
        return `
          <div class="prob-item">
            <div class="prob-top"><span>${cls}</span><span>${p}%</span></div>
            <div class="prob-track"><div class="prob-fill" style="width:${p}%;background:${barCol};"></div></div>
          </div>`;
      })
      .join("");

    window.BeforeSirenMap.setState(state);
    const subj = net.subject || {};
    el("deadZoneTag").textContent = subj.in_dead_zone
      ? `DEAD ZONE · ${Math.round(subj.s_m || 0)} m`
      : `OPEN CORRIDOR · ${Math.round(subj.s_m || 0)} m`;

    if (pkt) {
      el("packetIdBadge").textContent = `${pkt.msg_id} · ${pkt.ack_received ? "ACK OK" : `TX #${pkt.tx_count}`}`;
      el("packetPathText").textContent = `Path: ${(pkt.hops || []).join(" -> ") || "BOX"} (TTL ${pkt.ttl})`;
    } else {
      el("packetIdBadge").textContent = "No Active Alert";
      el("packetPathText").textContent = "Path: Waiting for LoRa packet...";
    }

    if (sec.last_alert && sec.rejected_count > 0) {
      el("securityStatusText").style.color = "#FCA5A5";
      el("securityStatusText").textContent = `${sec.last_alert.forged_msg} (${sec.rejected_count} blocked)`;
    } else {
      el("securityStatusText").style.color = "#6EE7B7";
      el("securityStatusText").textContent = `HMAC-SHA256 & anti-replay guard armed (${sec.rejected_count || 0} blocked)`;
    }

    const hospWrap = el("hospitalsList");
    const hospitals = disp.hospitals || [];
    if (hospitals.length === 0) {
      hospWrap.innerHTML = `<div class="hospital-card"><div style="color:var(--text-muted);font-size:15px;">Awaiting verified gateway alert to rank hospitals via Dijkstra...</div></div>`;
    } else {
      hospWrap.innerHTML = hospitals
        .map((h, idx) => {
          const btns =
            h.status === "REQUESTED"
              ? `<div class="hosp-actions">
                   <button class="btn-green" onclick="window.__bsHospitalDecide('${h.hospital_id}', 'ACCEPT')">Accept</button>
                   <button class="btn-amber" onclick="window.__bsHospitalDecide('${h.hospital_id}', 'DECLINE')">Decline</button>
                 </div>`
              : "";
          const reasonHtml = h.reason
            ? `<div style="font-size:14px;color:var(--text-muted);">${h.reason}</div>`
            : "";
          return `
            <div class="hospital-card status-${h.status}">
              <div class="hosp-head">
                <span class="hosp-name">#${idx + 1} ${h.name}</span>
                <span class="hosp-badge hosp-${h.status}">${h.status}</span>
              </div>
              <div class="hosp-meta mono">
                <span>${h.trauma_label}</span>
                <span>${h.distance_km} km</span>
                <span>ETA ${h.eta_min}m</span>
                <span>Beds: ${h.beds_available}</span>
              </div>
              ${reasonHtml}
              ${btns}
            </div>`;
        })
        .join("");
    }

    const tlWrap = el("timelineBox");
    const timeline = state.timeline || [];
    tlWrap.innerHTML = timeline
      .map(
        (ev) => `
        <div class="timeline-item lvl-${ev.level || "info"}">
          <div class="tl-top">
            <span>[${ev.category}] ${ev.title}</span>
            <span class="tl-ts">T+${fmtSimTime(ev.ts_sim)}</span>
          </div>
          <div class="tl-detail">${ev.detail}</div>
        </div>`
      )
      .join("");

    el("mCell").textContent = subj.in_dead_zone ? "0 BARS (DEAD)" : "4G OK";
    el("mCell").style.color = subj.in_dead_zone ? "#FF6B7A" : "#6EE7B7";
    el("mLora").textContent = `SF${net.spreading_factor || 10} · ${pkt ? pkt.tx_count : 0} TX`;
    el("mHops").textContent = pkt ? `${(pkt.hops || []).length} / ${pkt.ttl}` : "0 / 6";
    el("mCarrier").textContent = pkt && pkt.carried_by ? pkt.carried_by : (pkt ? "Buffering (None)" : "Standby");
    const amb = disp.ambulance || {};
    el("mEta").textContent = amb.active ? `${amb.eta_remaining_min} min` : (amb.recalled ? "Recalled" : "Standby");
    el("mBlocked").textContent = String(sec.rejected_count || 0);
  }

  window.__bsHospitalDecide = function (hospitalId, decision) {
    postJson(`/api/hospital/${hospitalId}/decide`, { decision });
  };

  function connectWebSocket() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws`;
    ws = new WebSocket(url);

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data && data.state_machine) {
          applyState(data);
        }
      } catch (e) {
        console.error("WS parse error:", e);
      }
    };

    ws.onclose = () => {
      if (reconnectTimer) clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connectWebSocket, 1500);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  function renderLoop() {
    window.BeforeSirenMap.render(mapCanvas);
    requestAnimationFrame(renderLoop);
  }

  document.querySelectorAll("[data-scenario]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sc = btn.getAttribute("data-scenario");
      postJson(`/api/scenario/${sc}`);
    });
  });

  el("btnDemo").addEventListener("click", () => postJson("/api/scenario/demo"));
  el("btnPause").addEventListener("click", () => postJson("/api/pause"));
  el("speedSelect").addEventListener("change", (e) => {
    postJson("/api/speed", { speed: parseFloat(e.target.value) });
  });
  el("sfSelect").addEventListener("change", (e) => {
    postJson("/api/sf", { sf: parseInt(e.target.value, 10) });
  });
  el("btnReplay").addEventListener("click", () => postJson("/api/replay/start"));
  el("btnExport").addEventListener("click", () => {
    window.location.href = "/api/export";
  });

  fetch("/api/state")
    .then((r) => r.json())
    .then(applyState)
    .catch(() => {});
  connectWebSocket();
  requestAnimationFrame(renderLoop);
})();
