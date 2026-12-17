/* BeforeSiren Live 20 Hz Sensor Charts & Severity Gauge (Canvas) */

window.BeforeSirenCharts = (function () {
  function setupCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(200, Math.floor(rect.width || canvas.width));
    const h = Math.max(80, Math.floor(rect.height || canvas.height));
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }

  function drawGrid(ctx, w, h, zeroY) {
    ctx.strokeStyle = "rgba(148, 163, 184, 0.12)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i++) {
      const y = (h * i) / 4;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
    if (zeroY !== null) {
      ctx.strokeStyle = "rgba(148, 163, 184, 0.24)";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(0, zeroY);
      ctx.lineTo(w, zeroY);
      ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  function drawLine(ctx, samples, accessor, w, h, minV, maxV, color, width) {
    if (!samples || samples.length < 2) return;
    ctx.strokeStyle = color;
    ctx.lineWidth = width || 2;
    ctx.beginPath();
    const span = Math.max(1e-5, maxV - minV);
    samples.forEach((s, idx) => {
      const x = (idx / (samples.length - 1)) * w;
      const val = Math.max(minV, Math.min(maxV, accessor(s)));
      const y = h - ((val - minV) / span) * (h - 14) - 7;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  function drawAccelChart(canvas, samples) {
    if (!canvas || !samples || samples.length === 0) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);

    // Dynamic scale so crashes up to 10g fit without clipping normal 1g ripples
    let peak = 3.0;
    for (const s of samples) {
      peak = Math.max(peak, Math.abs(s.ax), Math.abs(s.ay), Math.abs(s.az));
    }
    const maxG = Math.min(14.0, Math.ceil(peak * 1.15));
    const minG = -maxG;
    const zeroY = h - ((0 - minG) / (maxG - minG)) * (h - 14) - 7;

    drawGrid(ctx, w, h, zeroY);
    drawLine(ctx, samples, (s) => s.ax, w, h, minG, maxG, "#38BDF8", 1.8);
    drawLine(ctx, samples, (s) => s.ay, w, h, minG, maxG, "#F59E0B", 1.8);
    drawLine(ctx, samples, (s) => s.az, w, h, minG, maxG, "#D62839", 2.1);

    // Compact legend top-left
    ctx.font = '600 11px "JetBrains Mono", monospace';
    const items = [
      ["ax", "#38BDF8"],
      ["ay", "#F59E0B"],
      ["az", "#D62839"],
    ];
    let lx = 8;
    for (const [lbl, col] of items) {
      ctx.fillStyle = col;
      ctx.fillText(lbl, lx, 14);
      lx += 26;
    }
    ctx.fillStyle = "#94A3B8";
    ctx.fillText(`±${maxG.toFixed(0)}g`, w - 42, 14);
  }

  function drawGyroSpeedChart(canvas, samples) {
    if (!canvas || !samples || samples.length === 0) return;
    const { ctx, w, h } = setupCanvas(canvas);
    ctx.clearRect(0, 0, w, h);
    drawGrid(ctx, w, h, null);

    let maxGyro = 180;
    for (const s of samples) {
      const gm = Math.hypot(s.gx, s.gy, s.gz);
      if (gm > maxGyro) maxGyro = gm;
    }
    maxGyro = Math.ceil(maxGyro / 50) * 50;

    drawLine(
      ctx,
      samples,
      (s) => Math.hypot(s.gx, s.gy, s.gz),
      w,
      h,
      0,
      maxGyro,
      "#A855F7",
      1.8
    );
    drawLine(ctx, samples, (s) => s.speed_kmh, w, h, 0, 120, "#10B981", 2.2);

    ctx.font = '600 11px "JetBrains Mono", monospace';
    ctx.fillStyle = "#10B981";
    ctx.fillText("Speed(km/h)", 8, 14);
    ctx.fillStyle = "#C084FC";
    ctx.fillText(`|ω|(°/s)`, 104, 14);
  }

  function drawSeverityGauge(canvas, score) {
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    const w = 140;
    const h = 105;
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const cx = w / 2;
    const cy = 76;
    const r = 52;
    const startAngle = Math.PI * 0.85;
    const endAngle = Math.PI * 2.15;
    const frac = Math.max(0, Math.min(1, (score || 0) / 100));
    const valAngle = startAngle + frac * (endAngle - startAngle);

    ctx.lineCap = "round";
    ctx.lineWidth = 12;
    ctx.strokeStyle = "rgba(148, 163, 184, 0.18)";
    ctx.beginPath();
    ctx.arc(cx, cy, r, startAngle, endAngle);
    ctx.stroke();

    let color = "#10B981";
    if (score >= 70) color = "#D62839";
    else if (score >= 38) color = "#F59E0B";

    ctx.strokeStyle = color;
    ctx.shadowColor = color;
    ctx.shadowBlur = score >= 38 ? 10 : 0;
    ctx.beginPath();
    ctx.arc(cx, cy, r, startAngle, valAngle);
    ctx.stroke();
    ctx.shadowBlur = 0;
  }

  return {
    drawAccelChart,
    drawGyroSpeedChart,
    drawSeverityGauge,
  };
})();
