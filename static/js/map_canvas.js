/* BeforeSiren Corridor & LoRa Mesh Map Renderer (HTML5 Canvas) */

window.BeforeSirenMap = (function () {
  const WORLD_X_MIN = 0.0;
  const WORLD_X_MAX = 10.5;
  const WORLD_Y_MIN = 0.1;
  const WORLD_Y_MAX = 6.6;

  // Persistent animated packet flights interpolated smoothly via rAF
  const activeAnimations = [];
  let latestState = null;

  function pushFlights(flights) {
    if (!flights || !flights.length) return;
    const now = performance.now();
    for (const f of flights) {
      activeAnimations.push({
        from_xy: f.from_xy,
        to_xy: f.to_xy,
        is_ack: f.is_ack,
        rssi: f.rssi_dbm,
        start: now,
        duration: 950,
      });
    }
    if (activeAnimations.length > 24) {
      activeAnimations.splice(0, activeAnimations.length - 24);
    }
  }

  function setState(state) {
    latestState = state;
    if (state && state.network && state.network.recent_flights) {
      pushFlights(state.network.recent_flights);
    }
  }

  function render(canvas) {
    if (!canvas || !latestState) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(360, Math.floor(rect.width || canvas.width));
    const h = Math.max(260, Math.floor(rect.height || canvas.height));
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const padX = 34;
    const padY = 26;
    const drawW = w - padX * 2;
    const drawH = h - padY * 2;

    const toPx = (xKm, yKm) => {
      const px = padX + ((xKm - WORLD_X_MIN) / (WORLD_X_MAX - WORLD_X_MIN)) * drawW;
      const py = padY + ((yKm - WORLD_Y_MIN) / (WORLD_Y_MAX - WORLD_Y_MIN)) * drawH;
      return [px, py];
    };
    const scaleKmToPx = (km) => (km / (WORLD_X_MAX - WORLD_X_MIN)) * drawW;

    const now = performance.now();
    const net = latestState.network;
    const disp = latestState.dispatch;
    const sm = latestState.state_machine;

    // 1. Night background & subtle tactical grid
    ctx.fillStyle = "#061121";
    ctx.fillRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(148, 163, 184, 0.06)";
    ctx.lineWidth = 1;
    for (let gx = 1; gx <= 10; gx++) {
      const [px] = toPx(gx, 0);
      ctx.beginPath();
      ctx.moveTo(px, 0);
      ctx.lineTo(px, h);
      ctx.stroke();
    }
    for (let gy = 1; gy <= 6; gy++) {
      const [, py] = toPx(0, gy);
      ctx.beginPath();
      ctx.moveTo(0, py);
      ctx.lineTo(w, py);
      ctx.stroke();
    }

    // 2. Dead-zone forest shading (between x ~ 2.7 km and x ~ 7.1 km)
    const [dzLeft] = toPx(2.65, 0);
    const [dzRight] = toPx(7.15, 0);
    const dzGrad = ctx.createLinearGradient(dzLeft, 0, dzRight, 0);
    dzGrad.addColorStop(0, "rgba(214, 40, 57, 0.03)");
    dzGrad.addColorStop(0.2, "rgba(214, 40, 57, 0.13)");
    dzGrad.addColorStop(0.8, "rgba(214, 40, 57, 0.13)");
    dzGrad.addColorStop(1, "rgba(214, 40, 57, 0.03)");
    ctx.fillStyle = dzGrad;
    ctx.fillRect(dzLeft, 0, dzRight - dzLeft, h);

    // Dead-zone vertical boundary lines & label
    ctx.strokeStyle = "rgba(214, 40, 57, 0.42)";
    ctx.setLineDash([6, 5]);
    ctx.beginPath();
    ctx.moveTo(dzLeft, 10);
    ctx.lineTo(dzLeft, h - 10);
    ctx.moveTo(dzRight, 10);
    ctx.lineTo(dzRight, h - 10);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = "rgba(252, 165, 165, 0.9)";
    ctx.font = '700 12px "JetBrains Mono", monospace';
    ctx.textAlign = "center";
    ctx.fillText("NO CELLULAR SIGNAL · FOREST DEAD ZONE (4.6 km)", (dzLeft + dzRight) / 2, 22);
    ctx.textAlign = "left";

    // 3. Regional secondary roads (from Dijkstra road graph)
    if (disp && disp.road_graph) {
      const nodes = disp.road_graph.nodes;
      ctx.strokeStyle = "rgba(100, 116, 139, 0.35)";
      ctx.lineWidth = 4;
      ctx.lineCap = "round";
      for (const [a, b] of disp.road_graph.edges) {
        if (!nodes[a] || !nodes[b]) continue;
        const [ax, ay] = toPx(nodes[a].x_km, nodes[a].y_km);
        const [bx, by] = toPx(nodes[b].x_km, nodes[b].y_km);
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(bx, by);
        ctx.stroke();
      }
    }

    // 4. Main 10 km highway corridor
    if (net && net.waypoints && net.waypoints.length >= 2) {
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.strokeStyle = "#1E293B";
      ctx.lineWidth = 14;
      ctx.beginPath();
      net.waypoints.forEach((wp, idx) => {
        const [px, py] = toPx(wp[1], wp[2]);
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.stroke();

      // Center dashed lane marking
      ctx.strokeStyle = "rgba(248, 250, 252, 0.35)";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([8, 8]);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // 5. Active Dijkstra ambulance route highlight
    if (disp && disp.ambulance && disp.ambulance.route && disp.ambulance.route.length >= 2) {
      ctx.strokeStyle = disp.ambulance.recalled ? "#94A3B8" : "#10B981";
      ctx.lineWidth = 4.5;
      ctx.shadowColor = disp.ambulance.recalled ? "transparent" : "rgba(16, 185, 129, 0.65)";
      ctx.shadowBlur = 10;
      ctx.beginPath();
      disp.ambulance.route.forEach((pt, i) => {
        const [px, py] = toPx(pt[0], pt[1]);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.stroke();
      ctx.shadowBlur = 0;
    }

    // 6. LoRa Range Rings (Relays + Gateway)
    if (net) {
      const drawRing = (xKm, yKm, rangeKm, color) => {
        const [cx, cy] = toPx(xKm, yKm);
        const rPx = scaleKmToPx(rangeKm);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.2;
        ctx.setLineDash([4, 5]);
        ctx.beginPath();
        ctx.arc(cx, cy, rPx, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      };

      for (const r of net.relays) {
        if (r.online) drawRing(r.x_km, r.y_km, r.range_km, "rgba(245, 158, 11, 0.28)");
      }
      if (net.gateway) {
        drawRing(net.gateway.x_km, net.gateway.y_km, net.gateway.range_km, "rgba(16, 185, 129, 0.30)");
      }

      // Subject vehicle LoRa pulsing ring when transmitting
      if (net.subject && net.subject.crashed && (sm.state === "SENT" || sm.state === "RELAYED")) {
        const [sx, sy] = toPx(net.subject.x_km, net.subject.y_km);
        const maxR = scaleKmToPx(net.subject.range_km);
        const phase = ((now % 1600) / 1600);
        const pulseR = maxR * (0.2 + 0.8 * phase);
        ctx.strokeStyle = `rgba(214, 40, 57, ${0.75 * (1 - phase)})`;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.arc(sx, sy, pulseR, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // 7. Hospital Nodes
    if (disp && disp.road_graph) {
      const statusMap = {};
      for (const h of disp.hospitals || []) {
        statusMap[h.node] = h;
      }
      const hospNodes = ["HOSP_1", "HOSP_2", "HOSP_3", "HOSP_4"];
      for (const hn of hospNodes) {
        const info = disp.road_graph.nodes[hn];
        if (!info) continue;
        const [hx, hy] = toPx(info.x_km, info.y_km);
        const hState = statusMap[hn];
        let fill = "#334155";
        let stroke = "#94A3B8";
        if (hState) {
          if (hState.status === "ACCEPTED") { fill = "#10B981"; stroke = "#6EE7B7"; }
          else if (hState.status === "REQUESTED") { fill = "#F59E0B"; stroke = "#FDE68A"; }
          else if (hState.status === "DECLINED" || hState.status === "TIMEOUT") { fill = "#7F1D1D"; stroke = "#FCA5A5"; }
        }
        ctx.fillStyle = fill;
        ctx.strokeStyle = stroke;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.roundRect(hx - 9, hy - 9, 18, 18, 4);
        ctx.fill();
        ctx.stroke();

        // Cross icon
        ctx.fillStyle = "#FFFFFF";
        ctx.fillRect(hx - 1.5, hy - 5, 3, 10);
        ctx.fillRect(hx - 5, hy - 1.5, 10, 3);

        ctx.font = '600 12px "Inter", sans-serif';
        ctx.fillStyle = "#E2E8F0";
        ctx.textAlign = info.x_km > 8.8 ? "right" : "center";
        const yOff = hn === "HOSP_4" ? -14 : 22;
        const xOff = info.x_km > 8.8 ? 8 : 0;
        ctx.fillText(info.label, hx + xOff, hy + yOff);
      }
      ctx.textAlign = "left";
    }

    // 8. Roadside Relays & Gateway
    if (net) {
      for (const r of net.relays) {
        const [rx, ry] = toPx(r.x_km, r.y_km);
        ctx.fillStyle = r.online ? "#F59E0B" : "#475569";
        ctx.strokeStyle = "#0F172A";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(rx, ry, 7, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        ctx.font = '600 11px "JetBrains Mono", monospace';
        ctx.fillStyle = r.online ? "#FCD34D" : "#64748B";
        ctx.textAlign = "center";
        ctx.fillText(r.node_id, rx, ry + 19);
      }

      if (net.gateway) {
        const g = net.gateway;
        const [gx, gy] = toPx(g.x_km, g.y_km);
        ctx.fillStyle = "#10B981";
        ctx.strokeStyle = "#A7F3D0";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(gx, gy - 10);
        ctx.lineTo(gx + 9, gy + 7);
        ctx.lineTo(gx - 9, gy + 7);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        ctx.font = '700 12px "JetBrains Mono", monospace';
        ctx.fillStyle = "#6EE7B7";
        ctx.textAlign = "center";
        ctx.fillText("GW-112", gx, gy - 14);
      }
      ctx.textAlign = "left";

      // 9. Passing Traffic Vehicles
      let carryLabelsShown = 0;
      for (const v of net.vehicles) {
        const [vx, vy] = toPx(v.x_km, v.y_km);
        const carrying = v.carrying_msg_ids && v.carrying_msg_ids.length > 0;
        if (v.equipped) {
          ctx.fillStyle = carrying ? "#F59E0B" : "#38BDF8";
          ctx.strokeStyle = carrying ? "#FEF3C7" : "#BAE6FD";
          ctx.lineWidth = carrying ? 2.2 : 1.4;
        } else {
          ctx.fillStyle = "#64748B";
          ctx.strokeStyle = "#1E293B";
          ctx.lineWidth = 1;
        }
        ctx.beginPath();
        ctx.roundRect(vx - 7, vy - 4.5, 14, 9, 3);
        ctx.fill();
        ctx.stroke();

        // Limit overlapping carrier labels near crash site
        const nearCrash = net.subject && Math.abs(v.s_m - net.subject.s_m) < 750;
        if (carrying && !nearCrash && carryLabelsShown < 2) {
          carryLabelsShown++;
          ctx.font = '700 11px "JetBrains Mono", monospace';
          ctx.fillStyle = "#FCD34D";
          ctx.textAlign = "center";
          const yTag = v.direction >= 0 ? -13 : 19;
          ctx.fillText(`CARRY: ${v.label}`, vx, vy + yTag);
          ctx.textAlign = "left";
        }
      }

      // 10. Subject Vehicle
      if (net.subject) {
        const s = net.subject;
        const [sx, sy] = toPx(s.x_km, s.y_km);
        const isAlert = sm.state !== "IDLE" && sm.state !== "CANCELLED";
        if (isAlert) {
          ctx.fillStyle = "rgba(214, 40, 57, 0.25)";
          ctx.beginPath();
          ctx.arc(sx, sy, 16 + 3 * Math.sin(now / 150), 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.fillStyle = s.crashed ? "#D62839" : "#22D3EE";
        ctx.strokeStyle = "#FFFFFF";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.roundRect(sx - 9, sy - 5.5, 18, 11, 3);
        ctx.fill();
        ctx.stroke();

        ctx.font = '700 12px "JetBrains Mono", monospace';
        ctx.fillStyle = s.crashed ? "#FCA5A5" : "#E0F2FE";
        ctx.textAlign = "center";
        ctx.fillText(s.crashed ? "CRASH SITE" : "TN18-4092", sx, sy + 20);
        ctx.textAlign = "left";
      }
    }

    // 11. Animated LoRa Packet Hops & ACKs
    for (let i = activeAnimations.length - 1; i >= 0; i--) {
      const anim = activeAnimations[i];
      const p = (now - anim.start) / anim.duration;
      if (p >= 1) {
        activeAnimations.splice(i, 1);
        continue;
      }
      const [fx, fy] = toPx(anim.from_xy[0], anim.from_xy[1]);
      const [tx, ty] = toPx(anim.to_xy[0], anim.to_xy[1]);
      const cx = fx + (tx - fx) * p;
      const cy = fy + (ty - fy) * p;

      ctx.strokeStyle = anim.is_ack ? "rgba(16, 185, 129, 0.75)" : "rgba(245, 158, 11, 0.85)";
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(fx, fy);
      ctx.lineTo(tx, ty);
      ctx.stroke();

      ctx.fillStyle = anim.is_ack ? "#10B981" : "#FBBF24";
      ctx.shadowColor = ctx.fillStyle;
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
    }

    // 12. Dispatched Ambulance
    if (disp && disp.ambulance && disp.ambulance.active && disp.ambulance.xy) {
      const [ax, ay] = toPx(disp.ambulance.xy[0], disp.ambulance.xy[1]);
      const flash = Math.floor(now / 180) % 2 === 0;
      ctx.fillStyle = flash ? "rgba(16, 185, 129, 0.35)" : "rgba(214, 40, 57, 0.35)";
      ctx.beginPath();
      ctx.arc(ax, ay, 14, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#10B981";
      ctx.strokeStyle = "#FFFFFF";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.roundRect(ax - 9, ay - 6, 18, 12, 3);
      ctx.fill();
      ctx.stroke();

      ctx.font = '700 11px "JetBrains Mono", monospace';
      ctx.fillStyle = "#6EE7B7";
      ctx.textAlign = "center";
      ctx.fillText("AMB-108", ax, ay - 12);
      ctx.textAlign = "left";
    }
  }

  return {
    setState,
    render,
  };
})();
