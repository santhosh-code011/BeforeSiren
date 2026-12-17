"""
BeforeSiren End-to-End Simulator Orchestrator.
Combines the 20 Hz sensor stream, CrashDetector (rule + ML), AlertStateMachine,
LoRaNetworkSim (store-carry-forward), GatewayVerifier (HMAC + anti-replay),
DispatchManager (Dijkstra + 112 escalation), Demo Mode, and Replay/Export.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Optional
import uuid
import numpy as np

from config import (
    DEFAULT_CRASH_S_M,
    DEFAULT_DEVICE_ID,
    DEFAULT_RANDOM_SEED,
    DEMO_SEED,
    DEMO_TOTAL_DURATION_SEC,
    DEVICE_SECRET_KEYS,
    HOLD_CLOCK_ACCELERATION,
    SCF_DEFAULT_TTL_HOPS,
    SENSOR_SAMPLE_RATE_HZ,
    SIM_TICK_HZ,
    WINDOW_SAMPLES,
)
from app.detector import CrashDetector
from app.dispatch import DispatchManager
from app.models import AlertPacket, DetectionResult, SensorSample, TimelineEvent
from app.network import LoRaNetworkSim, is_in_dead_zone, s_to_xy
from app.security import GatewayVerifier, sign_packet
from app.sensors import generate_event_window, window_to_samples
from app.state_machine import AlertStateMachine


class BeforeSirenSimulator:
    """Single-instance stateful simulator driving the control-room UI and WebSocket stream."""

    def __init__(self, seed: int = DEFAULT_RANDOM_SEED) -> None:
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.detector = CrashDetector()
        self.state_machine = AlertStateMachine()
        self.network = LoRaNetworkSim(seed=seed)
        self.verifier = GatewayVerifier()
        self.dispatch = DispatchManager()
        self.reset(seed=seed)

    def reset(self, seed: Optional[int] = None, scenario_name: str = "IDLE") -> None:
        """Reset all subsystems to steady highway cruise."""
        self.seed = seed if seed is not None else DEFAULT_RANDOM_SEED
        self.rng = np.random.default_rng(self.seed)
        self.sim_t: float = 0.0
        self.real_elapsed: float = 0.0
        self.sim_speed: float = 1.0
        self.active_scenario: str = scenario_name
        self.paused: bool = False

        self.state_machine.reset()
        self.network.reset(seed=self.seed)
        self.verifier.reset()
        self.dispatch.reset()

        self.timeline: List[TimelineEvent] = []
        self._event_seq: int = 0
        self.pending_samples: Deque[SensorSample] = deque()
        self.sensor_buffer: Deque[SensorSample] = deque(maxlen=WINDOW_SAMPLES)

        init_win, _ = generate_event_window("NORMAL", self.rng, vehicle_type="sedan", speed_kmh=74.0)
        for s in window_to_samples(init_win, t_start=0.0):
            self.sensor_buffer.append(s)
        self.latest_detection: DetectionResult = self.detector.analyze_window(init_win)

        self.active_packet: Optional[AlertPacket] = None
        self.security_alert: Optional[Dict[str, Any]] = None

        self.demo_active: bool = False
        self.demo_elapsed: float = 0.0
        self.demo_stage_idx: int = -1
        self.demo_caption: Dict[str, str] = {}

        self.replay_frames: List[Dict[str, Any]] = []
        self.replay_mode: bool = False
        self.replay_cursor: int = 0
        self._saved_replay: List[Dict[str, Any]] = []

        self._log("STATE", "info", "System Armed", "BeforeSiren node BOX-TN18-4092 online (20 Hz IMU + LoRa IN865)")

    def _log(self, category: str, level: str, title: str, detail: str) -> None:
        self._event_seq += 1
        self.timeline.insert(
            0,
            TimelineEvent(
                seq=self._event_seq,
                ts_sim=round(self.sim_t, 1),
                category=category,
                level=level,
                title=title,
                detail=detail,
            ),
        )
        if len(self.timeline) > 80:
            self.timeline.pop()

    def _build_window_array(self) -> np.ndarray:
        arr = np.array(
            [[s.ax, s.ay, s.az, s.gx, s.gy, s.gz, s.speed_kmh] for s in self.sensor_buffer],
            dtype=np.float64,
        )
        return arr

    def _create_signed_packet(self, event_class: str, severity: float, is_sos: bool = False) -> AlertPacket:
        sx, sy = s_to_xy(self.network.subject_s_m)
        pkt = AlertPacket(
            msg_id=f"BS-{uuid.uuid4().hex[:6].upper()}",
            device_id=DEFAULT_DEVICE_ID,
            created_sim_t=round(self.sim_t, 3),
            s_m=round(self.network.subject_s_m, 1),
            x_km=round(sx, 3),
            y_km=round(sy, 3),
            event_class=event_class,
            severity_score=round(severity, 1),
            is_sos=is_sos,
            ttl=SCF_DEFAULT_TTL_HOPS,
            nonce=uuid.uuid4().hex[:8],
            signature="",
        )
        pkt.signature = sign_packet(pkt, DEVICE_SECRET_KEYS[DEFAULT_DEVICE_ID])
        return pkt

    def trigger_scenario(self, scenario: str) -> Dict[str, Any]:
        """Trigger one of the control-room scenarios."""
        sc = scenario.lower().strip()

        if sc == "reset":
            self.reset(seed=DEFAULT_RANDOM_SEED, scenario_name="IDLE")
            return {"ok": True, "scenario": "reset"}

        if sc == "cancel":
            ok, msg = self.state_machine.cancel(self.sim_t)
            if ok:
                self.dispatch.recall()
                self.network.active_packets.clear()
                self._log("STATE", "warning", "Alert Cancelled / Recalled", msg)
            else:
                self._log("STATE", "info", "Cancel Ignored", msg)
            return {"ok": ok, "message": msg}

        if sc == "fake_alert":
            self._inject_fake_and_replay_attack()
            return {"ok": True, "scenario": "fake_alert"}

        if sc == "demo":
            self.start_demo_mode()
            return {"ok": True, "scenario": "demo"}

        # Fresh incident scenarios
        if sc in ("severe", "minor", "coma", "pothole", "hard_braking", "speed_breaker", "sos", "no_relay"):
            if sc != "sos" or self.state_machine.state not in ("IDLE", "HOLD"):
                self.reset(seed=DEFAULT_RANDOM_SEED, scenario_name=sc.upper())

        self.active_scenario = sc.upper()

        if sc == "sos":
            self.network.subject_s_m = DEFAULT_CRASH_S_M
            self.network.subject_crashed = True
            self.latest_detection.severity_score = 98.0
            self.latest_detection.predicted_class = "SOS"
            self.state_machine.trigger_detection("SOS", 98.0, self.sim_t, is_sos=True)
            self.active_packet = self._create_signed_packet("SOS", 98.0, is_sos=True)
            self.network.inject_packet(self.active_packet, self.sim_t)
            self._log(
                "STATE",
                "danger",
                "Manual SOS Triggered",
                f"Immediate signed LoRa SOS {self.active_packet.msg_id} broadcast from {self.network.subject_s_m:.0f} m",
            )
            return {"ok": True, "scenario": "sos"}

        if sc in ("severe", "coma", "no_relay"):
            no_relay = sc == "no_relay"
            if no_relay:
                self.network.reset(seed=self.seed, equipped_count=0, normal_count=5, no_relay_mode=True)
            self.network.subject_s_m = DEFAULT_CRASH_S_M
            self.network.subject_crashed = True
            if not no_relay:
                # Ensure an eastbound equipped carrier approaches within ~6-8 s
                self.network.spawn_demo_carrier(s_m=DEFAULT_CRASH_S_M - 1_250.0, speed_mps=25.0)

            win, _ = generate_event_window("SEVERE", self.rng, vehicle_type="sedan", speed_kmh=82.0, t_start=self.sim_t)
            self._inject_event_waveform(win)
            det = self.detector.analyze_window(win)
            # Guarantee SEVERE classification for deterministic scenario demo
            det.predicted_class = "SEVERE"
            det.severity_score = max(det.severity_score, 86.0)
            self.latest_detection = det

            coma = sc == "coma"
            self.state_machine.trigger_detection("SEVERE", det.severity_score, self.sim_t, coma_mode=coma)
            self.active_packet = self._create_signed_packet("SEVERE", det.severity_score, is_sos=False)
            self.network.inject_packet(self.active_packet, self.sim_t)

            if coma:
                self._log(
                    "SENSOR",
                    "danger",
                    "COMA CASE — Zero Victim Action",
                    f"Severe crash ({det.severity_score}/100). Rider unresponsive; zero-touch LoRa packet {self.active_packet.msg_id} sent.",
                )
            elif no_relay:
                self._log(
                    "LORA",
                    "warning",
                    "No Relay In Range — Buffering",
                    f"Crash in forest dead zone ({self.network.subject_s_m:.0f} m). No equipped relay nearby; pulsing LoRa beacons.",
                )
            else:
                self._log(
                    "SENSOR",
                    "danger",
                    "SEVERE CRASH DETECTED",
                    f"Severity {det.severity_score}/100 (Rule: {det.rule_class}, ML: {det.ml_class or 'N/A'}). Packet {self.active_packet.msg_id} broadcast.",
                )
            return {"ok": True, "scenario": sc}

        if sc == "minor":
            self.network.subject_s_m = DEFAULT_CRASH_S_M - 300.0
            self.network.subject_crashed = True
            win, _ = generate_event_window("MINOR", self.rng, vehicle_type="two_wheeler", speed_kmh=38.0, t_start=self.sim_t)
            self._inject_event_waveform(win)
            det = self.detector.analyze_window(win)
            det.predicted_class = "MINOR"
            det.severity_score = float(np.clip(det.severity_score, 46.0, 64.0))
            self.latest_detection = det
            self.state_machine.trigger_detection("MINOR", det.severity_score, self.sim_t)
            self._log(
                "STATE",
                "warning",
                "Minor Jolt — 10-Min Sim Hold",
                "Waiting 10 simulated minutes for conscious rider to cancel before transmitting LoRa alert.",
            )
            return {"ok": True, "scenario": "minor"}

        if sc in ("pothole", "hard_braking", "speed_breaker"):
            cls_name = sc.upper()
            win, _ = generate_event_window(cls_name, self.rng, vehicle_type="sedan", speed_kmh=64.0, t_start=self.sim_t)
            self._inject_event_waveform(win)
            det = self.detector.analyze_window(win)
            self.latest_detection = det
            self._log(
                "SENSOR",
                "success",
                f"False Alarm Suppressed ({cls_name})",
                f"Detected {det.predicted_class} (Severity {det.severity_score}/100). No emergency alert sent.",
            )
            return {"ok": True, "scenario": sc}

        return {"ok": False, "error": f"Unknown scenario: {scenario}"}

    def _inject_event_waveform(self, win: np.ndarray) -> None:
        """Load pre-impact/peak samples immediately and queue the tail for 20 Hz scroll."""
        samples = window_to_samples(win, t_start=self.sim_t)
        for s in samples[:36]:
            self.sensor_buffer.append(s)
        self.pending_samples.clear()
        for s in samples[36:]:
            self.pending_samples.append(s)

    def _inject_fake_and_replay_attack(self) -> None:
        """Demonstrate HMAC-SHA256 forgery rejection AND replay attack blocking at the gateway."""
        forged = self._create_signed_packet("SEVERE", 95.0)
        forged.msg_id = "BS-FORGED"
        forged.signature = "deadbeef" * 8
        ok1, msg1 = self.verifier.verify(forged, self.sim_t)
        self._log("SECURITY", "danger", "Forged Packet Rejected", msg1)

        valid_pkt = self._create_signed_packet("MINOR", 52.0)
        valid_pkt.msg_id = "BS-REPLAY"
        valid_pkt.signature = sign_packet(valid_pkt, DEVICE_SECRET_KEYS[DEFAULT_DEVICE_ID])
        self.verifier.verify(valid_pkt, self.sim_t)
        ok2, msg2 = self.verifier.verify(valid_pkt, self.sim_t + 1.0)
        self._log("SECURITY", "danger", "Replay Attack Blocked", msg2)

        self.security_alert = {
            "forged_msg": msg1,
            "replay_msg": msg2,
            "rejected_total": self.verifier.rejected_count,
            "ts_sim": round(self.sim_t, 1),
        }

    def start_demo_mode(self) -> None:
        """Start the ~100-second deterministic scripted presentation."""
        self.reset(seed=DEMO_SEED, scenario_name="DEMO_MODE")
        self.demo_active = True
        self.demo_elapsed = 0.0
        self.demo_stage_idx = -1
        # Start empty/unequipped traffic around forest for first 20s ("nobody around")
        self.network.reset(seed=DEMO_SEED, equipped_count=0, normal_count=3, no_relay_mode=True)
        self.network.subject_s_m = 3_950.0
        self._log("DEMO", "info", "Demo Mode Started", "Scripted 100s showcase (seed=2027)")

    def _step_demo_script(self, dt_real: float) -> None:
        self.demo_elapsed += dt_real
        t = self.demo_elapsed

        # Stage 0 (0 - 9s): Night dead-zone driving
        if t < 9.0 and self.demo_stage_idx < 0:
            self.demo_stage_idx = 0
            self.demo_caption = {
                "phase": "PART 1 — THE PROBLEM (0-20s)",
                "title": "Night Highway · 4.6 km Cellular Dead Zone",
                "body": "02:14 AM in dense forest. Cellular bars = 0. BeforeSiren box monitors 20 Hz IMU + GPS with zero SIM dependency.",
            }

        # Stage 1 (9 - 20s): Severe crash in dead zone, nobody around
        elif 9.0 <= t < 20.0 and self.demo_stage_idx < 1:
            self.demo_stage_idx = 1
            self.network.subject_s_m = DEFAULT_CRASH_S_M
            self.network.subject_crashed = True
            win, _ = generate_event_window("SEVERE", np.random.default_rng(DEMO_SEED + 1), vehicle_type="sedan", speed_kmh=84.0, t_start=self.sim_t)
            self._inject_event_waveform(win)
            det = self.detector.analyze_window(win)
            det.predicted_class = "SEVERE"
            det.severity_score = max(det.severity_score, 91.0)
            self.latest_detection = det
            self.state_machine.trigger_detection("SEVERE", det.severity_score, self.sim_t, coma_mode=True)
            self.active_packet = self._create_signed_packet("SEVERE", det.severity_score)
            self.network.inject_packet(self.active_packet, self.sim_t)
            self.demo_caption = {
                "phase": "PART 1 — THE PROBLEM (0-20s)",
                "title": "Severe Crash · Rider Unconscious · No Signal",
                "body": f"Severity {det.severity_score}/100 detected with zero victim action. Cellular is dead and no relay is in range yet — pulsing LoRa beacons.",
            }
            self._log("DEMO", "danger", "Crash in Dead Zone", "Severe crash detected; rider unconscious; pulsing LoRa beacons")

        # Stage 2 (20 - 38s): Passing equipped truck picks up packet (Store-Carry-Forward)
        elif 20.0 <= t < 38.0 and self.demo_stage_idx < 2:
            self.demo_stage_idx = 2
            for r in self.network.relays:
                r.online = True
            # Place eastbound truck so it enters crash LoRa range around t=23s and reaches relay/gateway around t=39s
            self.network.spawn_demo_carrier(s_m=3_150.0, speed_mps=150.0)
            self.demo_caption = {
                "phase": "PART 2 — THE SOLUTION (20-80s)",
                "title": "Passing Truck Relays via Store-Carry-Forward",
                "body": "An eastbound equipped truck enters forest LoRa range, captures the HMAC-signed alert, sends ACK, and carries it out of the dead zone.",
            }
            self._log("DEMO", "info", "Carrier Approaching", "BharatBenz-Relay entering forest corridor")

        # Stage 3 (38 - 54s): Gateway receives + Hospital 1 declines
        elif 38.0 <= t < 54.0 and self.demo_stage_idx < 3:
            self.demo_stage_idx = 3
            self.demo_caption = {
                "phase": "PART 2 — THE SOLUTION (20-80s)",
                "title": "Gateway Verified · 112 Ranking & Escalation",
                "body": "GW-112 verifies HMAC-SHA256 & nonce. 112 ranks 4 hospitals via Dijkstra. #1 Forest PHC declines (No ICU) -> auto-escalates to #2 Trauma Centre.",
            }

        # Stage 4 (54 - 80s): Hospital 2 accepts & Ambulance moves
        elif 54.0 <= t < 80.0 and self.demo_stage_idx < 4:
            self.demo_stage_idx = 4
            self.demo_caption = {
                "phase": "PART 2 — THE SOLUTION (20-80s)",
                "title": "Trauma Centre Accepts · Ambulance En Route",
                "body": "Tiruvallur Level-I Trauma Centre confirms ICU bay. ALS Ambulance dispatches along the shortest Dijkstra road path.",
            }

        # Stage 5 (80 - 100s): Impact & Metrics
        elif 80.0 <= t < DEMO_TOTAL_DURATION_SEC and self.demo_stage_idx < 5:
            self.demo_stage_idx = 5
            self.demo_caption = {
                "phase": "PART 3 — IMPACT & METRICS (80-100s)",
                "title": "Zero Action · Zero SIM · Golden Hour Saved",
                "body": "Simulation PoC complete: 0 victim actions, store-carry-forward dead-zone coverage, and automated 112 hospital escalation.",
            }
            self._log("DEMO", "success", "Demo Showcase Complete", "Impact & metrics summary displayed")

        elif t >= DEMO_TOTAL_DURATION_SEC and self.demo_active:
            self.demo_active = False

    def step(self, dt_real: Optional[float] = None) -> Dict[str, Any]:
        """Advance simulation by one tick."""
        dt = dt_real if dt_real is not None else (1.0 / SIM_TICK_HZ)
        if self.paused or self.replay_mode:
            return self.get_state()

        self.real_elapsed += dt
        # Advance simulated clock (accelerated during HOLD so 10 sim mins are watchable)
        if self.state_machine.state == "HOLD":
            self.sim_t += dt * self.sim_speed * HOLD_CLOCK_ACCELERATION
        else:
            self.sim_t += dt * self.sim_speed

        if self.demo_active:
            self._step_demo_script(dt)

        # 1) Feed 20 Hz sensor samples (2 samples per 10 Hz tick)
        # When crashed, keep the captured 3.0s impact window visible on the oscilloscope after pending_samples finish.
        samples_per_tick = max(1, int(round(SENSOR_SAMPLE_RATE_HZ * dt)))
        if self.pending_samples:
            for _ in range(samples_per_tick):
                if self.pending_samples:
                    self.sensor_buffer.append(self.pending_samples.popleft())
        elif not self.network.subject_crashed:
            # Generate continuous normal driving samples
            for i in range(samples_per_tick):
                t_s = self.sim_t + i * (1.0 / SENSOR_SAMPLE_RATE_HZ)
                s = SensorSample(
                    t_sim=round(t_s, 3),
                    ax=round(float(self.rng.normal(0.0, 0.035)), 4),
                    ay=round(float(self.rng.normal(0.0, 0.04)), 4),
                    az=round(float(1.0 + 0.04 * np.sin(t_s * 7.0) + self.rng.normal(0.0, 0.03)), 4),
                    gx=round(float(self.rng.normal(0.0, 2.2)), 2),
                    gy=round(float(self.rng.normal(0.0, 2.2)), 2),
                    gz=round(float(self.rng.normal(0.0, 2.5)), 2),
                    speed_kmh=round(float(72.0 + 2.0 * np.sin(t_s * 0.4) + self.rng.normal(0.0, 0.3)), 2),
                )
                self.sensor_buffer.append(s)

        # 2) Check HOLD expiration -> auto-escalate minor jolt to SENT
        escalated = self.state_machine.step(self.sim_t)
        if escalated == "SENT":
            self.active_packet = self._create_signed_packet("MINOR", self.state_machine.severity_score)
            self.network.inject_packet(self.active_packet, self.sim_t)
            self._log(
                "STATE",
                "danger",
                "Hold Expired — Alert Transmitted",
                f"10 simulated minutes elapsed with no cancel; broadcasting LoRa packet {self.active_packet.msg_id}.",
            )

        # 3) Step LoRa network
        net_events = self.network.step(dt, self.sim_t, sim_speed=self.sim_speed)
        for ev in net_events:
            if ev["type"] == "relayed":
                self.state_machine.mark_relayed(self.sim_t, ev["relay_id"])
                self._log(
                    "LORA",
                    "info",
                    f"Packet Relayed via {ev['relay_id']}",
                    f"Msg {ev['msg_id']} forwarded from {ev['via']} (RSSI {ev['rssi_dbm']} dBm)",
                )
            elif ev["type"] == "gateway_received" and self.active_packet is not None:
                ok, reason = self.verifier.verify(self.active_packet, self.sim_t)
                if ok:
                    self.state_machine.mark_received(self.sim_t, "GW-112")
                    self._log(
                        "GATEWAY",
                        "success",
                        "Gateway GW-112 Verified Alert",
                        f"{reason} · Path: {' -> '.join(ev['hops'])}",
                    )
                    ranked = self.dispatch.start_dispatch(self.active_packet.msg_id, self.active_packet.s_m)
                    if ranked:
                        self._log(
                            "DISPATCH",
                            "info",
                            "112 Ranked Hospitals (Dijkstra)",
                            f"Top match: {ranked[0].name} ({ranked[0].distance_km} km, ETA {ranked[0].eta_min} min) — requesting...",
                        )
                else:
                    self._log("SECURITY", "danger", "Gateway Rejected Packet", reason)

        # 4) Step 112 dispatch
        disp_events = self.dispatch.step(dt, sim_speed=self.sim_speed)
        for dev in disp_events:
            if dev["type"] == "hospital_escalated":
                self._log(
                    "DISPATCH",
                    "warning",
                    f"{dev['rejected_name']} {dev['status']}",
                    f"{dev['reason']}. Escalating to {dev['next_name'] or 'backup queue'}...",
                )
            elif dev["type"] == "hospital_accepted":
                self.state_machine.mark_accepted(self.sim_t, dev["hospital_name"])
                self.state_machine.mark_ambulance_dispatched(self.sim_t, dev["hospital_name"])
                self._log(
                    "DISPATCH",
                    "success",
                    f"Accepted by {dev['hospital_name']}",
                    f"ALS Ambulance dispatched along Dijkstra route ({dev['distance_km']} km, ETA {dev['eta_min']} min)",
                )
            elif dev["type"] == "ambulance_arrived":
                self._log(
                    "DISPATCH",
                    "success",
                    "Ambulance Arrived On Scene",
                    f"Unit from {dev['hospital_name']} reached crash coordinates.",
                )

        state = self.get_state()
        self._record_replay_frame(state)
        return state

    def _record_replay_frame(self, state: Dict[str, Any]) -> None:
        # Store compact snapshot every ~0.5s or when state changes
        if not self.replay_frames or (self.real_elapsed - self.replay_frames[-1]["real_elapsed"] >= 0.4):
            compact = {
                "real_elapsed": round(self.real_elapsed, 2),
                "sim_t": state["sim_t"],
                "state_machine": state["state_machine"],
                "detection": state["detection"],
                "network": state["network"],
                "dispatch": state["dispatch"],
                "timeline": state["timeline"][:15],
            }
            self.replay_frames.append(compact)
            if len(self.replay_frames) > 220:
                self.replay_frames.pop(0)

    def start_replay(self) -> Dict[str, Any]:
        if not self.replay_frames:
            return {"ok": False, "message": "No recorded frames to replay yet"}
        self._saved_replay = list(self.replay_frames)
        self.replay_mode = True
        self.replay_cursor = 0
        return {"ok": True, "frames": len(self._saved_replay)}

    def stop_replay(self) -> None:
        self.replay_mode = False
        self.replay_cursor = 0

    def next_replay_frame(self) -> Optional[Dict[str, Any]]:
        if not self.replay_mode or not self._saved_replay:
            return None
        frame = self._saved_replay[self.replay_cursor]
        self.replay_cursor += 1
        if self.replay_cursor >= len(self._saved_replay):
            self.replay_mode = False
            self.replay_cursor = 0
        return frame

    def export_json(self) -> Dict[str, Any]:
        """Export full incident state, timeline, packet, and replay frames as JSON."""
        return {
            "disclaimer": "BeforeSiren Simulation PoC — synthetic telemetry and modeled RF/clinical parameters.",
            "seed": self.seed,
            "active_scenario": self.active_scenario,
            "sim_t": round(self.sim_t, 2),
            "state_machine": self.state_machine.to_dict(self.sim_t),
            "detection": self.latest_detection.to_dict(),
            "active_packet": self.active_packet.to_dict() if self.active_packet else None,
            "dispatch": self.dispatch.to_dict(),
            "timeline": [e.to_dict() for e in self.timeline],
            "replay_frame_count": len(self.replay_frames),
            "replay_frames": self.replay_frames[-60:],
        }

    def get_state(self) -> Dict[str, Any]:
        """Return complete UI snapshot."""
        if self.replay_mode and self._saved_replay:
            frame = self.next_replay_frame()
            if frame is not None:
                frame = dict(frame)
                frame["replay_active"] = True
                frame["sensor_samples"] = [s.to_dict() for s in self.sensor_buffer]
                frame["demo"] = {"active": False, "elapsed": 0, "duration": DEMO_TOTAL_DURATION_SEC, "caption": {}}
                frame["sim_speed"] = self.sim_speed
                frame["paused"] = self.paused
                frame["active_scenario"] = self.active_scenario
                frame["active_packet"] = self.active_packet.to_dict() if self.active_packet else None
                frame["security"] = {
                    "rejected_count": self.verifier.rejected_count,
                    "last_alert": self.security_alert,
                }
                return frame

        return {
            "sim_t": round(self.sim_t, 1),
            "real_elapsed": round(self.real_elapsed, 1),
            "sim_speed": self.sim_speed,
            "paused": self.paused,
            "active_scenario": self.active_scenario,
            "replay_active": self.replay_mode,
            "replay_available": len(self.replay_frames),
            "sensor_samples": [s.to_dict() for s in self.sensor_buffer],
            "detection": self.latest_detection.to_dict(),
            "ml_model_name": self.detector.ml_model_name,
            "state_machine": self.state_machine.to_dict(self.sim_t),
            "active_packet": self.active_packet.to_dict() if self.active_packet else None,
            "network": self.network.to_dict(),
            "dispatch": self.dispatch.to_dict(),
            "timeline": [e.to_dict() for e in self.timeline[:30]],
            "security": {
                "rejected_count": self.verifier.rejected_count,
                "last_alert": self.security_alert,
            },
            "demo": {
                "active": self.demo_active,
                "elapsed": round(self.demo_elapsed, 1),
                "duration": DEMO_TOTAL_DURATION_SEC,
                "caption": self.demo_caption,
            },
        }
