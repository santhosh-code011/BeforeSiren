/* BeforeSiren Browser Simulation Fallback (for GitHub Pages / static hosting) */

window.BeforeSirenOfflineSim = (function () {
  const HIGHWAY_LENGTH_M = 10000.0;
  const DEAD_ZONE_START_M = 2200.0;
  const DEAD_ZONE_END_M = 6800.0;
  const DEFAULT_CRASH_S_M = 4350.0;
  const HOLD_DURATION_SIM_SEC = 600.0;
  const RECALL_WINDOW_SIM_SEC = 600.0;
  const HOLD_CLOCK_ACCEL = 50.0;
  const SCF_BEACON_INTERVAL_SEC = 3.0;
  const DEMO_DURATION_SEC = 100.0;
  const HOSPITAL_ACK_TIMEOUT_SEC = 6.0;

  const WAYPOINTS = [
    [0.0, 0.6, 4.6],
    [1200.0, 1.8, 4.2],
    [2200.0, 2.7, 3.6],
    [3500.0, 3.9, 2.8],
    [4400.0, 4.8, 2.6],
    [5600.0, 6.0, 3.1],
    [6800.0, 7.1, 3.8],
    [8500.0, 8.6, 4.3],
    [10000.0, 9.8, 4.6],
  ];

  const LORA_SENS = {
    7: -123.0,
    8: -126.0,
    9: -129.0,
    10: -132.0,
    11: -134.5,
    12: -137.0,
  };

  const ROAD_NODES = {
    H0: { x_km: 0.6, y_km: 4.6, label: "West Corridor Entry" },
    H1: { x_km: 1.8, y_km: 4.2, label: "West Relay Junction" },
    H2: { x_km: 2.7, y_km: 3.6, label: "Forest West Gate" },
    H3: { x_km: 4.8, y_km: 2.6, label: "Deep Forest Midpoint" },
    H4: { x_km: 7.1, y_km: 3.8, label: "Forest East Gate" },
    H5: { x_km: 8.6, y_km: 4.3, label: "Gateway Junction" },
    H6: { x_km: 9.8, y_km: 4.6, label: "East Corridor Exit" },
    J_PHC: { x_km: 2.9, y_km: 1.4, label: "Forest Foothill Road" },
    HOSP_1: { x_km: 2.3, y_km: 0.9, label: "Satyam Forest PHC" },
    J_NORTH: { x_km: 7.5, y_km: 1.6, label: "Tiruvallur Bypass" },
    HOSP_2: { x_km: 8.4, y_km: 1.0, label: "Tiruvallur Trauma Centre" },
    HOSP_3: { x_km: 9.5, y_km: 2.2, label: "District Medical College" },
    HOSP_4: { x_km: 5.2, y_km: 5.8, label: "Highway Ortho Emergency" },
  };

  const ROAD_EDGES = [
    ["H0", "H1", 1.25, 70.0],
    ["H1", "H2", 1.10, 65.0],
    ["H2", "H3", 2.20, 55.0],
    ["H3", "H4", 2.55, 55.0],
    ["H4", "H5", 1.60, 70.0],
    ["H5", "H6", 1.30, 75.0],
    ["H2", "J_PHC", 2.30, 45.0],
    ["H3", "J_PHC", 2.35, 45.0],
    ["J_PHC", "HOSP_1", 0.90, 40.0],
    ["H4", "J_NORTH", 2.30, 60.0],
    ["H5", "J_NORTH", 2.95, 65.0],
    ["J_NORTH", "HOSP_2", 1.20, 60.0],
    ["H5", "HOSP_3", 2.50, 65.0],
    ["J_NORTH", "HOSP_3", 2.20, 60.0],
    ["H2", "HOSP_4", 3.40, 55.0],
    ["H4", "HOSP_4", 2.85, 55.0],
  ];

  const HIGHWAY_NODE_S = {
    H0: 0.0,
    H1: 1200.0,
    H2: 2200.0,
    H3: 4400.0,
    H4: 6800.0,
    H5: 8500.0,
    H6: 10000.0,
  };

  const HOSPITALS = [
    {
      id: "HOSP-1",
      node: "HOSP_1",
      name: "Satyam Forest PHC",
      trauma_level: 3,
      trauma_label: "Level III (Basic)",
      beds_available: 1,
      icu_ready: false,
      default_response: "DECLINE",
      decline_reason: "No ICU / neurosurgeon on night duty",
      delay: 3.5,
    },
    {
      id: "HOSP-2",
      node: "HOSP_2",
      name: "Tiruvallur Trauma Centre",
      trauma_level: 1,
      trauma_label: "Level I (Full Trauma)",
      beds_available: 6,
      icu_ready: true,
      default_response: "ACCEPT",
      decline_reason: "",
      delay: 3.5,
    },
    {
      id: "HOSP-3",
      node: "HOSP_3",
      name: "District Medical College",
      trauma_level: 1,
      trauma_label: "Level I (Tertiary)",
      beds_available: 11,
      icu_ready: true,
      default_response: "ACCEPT",
      decline_reason: "",
      delay: 4.0,
    },
    {
      id: "HOSP-4",
      node: "HOSP_4",
      name: "Highway Ortho & Emergency",
      trauma_level: 2,
      trauma_label: "Level II (Ortho)",
      beds_available: 4,
      icu_ready: true,
      default_response: "TIMEOUT",
      decline_reason: "Acknowledgment timeout (30s sim)",
      delay: 4.5,
    },
  ];

  function createRng(seed) {
    let a = (seed >>> 0) || 2027;
    function next() {
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }
    function normal(mean = 0, std = 1) {
      const u1 = Math.max(1e-7, next());
      const u2 = next();
      const z = Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
      return mean + std * z;
    }
    return { next, normal, uniform: (lo, hi) => lo + (hi - lo) * next() };
  }

  function sToXy(sM) {
    const s = Math.max(0, Math.min(HIGHWAY_LENGTH_M, sM));
    for (let i = 0; i < WAYPOINTS.length - 1; i++) {
      const [s0, x0, y0] = WAYPOINTS[i];
      const [s1, x1, y1] = WAYPOINTS[i + 1];
      if (s <= s1) {
        const t = s1 === s0 ? 0 : (s - s0) / (s1 - s0);
        return [x0 + t * (x1 - x0), y0 + t * (y1 - y0)];
      }
    }
    const last = WAYPOINTS[WAYPOINTS.length - 1];
    return [last[1], last[2]];
  }

  function isInDeadZone(sM) {
    return sM >= DEAD_ZONE_START_M && sM <= DEAD_ZONE_END_M;
  }

  function forestOverlapKm(s1, s2) {
    const lo = Math.min(s1, s2);
    const hi = Math.max(s1, s2);
    return Math.max(0, Math.min(hi, DEAD_ZONE_END_M) - Math.max(lo, DEAD_ZONE_START_M)) / 1000.0;
  }

  function estimateLoraRangeKm(inForest, sf) {
    const sens = LORA_SENS[sf] ?? LORA_SENS[10];
    const budget = 14.0 + 4.3 - sens - 76.0;
    let best = 0.2;
    for (let step = 2; step < 120; step++) {
      const dKm = step * 0.08;
      let loss = 30.5 * Math.log10(Math.max(dKm * 1000.0, 100.0) / 100.0);
      if (inForest) loss += dKm * 24.0;
      if (loss <= budget) best = dKm;
      else break;
    }
    return Number(best.toFixed(2));
  }

  function computeLoraLink(xy1, s1, xy2, s2, sf, rng) {
    const distM = Math.max(15.0, Math.hypot(xy2[0] - xy1[0], xy2[1] - xy1[1]) * 1000.0);
    const pathLoss = 76.0 + 30.5 * Math.log10(Math.max(distM, 100.0) / 100.0);
    const forestLoss = forestOverlapKm(s1, s2) * 24.0;
    const fading = rng ? rng.normal(0, 3.2) : 0;
    const rssi = 14.0 + 4.3 - pathLoss - forestLoss + fading;
    const sens = LORA_SENS[sf] ?? LORA_SENS[10];
    const margin = rssi - sens;
    const p = margin < -7.0 ? 0.0 : 1.0 / (1.0 + Math.exp(-margin / 1.8));
    const delivered = rng ? rng.next() < p : margin >= 0;
    return { rssi_dbm: Number(rssi.toFixed(2)), delivered, distance_m: Number(distM.toFixed(1)) };
  }

  function dijkstra(crashSm) {
    const adj = {};
    const coords = {};
    for (const [k, v] of Object.entries(ROAD_NODES)) {
      adj[k] = [];
      coords[k] = [v.x_km, v.y_km];
    }
    for (const [a, b, d, spd] of ROAD_EDGES) {
      adj[a].push([b, d, spd]);
      adj[b].push([a, d, spd]);
    }
    const cxy = sToXy(crashSm);
    coords.CRASH = cxy;
    adj.CRASH = [];
    const ordered = Object.entries(HIGHWAY_NODE_S).sort((a, b) => a[1] - b[1]);
    let left = ordered[0][0];
    let right = ordered[ordered.length - 1][0];
    for (let i = 0; i < ordered.length - 1; i++) {
      if (ordered[i][1] <= crashSm && crashSm <= ordered[i + 1][1]) {
        left = ordered[i][0];
        right = ordered[i + 1][0];
        break;
      }
    }
    for (const hn of new Set([left, right])) {
      const [hx, hy] = coords[hn];
      const dk = Math.max(0.05, Math.hypot(cxy[0] - hx, cxy[1] - hy));
      adj.CRASH.push([hn, dk, 55.0]);
      adj[hn].push(["CRASH", dk, 55.0]);
    }

    const solveOne = (start) => {
      const bestT = { [start]: 0 };
      const bestD = { [start]: 0 };
      const parent = { [start]: null };
      const q = [[0, 0, start]];
      while (q.length > 0) {
        q.sort((x, y) => x[0] - y[0]);
        const [ct, , u] = q.shift();
        if (u === "CRASH") break;
        if (ct > (bestT[u] ?? Infinity)) continue;
        for (const [v, segKm, spd] of adj[u] || []) {
          const nt = ct + (segKm / Math.max(spd, 10)) * 60.0;
          const nd = bestD[u] + segKm;
          if (nt < (bestT[v] ?? Infinity)) {
            bestT[v] = nt;
            bestD[v] = nd;
            parent[v] = u;
            q.push([nt, nd, v]);
          }
        }
      }
      const route = [];
      let cur = "CRASH";
      while (cur) {
        route.push(coords[cur]);
        cur = parent[cur];
      }
      route.reverse();
      return {
        distance_km: Number((bestD.CRASH || 0).toFixed(2)),
        eta_min: Number((bestT.CRASH || 0).toFixed(1)),
        route_coords: route,
      };
    };

    const ranked = HOSPITALS.map((h) => {
      const sp = solveOne(h.node);
      const tPen = { 1: 0, 2: 3, 3: 7.5 }[h.trauma_level] ?? 10;
      const bPen = h.beds_available >= 4 ? 0 : h.beds_available >= 1 ? 2.5 : 100;
      const cost = sp.eta_min + 0.18 * tPen + 0.15 * bPen;
      return {
        hospital_id: h.id,
        node: h.node,
        name: h.name,
        trauma_level: h.trauma_level,
        trauma_label: h.trauma_label,
        beds_available: h.beds_available,
        distance_km: sp.distance_km,
        eta_min: sp.eta_min,
        rank_score: Number(Math.max(1, 100 - cost * 3.2).toFixed(1)),
        route_coords: sp.route_coords,
        status: "STANDBY",
        reason: "",
      };
    });
    ranked.sort((a, b) => b.rank_score - a.rank_score);
    if (ranked.length) ranked[0].status = "REQUESTED";
    return ranked;
  }

  function interpolateRoute(coords, p) {
    if (!coords.length) return [0, 0];
    if (p <= 0) return coords[0];
    if (p >= 1) return coords[coords.length - 1];
    let total = 0;
    const lens = [];
    for (let i = 0; i < coords.length - 1; i++) {
      const d = Math.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1]);
      lens.push(d);
      total += d;
    }
    const target = p * Math.max(total, 1e-6);
    let acc = 0;
    for (let i = 0; i < lens.length; i++) {
      if (acc + lens[i] >= target) {
        const t = lens[i] === 0 ? 0 : (target - acc) / lens[i];
        return [
          Number((coords[i][0] + t * (coords[i + 1][0] - coords[i][0])).toFixed(3)),
          Number((coords[i][1] + t * (coords[i + 1][1] - coords[i][1])).toFixed(3)),
        ];
      }
      acc += lens[i];
    }
    return coords[coords.length - 1];
  }

  function makeWaveform(cls, rng, tStart, speed0 = 74) {
    const n = 60;
    const dt = 0.05;
    const samples = [];
    const angle = rng.uniform(0, Math.PI * 2);
    const dir = rng.next() < 0.5 ? -1 : 1;
    for (let i = 0; i < n; i++) {
      const t = i * dt;
      let ax = rng.normal(0, 0.035);
      let ay = 0.04 * Math.sin(2 * Math.PI * 0.4 * t) + rng.normal(0, 0.04);
      let az = 1.0 + 0.04 * Math.sin(2 * Math.PI * 2.4 * t) + rng.normal(0, 0.03);
      let gx = rng.normal(0, 2.2);
      let gy = rng.normal(0, 2.2);
      let gz = rng.normal(0, 2.5);
      let spd = speed0 + rng.normal(0, 0.3);

      if (cls === "SEVERE") {
        const ti = 1.05;
        const pulse = Math.exp(-0.5 * ((t - ti) / 0.11) ** 2);
        const reb = -0.35 * Math.exp(-0.5 * ((t - (ti + 0.18)) / 0.16) ** 2);
        const env = pulse + reb;
        if (t >= ti - 0.45 && t < ti) ax -= 0.65;
        ax += 8.6 * Math.cos(angle) * env;
        ay += 8.6 * Math.sin(angle) * env;
        az += 2.6 * pulse;
        const genv = Math.exp(-0.5 * ((t - (ti + 0.05)) / 0.18) ** 2);
        gx += 280 * dir * genv;
        gy += 190 * genv;
        gz += 260 * dir * genv;
        const dec = 1 / (1 + Math.exp(-(t - (ti + 0.06)) / 0.09));
        spd = Math.max(0, speed0 * (1 - 0.92 * dec) + rng.normal(0, 0.3));
        const post = 1 / (1 + Math.exp(-(t - (ti + 0.25)) / 0.08));
        az = az * (1 - post) + 0.45 * post;
      } else if (cls === "MINOR") {
        const ti = 1.15;
        const pulse = Math.exp(-0.5 * ((t - ti) / 0.12) ** 2);
        ax += 3.1 * Math.cos(angle) * pulse;
        ay += 3.1 * Math.sin(angle) * pulse;
        az += 1.05 * pulse;
        const genv = Math.exp(-0.5 * ((t - (ti + 0.04)) / 0.16) ** 2);
        gx += 120 * genv;
        gz += 110 * dir * genv;
        const dec = 1 / (1 + Math.exp(-(t - (ti + 0.08)) / 0.18));
        spd = Math.max(5, speed0 - 15 * dec);
      } else if (cls === "POTHOLE") {
        const th = 1.3;
        const spk = Math.exp(-0.5 * ((t - th) / 0.06) ** 2);
        const reb = -0.55 * Math.exp(-0.5 * ((t - (th + 0.11)) / 0.08) ** 2);
        az += 2.5 * (spk + reb);
        ax -= 0.35 * spk;
        gy += 48 * (spk + reb);
        spd = Math.max(10, speed0 - 2.1 * Math.exp(-0.5 * ((t - (th + 0.1)) / 0.25) ** 2));
      }
      samples.push({
        t_sim: Number((tStart + t).toFixed(3)),
        ax: Number(ax.toFixed(4)),
        ay: Number(ay.toFixed(4)),
        az: Number(az.toFixed(4)),
        gx: Number(gx.toFixed(2)),
        gy: Number(gy.toFixed(2)),
        gz: Number(gz.toFixed(2)),
        speed_kmh: Number(spd.toFixed(2)),
      });
    }
    return samples;
  }

  function detectionFor(cls) {
    const map = {
      NORMAL: { score: 6, ml: "NORMAL", mConf: 0.98, rCls: "NORMAL", rConf: 0.92, p: { NORMAL: 0.98, POTHOLE: 0.01, SPEED_BREAKER: 0.01 } },
      POTHOLE: { score: 26, ml: "POTHOLE", mConf: 0.95, rCls: "POTHOLE", rConf: 0.86, p: { POTHOLE: 0.95, SPEED_BREAKER: 0.03, NORMAL: 0.02 } },
      MINOR: { score: 54, ml: "MINOR", mConf: 0.93, rCls: "MINOR", rConf: 0.82, p: { MINOR: 0.93, POTHOLE: 0.04, SEVERE: 0.03 } },
      SEVERE: { score: 92, ml: "SEVERE", mConf: 0.99, rCls: "SEVERE", rConf: 0.96, p: { SEVERE: 0.99, MINOR: 0.01 } },
      SOS: { score: 98, ml: "SEVERE", mConf: 0.99, rCls: "SEVERE", rConf: 0.96, p: { SEVERE: 0.99, MINOR: 0.01 } },
    };
    const c = map[cls] || map.NORMAL;
    return {
      severity_score: c.score,
      model_active: true,
      predicted_class: cls === "SOS" ? "SOS" : c.ml,
      ml_class: c.ml,
      ml_confidence: c.mConf,
      rule_class: c.rCls,
      rule_confidence: c.rConf,
      class_probs: {
        SEVERE: c.p.SEVERE || 0,
        MINOR: c.p.MINOR || 0,
        POTHOLE: c.p.POTHOLE || 0,
        HARD_BRAKING: 0,
        SPEED_BREAKER: c.p.SPEED_BREAKER || 0,
        NORMAL: c.p.NORMAL || 0,
      },
    };
  }

  class OfflineSimulator {
    constructor() {
      this.reset(2027);
    }

    reset(seed = 2027, scenario = "IDLE") {
      this.seed = seed;
      this.rng = createRng(seed);
      this.simT = 0;
      this.realElapsed = 0;
      this.simSpeed = 1.0;
      this.paused = false;
      this.activeScenario = scenario;
      this.sf = 10;

      this.smState = "IDLE";
      this.smHoldExp = null;
      this.smRecallExp = null;

      this.subjectSm = 2600;
      this.subjectCrashed = false;
      this.relays = [
        { node_id: "RELAY-W1", name: "West Forest Edge Relay", s_m: 1200, online: true, seen: new Set(), depths: {} },
        { node_id: "RELAY-E1", name: "East Forest Edge Relay", s_m: 7000, online: true, seen: new Set(), depths: {} },
      ];
      this.gateway = { node_id: "GW-112", name: "NH Forest Gateway Node", s_m: 8500, online: true, seen: new Set() };
      this.vehicles = [];
      const eqKinds = [
        ["truck", "TN-Truck"],
        ["bus", "SETC-Bus"],
        ["suv", "SUV-LoRa"],
        ["car", "Sedan-LoRa"],
      ];
      for (let i = 0; i < 5; i++) {
        const [kind, prefix] = eqKinds[i % eqKinds.length];
        this.vehicles.push({
          vehicle_id: `EQ-${i + 1}`,
          label: `${prefix}-${101 + i}`,
          kind,
          equipped: true,
          s_m: (i * (HIGHWAY_LENGTH_M / 5) + 800) % HIGHWAY_LENGTH_M,
          speed_mps: this.rng.uniform(15.5, 22.0),
          direction: i % 2 === 0 ? 1 : -1,
          carrying: [],
          seen: new Set(),
          depths: {},
        });
      }
      for (let j = 0; j < 6; j++) {
        this.vehicles.push({
          vehicle_id: `NORM-${j + 1}`,
          label: `Car-${201 + j}`,
          kind: "car",
          equipped: false,
          s_m: (j * (HIGHWAY_LENGTH_M / 6) + 400) % HIGHWAY_LENGTH_M,
          speed_mps: this.rng.uniform(16.0, 24.0),
          direction: j % 2 === 0 ? 1 : -1,
          carrying: [],
          seen: new Set(),
          depths: {},
        });
      }

      this.packet = null;
      this.recentFlights = [];
      this.hospitals = [];
      this.activeHospitalIdx = -1;
      this.acceptedHospital = null;
      this.hospitalWaitSec = 0;
      this.ambulance = { active: false, recalled: false, progress: 0, xy: null, route: [], eta_remaining_min: 0 };

      this.samples = makeWaveform("NORMAL", this.rng, 0, 74);
      this.pendingSamples = [];
      this.detection = detectionFor("NORMAL");
      this.timeline = [];
      this.eventSeq = 0;
      this.rejectedCount = 0;
      this.securityAlert = null;

      this.demoActive = false;
      this.demoElapsed = 0;
      this.demoStageIdx = -1;
      this.demoCaption = {};

      this.replayFrames = [];
      this.replayMode = false;
      this.replayCursor = 0;
      this.savedReplay = [];

      this._log("STATE", "info", "System Armed", "BeforeSiren node BOX-TN18-4092 online (Browser Simulation Mode · 20 Hz IMU)");
    }

    _log(category, level, title, detail) {
      this.eventSeq += 1;
      this.timeline.unshift({
        seq: this.eventSeq,
        ts_sim: Number(this.simT.toFixed(1)),
        category,
        level,
        title,
        detail,
      });
      if (this.timeline.length > 60) this.timeline.pop();
    }

    _createPacket(cls, severity, isSos = false) {
      const [x_km, y_km] = sToXy(this.subjectSm);
      const id = `BS-${Math.floor(0x100000 + this.rng.next() * 0xefffff).toString(16).toUpperCase()}`;
      return {
        msg_id: id,
        device_id: "BOX-TN18-4092",
        created_sim_t: Number(this.simT.toFixed(2)),
        last_tx_sim_t: this.simT,
        s_m: Number(this.subjectSm.toFixed(1)),
        x_km: Number(x_km.toFixed(3)),
        y_km: Number(y_km.toFixed(3)),
        event_class: cls,
        severity_score: severity,
        is_sos: isSos,
        ttl: 6,
        hops: ["BOX-TN18-4092"],
        carried_by: null,
        ack_received: false,
        tx_count: 1,
      };
    }

    triggerScenario(scRaw) {
      const sc = (scRaw || "").toLowerCase().trim();
      if (sc === "reset") {
        this.reset(2027, "IDLE");
        return this.getState();
      }
      if (sc === "cancel") {
        if (this.smState === "HOLD") {
          this.smState = "CANCELLED";
          this.smHoldExp = null;
          this._log("STATE", "warning", "Alert Cancelled / Recalled", "Minor-jolt alert cancelled during 10-min hold window");
        } else if (this.smState !== "IDLE" && this.smState !== "CANCELLED" && this.smRecallExp && this.simT <= this.smRecallExp) {
          this.smState = "CANCELLED";
          this.packet = null;
          this.ambulance.active = false;
          this.ambulance.recalled = true;
          this.hospitals.forEach((h) => {
            if (h.status === "REQUESTED" || h.status === "ACCEPTED") {
              h.status = "CANCELLED";
              h.reason = "Recalled by rider within 10-min window";
            }
          });
          this._log("STATE", "warning", "Alert Cancelled / Recalled", "Alert recalled within 10-minute simulated window");
        } else {
          this._log("STATE", "info", "Cancel Ignored", "No active alert to cancel");
        }
        return this.getState();
      }
      if (sc === "fake_alert") {
        this.rejectedCount += 2;
        this.securityAlert = {
          forged_msg: "Invalid HMAC-SHA256 signature on BS-FORGED",
          replay_msg: "Replay detected on BS-REPLAY",
          rejected_total: this.rejectedCount,
          ts_sim: Number(this.simT.toFixed(1)),
        };
        this._log("SECURITY", "danger", "Forged Packet Rejected", this.securityAlert.forged_msg);
        this._log("SECURITY", "danger", "Replay Attack Blocked", this.securityAlert.replay_msg);
        return this.getState();
      }
      if (sc === "demo") {
        this.startDemo();
        return this.getState();
      }

      if (["severe", "minor", "coma", "pothole", "sos", "no_relay"].includes(sc)) {
        if (sc !== "sos" || !["IDLE", "HOLD"].includes(this.smState)) {
          this.reset(2027, sc.toUpperCase());
        }
      }
      this.activeScenario = sc.toUpperCase();

      if (sc === "sos") {
        this.subjectSm = DEFAULT_CRASH_S_M;
        this.subjectCrashed = true;
        this.detection = detectionFor("SOS");
        this.smState = "SENT";
        this.smRecallExp = this.simT + RECALL_WINDOW_SIM_SEC;
        this.packet = this._createPacket("SOS", 98, true);
        this._log("STATE", "danger", "Manual SOS Triggered", `Immediate signed LoRa SOS ${this.packet.msg_id} broadcast`);
        return this.getState();
      }

      if (sc === "severe" || sc === "coma" || sc === "no_relay") {
        const noRelay = sc === "no_relay";
        if (noRelay) {
          this.relays.forEach((r) => (r.online = false));
          this.vehicles = this.vehicles.filter((v) => !v.equipped);
        } else {
          this.vehicles.unshift({
            vehicle_id: "EQ-DEMO",
            label: "BharatBenz-Relay",
            kind: "truck",
            equipped: true,
            s_m: DEFAULT_CRASH_S_M - 1250,
            speed_mps: 25,
            direction: 1,
            carrying: [],
            seen: new Set(),
            depths: {},
          });
        }
        this.subjectSm = DEFAULT_CRASH_S_M;
        this.subjectCrashed = true;
        const full = makeWaveform("SEVERE", this.rng, this.simT, 82);
        this.samples = full.slice(0, 36);
        this.pendingSamples = full.slice(36);
        this.detection = detectionFor("SEVERE");
        this.smState = "SENT";
        this.smRecallExp = this.simT + RECALL_WINDOW_SIM_SEC;
        this.packet = this._createPacket("SEVERE", this.detection.severity_score, false);
        if (sc === "coma") {
          this._log("SENSOR", "danger", "COMA CASE — Zero Victim Action", `Severe crash (${this.detection.severity_score}/100). Rider unresponsive; zero-touch LoRa packet ${this.packet.msg_id} sent.`);
        } else if (noRelay) {
          this._log("LORA", "warning", "No Relay In Range — Buffering", `Crash in forest dead zone (${Math.round(this.subjectSm)} m). No equipped relay nearby; pulsing LoRa beacons.`);
        } else {
          this._log("SENSOR", "danger", "SEVERE CRASH DETECTED", `Severity ${this.detection.severity_score}/100. Packet ${this.packet.msg_id} broadcast.`);
        }
        return this.getState();
      }

      if (sc === "minor") {
        this.subjectSm = DEFAULT_CRASH_S_M - 300;
        this.subjectCrashed = true;
        const full = makeWaveform("MINOR", this.rng, this.simT, 38);
        this.samples = full.slice(0, 36);
        this.pendingSamples = full.slice(36);
        this.detection = detectionFor("MINOR");
        this.smState = "HOLD";
        this.smHoldExp = this.simT + HOLD_DURATION_SIM_SEC;
        this._log("STATE", "warning", "Minor Jolt — 10-Min Sim Hold", "Waiting 10 simulated minutes for conscious rider to cancel before transmitting LoRa alert.");
        return this.getState();
      }

      if (sc === "pothole") {
        const full = makeWaveform("POTHOLE", this.rng, this.simT, 64);
        this.samples = full.slice(0, 36);
        this.pendingSamples = full.slice(36);
        this.detection = detectionFor("POTHOLE");
        this._log("SENSOR", "success", "False Alarm Suppressed (POTHOLE)", `Detected POTHOLE (Severity ${this.detection.severity_score}/100). No emergency alert sent.`);
        return this.getState();
      }

      return this.getState();
    }

    startDemo() {
      this.reset(2027, "DEMO_MODE");
      this.demoActive = true;
      this.demoElapsed = 0;
      this.demoStageIdx = -1;
      this.relays.forEach((r) => (r.online = false));
      this.vehicles = this.vehicles.filter((v) => !v.equipped).slice(0, 3);
      this.subjectSm = 3950;
      this._log("DEMO", "info", "Demo Mode Started", "Scripted 100s showcase (seed=2027)");
    }

    hospitalDecide(hospitalId, decision) {
      if (this.activeHospitalIdx < 0 || this.activeHospitalIdx >= this.hospitals.length) return null;
      const cur = this.hospitals[this.activeHospitalIdx];
      if (cur.hospital_id !== hospitalId) return null;
      this._applyHospitalDecision(cur, decision.toUpperCase(), `Manual ${decision.toLowerCase()} in 112 console`);
      return this.getState();
    }

    _applyHospitalDecision(h, decision, reason) {
      if (decision === "ACCEPT") {
        h.status = "ACCEPTED";
        h.reason = reason || "Trauma bay & ALS ambulance confirmed";
        this.acceptedHospital = h;
        this.ambulance = {
          active: true,
          recalled: false,
          progress: 0,
          route: h.route_coords,
          xy: h.route_coords[0] || sToXy(this.subjectSm),
          eta_remaining_min: h.eta_min,
        };
        this.smState = "AMBULANCE_DISPATCHED";
        this._log("DISPATCH", "success", `Accepted by ${h.name}`, `ALS Ambulance dispatched (${h.distance_km} km, ETA ${h.eta_min} min)`);
      } else {
        h.status = decision === "TIMEOUT" ? "TIMEOUT" : "DECLINED";
        h.reason = reason;
        this.activeHospitalIdx += 1;
        this.hospitalWaitSec = 0;
        const nxt = this.hospitals[this.activeHospitalIdx];
        if (nxt) nxt.status = "REQUESTED";
        this._log("DISPATCH", "warning", `${h.name} ${h.status}`, `${reason}. Escalating to ${nxt ? nxt.name : "backup queue"}...`);
      }
    }

    _tryForward(sourceId, sourceXy, sourceSm, sourceDepth, pkt) {
      if (sourceDepth >= 6 || pkt.ack_received) return;

      // 1) Gateway
      const gLink = computeLoraLink(sourceXy, sourceSm, sToXy(this.gateway.s_m), this.gateway.s_m, this.sf, this.rng);
      if (gLink.delivered && !this.gateway.seen.has(pkt.msg_id)) {
        this.gateway.seen.add(pkt.msg_id);
        pkt.hops.push(this.gateway.node_id);
        pkt.ack_received = true;
        this.recentFlights.push({ from_xy: sourceXy, to_xy: sToXy(this.gateway.s_m), is_ack: false, rssi_dbm: gLink.rssi_dbm });
        this.recentFlights.push({ from_xy: sToXy(this.gateway.s_m), to_xy: sourceXy, is_ack: true, rssi_dbm: gLink.rssi_dbm });
        this.smState = "RECEIVED";
        this._log("GATEWAY", "success", "Gateway GW-112 Verified Alert", `HMAC-SHA256 & nonce verified · Path: ${pkt.hops.join(" -> ")}`);
        this.hospitals = dijkstra(this.subjectSm);
        this.activeHospitalIdx = 0;
        this.hospitalWaitSec = 0;
        if (this.hospitals[0]) {
          this._log("DISPATCH", "info", "112 Ranked Hospitals (Dijkstra)", `Top match: ${this.hospitals[0].name} (${this.hospitals[0].distance_km} km, ETA ${this.hospitals[0].eta_min} min) — requesting...`);
        }
        return;
      }

      // 2) Relays
      for (const r of this.relays) {
        if (!r.online || r.node_id === sourceId || r.seen.has(pkt.msg_id)) continue;
        const rLink = computeLoraLink(sourceXy, sourceSm, sToXy(r.s_m), r.s_m, this.sf, this.rng);
        if (rLink.delivered) {
          r.seen.add(pkt.msg_id);
          r.depths[pkt.msg_id] = sourceDepth + 1;
          pkt.ttl = Math.max(0, 6 - (sourceDepth + 1));
          if (!pkt.hops.includes(r.node_id)) pkt.hops.push(r.node_id);
          this.recentFlights.push({ from_xy: sourceXy, to_xy: sToXy(r.s_m), is_ack: false, rssi_dbm: rLink.rssi_dbm });
          if (this.smState === "SENT") this.smState = "RELAYED";
          this._log("LORA", "info", `Packet Relayed via ${r.node_id}`, `Msg ${pkt.msg_id} forwarded from ${sourceId} (RSSI ${rLink.rssi_dbm} dBm)`);
        }
      }

      // 3) Passing equipped vehicles
      for (const v of this.vehicles) {
        if (!v.equipped || v.vehicle_id === sourceId || v.seen.has(pkt.msg_id)) continue;
        const vLink = computeLoraLink(sourceXy, sourceSm, sToXy(v.s_m), v.s_m, this.sf, this.rng);
        if (vLink.delivered) {
          v.seen.add(pkt.msg_id);
          v.depths[pkt.msg_id] = sourceDepth + 1;
          v.carrying.push(pkt.msg_id);
          pkt.ttl = Math.max(0, 6 - (sourceDepth + 1));
          pkt.carried_by = v.label;
          if (!pkt.hops.includes(v.vehicle_id)) pkt.hops.push(v.vehicle_id);
          this.recentFlights.push({ from_xy: sourceXy, to_xy: sToXy(v.s_m), is_ack: false, rssi_dbm: vLink.rssi_dbm });
          if (this.smState === "SENT") this.smState = "RELAYED";
          this._log("LORA", "info", `Packet Relayed via ${v.label}`, `Msg ${pkt.msg_id} forwarded from ${sourceId} (RSSI ${vLink.rssi_dbm} dBm)`);
        }
      }
    }

    _stepDemo(dt) {
      this.demoElapsed += dt;
      const t = this.demoElapsed;
      if (t < 9 && this.demoStageIdx < 0) {
        this.demoStageIdx = 0;
        this.demoCaption = {
          phase: "PART 1 — THE PROBLEM (0-20s)",
          title: "Night Highway · 4.6 km Cellular Dead Zone",
          body: "02:14 AM in dense forest. Cellular bars = 0. BeforeSiren box monitors 20 Hz IMU + GPS with zero SIM dependency.",
        };
      } else if (t >= 9 && t < 20 && this.demoStageIdx < 1) {
        this.demoStageIdx = 1;
        this.subjectSm = DEFAULT_CRASH_S_M;
        this.subjectCrashed = true;
        const full = makeWaveform("SEVERE", this.rng, this.simT, 84);
        this.samples = full.slice(0, 36);
        this.pendingSamples = full.slice(36);
        this.detection = detectionFor("SEVERE");
        this.smState = "SENT";
        this.smRecallExp = this.simT + RECALL_WINDOW_SIM_SEC;
        this.packet = this._createPacket("SEVERE", this.detection.severity_score, false);
        this.demoCaption = {
          phase: "PART 1 — THE PROBLEM (0-20s)",
          title: "Severe Crash · Rider Unconscious · No Signal",
          body: `Severity ${this.detection.severity_score}/100 detected with zero victim action. Cellular is dead and no relay is in range yet — pulsing LoRa beacons.`,
        };
        this._log("DEMO", "danger", "Crash in Dead Zone", "Severe crash detected; rider unconscious; pulsing LoRa beacons");
      } else if (t >= 20 && t < 38 && this.demoStageIdx < 2) {
        this.demoStageIdx = 2;
        this.relays.forEach((r) => (r.online = true));
        this.vehicles.unshift({
          vehicle_id: "EQ-DEMO",
          label: "BharatBenz-Relay",
          kind: "truck",
          equipped: true,
          s_m: 3150,
          speed_mps: 150,
          direction: 1,
          carrying: [],
          seen: new Set(),
          depths: {},
        });
        this.demoCaption = {
          phase: "PART 2 — THE SOLUTION (20-80s)",
          title: "Passing Truck Relays via Store-Carry-Forward",
          body: "An eastbound equipped truck enters forest LoRa range, captures the HMAC-signed alert, sends ACK, and carries it out of the dead zone.",
        };
        this._log("DEMO", "info", "Carrier Approaching", "BharatBenz-Relay entering forest corridor");
      } else if (t >= 38 && t < 54 && this.demoStageIdx < 3) {
        this.demoStageIdx = 3;
        this.demoCaption = {
          phase: "PART 2 — THE SOLUTION (20-80s)",
          title: "Gateway Verified · 112 Ranking & Escalation",
          body: "GW-112 verifies HMAC-SHA256 & nonce. 112 ranks 4 hospitals via Dijkstra. #1 Forest PHC declines (No ICU) -> auto-escalates to #2 Trauma Centre.",
        };
      } else if (t >= 54 && t < 80 && this.demoStageIdx < 4) {
        this.demoStageIdx = 4;
        this.demoCaption = {
          phase: "PART 2 — THE SOLUTION (20-80s)",
          title: "Trauma Centre Accepts · Ambulance En Route",
          body: "Tiruvallur Level-I Trauma Centre confirms ICU bay. ALS Ambulance dispatches along the shortest Dijkstra road path.",
        };
      } else if (t >= 80 && t < DEMO_DURATION_SEC && this.demoStageIdx < 5) {
        this.demoStageIdx = 5;
        this.demoCaption = {
          phase: "PART 3 — IMPACT & METRICS (80-100s)",
          title: "Zero Action · Zero SIM · Golden Hour Saved",
          body: "Simulation PoC complete: 0 victim actions, store-carry-forward dead-zone coverage, and automated 112 hospital escalation.",
        };
        this._log("DEMO", "success", "Demo Showcase Complete", "Impact & metrics summary displayed");
      } else if (t >= DEMO_DURATION_SEC) {
        this.demoActive = false;
      }
    }

    startReplay() {
      if (!this.replayFrames.length) return;
      this.savedReplay = this.replayFrames.slice();
      this.replayMode = true;
      this.replayCursor = 0;
    }

    step(dt = 0.1) {
      if (this.paused) return this.getState();
      if (this.replayMode && this.savedReplay.length) {
        const frame = Object.assign({}, this.savedReplay[this.replayCursor++]);
        if (this.replayCursor >= this.savedReplay.length) {
          this.replayMode = false;
          this.replayCursor = 0;
        }
        frame.replay_active = true;
        frame.sensor_samples = this.samples;
        frame.sim_speed = this.simSpeed;
        frame.paused = this.paused;
        frame.security = { rejected_count: this.rejectedCount, last_alert: this.securityAlert };
        frame.demo = { active: false, elapsed: 0, duration: DEMO_DURATION_SEC, caption: {} };
        return frame;
      }

      this.realElapsed += dt;
      this.simT += dt * this.simSpeed * (this.smState === "HOLD" ? HOLD_CLOCK_ACCEL : 1);
      if (this.demoActive) this._stepDemo(dt);

      // 20 Hz sensor samples
      if (this.pendingSamples.length) {
        for (let i = 0; i < 2 && this.pendingSamples.length; i++) {
          this.samples.push(this.pendingSamples.shift());
          if (this.samples.length > 60) this.samples.shift();
        }
      } else if (!this.subjectCrashed) {
        for (let i = 0; i < 2; i++) {
          const ts = this.simT + i * 0.05;
          this.samples.push({
            t_sim: Number(ts.toFixed(3)),
            ax: Number(this.rng.normal(0, 0.035).toFixed(4)),
            ay: Number(this.rng.normal(0, 0.04).toFixed(4)),
            az: Number((1.0 + 0.04 * Math.sin(ts * 7.0) + this.rng.normal(0, 0.03)).toFixed(4)),
            gx: Number(this.rng.normal(0, 2.2).toFixed(2)),
            gy: Number(this.rng.normal(0, 2.2).toFixed(2)),
            gz: Number(this.rng.normal(0, 2.5).toFixed(2)),
            speed_kmh: Number((72.0 + 2.0 * Math.sin(ts * 0.4) + this.rng.normal(0, 0.3)).toFixed(2)),
          });
          if (this.samples.length > 60) this.samples.shift();
        }
      }

      // Hold escalation
      if (this.smState === "HOLD" && this.smHoldExp !== null && this.simT >= this.smHoldExp) {
        this.smState = "SENT";
        this.smHoldExp = null;
        this.smRecallExp = this.simT + RECALL_WINDOW_SIM_SEC;
        this.packet = this._createPacket("MINOR", this.detection.severity_score, false);
        this._log("STATE", "danger", "Hold Expired — Alert Transmitted", `10 simulated minutes elapsed; broadcasting LoRa packet ${this.packet.msg_id}.`);
      }

      // Move subject and traffic
      this.recentFlights = [];
      if (!this.subjectCrashed) {
        this.subjectSm += 18.0 * dt * Math.min(this.simSpeed, 4.0);
        if (this.subjectSm > 6400) this.subjectSm = 1800;
      }
      const moveDt = dt * Math.min(this.simSpeed, 4.0);
      for (const v of this.vehicles) {
        v.s_m += v.direction * v.speed_mps * moveDt;
        if (v.s_m > HIGHWAY_LENGTH_M) v.s_m = 0;
        else if (v.s_m < 0) v.s_m = HIGHWAY_LENGTH_M;
      }

      // Step LoRa packet propagation
      if (this.packet && !this.packet.ack_received) {
        if (this.simT - this.packet.last_tx_sim_t >= SCF_BEACON_INTERVAL_SEC) {
          this.packet.tx_count += 1;
          this.packet.last_tx_sim_t = this.simT;
        }
        this._tryForward(this.packet.device_id, sToXy(this.packet.s_m), this.packet.s_m, 0, this.packet);
        for (const v of this.vehicles) {
          if (v.equipped && v.carrying.includes(this.packet.msg_id)) {
            this._tryForward(v.vehicle_id, sToXy(v.s_m), v.s_m, v.depths[this.packet.msg_id] || 1, this.packet);
          }
        }
        for (const r of this.relays) {
          if (r.online && r.seen.has(this.packet.msg_id)) {
            this._tryForward(r.node_id, sToXy(r.s_m), r.s_m, r.depths[this.packet.msg_id] || 1, this.packet);
          }
        }
      }

      // Step 112 dispatch
      const stepDt = dt * Math.min(this.simSpeed, 3.0);
      if (this.hospitals.length && !this.acceptedHospital && this.activeHospitalIdx >= 0 && this.activeHospitalIdx < this.hospitals.length) {
        const cur = this.hospitals[this.activeHospitalIdx];
        const cfg = HOSPITALS.find((x) => x.id === cur.hospital_id);
        this.hospitalWaitSec += stepDt;
        if (cfg && cfg.default_response === "TIMEOUT" && this.hospitalWaitSec >= HOSPITAL_ACK_TIMEOUT_SEC) {
          this._applyHospitalDecision(cur, "TIMEOUT", cfg.decline_reason);
        } else if (cfg && ["DECLINE", "ACCEPT"].includes(cfg.default_response) && this.hospitalWaitSec >= cfg.delay) {
          this._applyHospitalDecision(cur, cfg.default_response, cfg.decline_reason);
        }
      }

      if (this.ambulance.active && !this.ambulance.recalled && this.ambulance.progress < 1.0) {
        this.ambulance.progress = Math.min(1.0, this.ambulance.progress + stepDt / 22.0);
        this.ambulance.xy = interpolateRoute(this.ambulance.route, this.ambulance.progress);
        if (this.acceptedHospital) {
          this.ambulance.eta_remaining_min = Number((this.acceptedHospital.eta_min * (1 - this.ambulance.progress)).toFixed(1));
        }
        if (this.ambulance.progress >= 1.0 && this.acceptedHospital) {
          this._log("DISPATCH", "success", "Ambulance Arrived On Scene", `Unit from ${this.acceptedHospital.name} reached crash coordinates.`);
        }
      }

      const snap = this.getState();
      if (!this.replayFrames.length || this.realElapsed - this.replayFrames[this.replayFrames.length - 1].real_elapsed >= 0.4) {
        this.replayFrames.push({
          real_elapsed: Number(this.realElapsed.toFixed(2)),
          sim_t: snap.sim_t,
          state_machine: snap.state_machine,
          detection: snap.detection,
          network: snap.network,
          dispatch: snap.dispatch,
          timeline: snap.timeline.slice(0, 15),
          active_packet: snap.active_packet,
          ml_model_name: snap.ml_model_name,
        });
        if (this.replayFrames.length > 220) this.replayFrames.shift();
      }
      return snap;
    }

    getState() {
      const [sx, sy] = sToXy(this.subjectSm);
      const [gx, gy] = sToXy(this.gateway.s_m);
      return {
        sim_t: Number(this.simT.toFixed(1)),
        real_elapsed: Number(this.realElapsed.toFixed(1)),
        sim_speed: this.simSpeed,
        paused: this.paused,
        active_scenario: this.activeScenario,
        replay_active: this.replayMode,
        sensor_samples: this.samples,
        detection: this.detection,
        ml_model_name: "LogisticRegression (Browser)",
        state_machine: {
          state: this.smState,
          hold_remaining_sim_sec: this.smState === "HOLD" && this.smHoldExp ? Math.max(0, Number((this.smHoldExp - this.simT).toFixed(1))) : 0,
          recall_remaining_sim_sec: this.smRecallExp && !["IDLE", "CANCELLED", "HOLD"].includes(this.smState) ? Math.max(0, Number((this.smRecallExp - this.simT).toFixed(1))) : 0,
        },
        active_packet: this.packet,
        network: {
          highway_length_m: HIGHWAY_LENGTH_M,
          dead_zone: { start_m: DEAD_ZONE_START_M, end_m: DEAD_ZONE_END_M },
          waypoints: WAYPOINTS,
          spreading_factor: this.sf,
          subject: {
            s_m: Number(this.subjectSm.toFixed(1)),
            x_km: Number(sx.toFixed(3)),
            y_km: Number(sy.toFixed(3)),
            crashed: this.subjectCrashed,
            in_dead_zone: isInDeadZone(this.subjectSm),
            range_km: estimateLoraRangeKm(isInDeadZone(this.subjectSm), this.sf),
          },
          relays: this.relays.map((r) => {
            const [rx, ry] = sToXy(r.s_m);
            return {
              node_id: r.node_id,
              name: r.name,
              s_m: r.s_m,
              x_km: Number(rx.toFixed(3)),
              y_km: Number(ry.toFixed(3)),
              is_gateway: false,
              online: r.online,
              range_km: estimateLoraRangeKm(isInDeadZone(r.s_m), this.sf),
            };
          }),
          gateway: {
            node_id: this.gateway.node_id,
            name: this.gateway.name,
            s_m: this.gateway.s_m,
            x_km: Number(gx.toFixed(3)),
            y_km: Number(gy.toFixed(3)),
            is_gateway: true,
            online: true,
            range_km: estimateLoraRangeKm(isInDeadZone(this.gateway.s_m), this.sf),
          },
          vehicles: this.vehicles.map((v) => {
            const [vx, vy] = sToXy(v.s_m);
            return {
              vehicle_id: v.vehicle_id,
              label: v.label,
              kind: v.kind,
              equipped: v.equipped,
              s_m: Number(v.s_m.toFixed(1)),
              x_km: Number(vx.toFixed(3)),
              y_km: Number(vy.toFixed(3)),
              speed_kmh: Number((v.speed_mps * 3.6).toFixed(1)),
              direction: v.direction,
              carrying_msg_ids: v.carrying.slice(),
            };
          }),
          recent_flights: this.recentFlights,
        },
        dispatch: {
          incident_active: this.hospitals.length > 0,
          crash_xy: [Number(sx.toFixed(3)), Number(sy.toFixed(3))],
          hospitals: this.hospitals,
          active_hospital_idx: this.activeHospitalIdx,
          ambulance: this.ambulance,
          road_graph: {
            nodes: ROAD_NODES,
            edges: ROAD_EDGES.map(([a, b, d]) => [a, b, d]),
          },
        },
        timeline: this.timeline.slice(0, 30),
        security: {
          rejected_count: this.rejectedCount,
          last_alert: this.securityAlert,
        },
        demo: {
          active: this.demoActive,
          elapsed: Number(this.demoElapsed.toFixed(1)),
          duration: DEMO_DURATION_SEC,
          caption: this.demoCaption,
        },
      };
    }

    exportJson() {
      const s = this.getState();
      return {
        disclaimer: "BeforeSiren Simulation PoC — browser-side synthetic telemetry and modeled RF/clinical parameters.",
        seed: this.seed,
        active_scenario: this.activeScenario,
        sim_t: s.sim_t,
        state_machine: s.state_machine,
        detection: s.detection,
        active_packet: s.active_packet,
        dispatch: s.dispatch,
        timeline: s.timeline,
        replay_frame_count: this.replayFrames.length,
      };
    }
  }

  return OfflineSimulator;
})();
