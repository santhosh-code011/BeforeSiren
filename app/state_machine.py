"""
Alert State Machine for BeforeSiren.
Manages transitions across:
IDLE -> DETECTED -> HOLD (minor only) -> SENT -> RELAYED -> RECEIVED -> ACCEPTED -> AMBULANCE_DISPATCHED
and CANCELLED (hold cancel or 10-simulated-minute recall).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from config import HOLD_DURATION_SIM_SEC, RECALL_WINDOW_SIM_SEC


@dataclass
class StateTransition:
    """Audit record of a state machine transition."""

    ts_sim: float
    from_state: str
    to_state: str
    reason: str


class AlertStateMachine:
    """Deterministic state machine for crash, minor-jolt hold, SOS, coma, and 10-min recall."""

    def __init__(
        self,
        hold_duration_sim_sec: float = HOLD_DURATION_SIM_SEC,
        recall_window_sim_sec: float = RECALL_WINDOW_SIM_SEC,
    ) -> None:
        self.hold_duration_sim_sec = hold_duration_sim_sec
        self.recall_window_sim_sec = recall_window_sim_sec
        self.reset()

    def reset(self) -> None:
        """Return state machine to IDLE."""
        self.state: str = "IDLE"
        self.event_class: Optional[str] = None
        self.severity_score: float = 0.0
        self.is_sos: bool = False
        self.coma_mode: bool = False
        self.detected_sim_t: Optional[float] = None
        self.hold_expires_sim_t: Optional[float] = None
        self.recall_expires_sim_t: Optional[float] = None
        self.recalled_after_send: bool = False
        self.history: List[StateTransition] = []

    def _transition(self, to_state: str, ts_sim: float, reason: str) -> None:
        prev = self.state
        if prev == to_state:
            return
        self.state = to_state
        self.history.append(
            StateTransition(ts_sim=round(ts_sim, 2), from_state=prev, to_state=to_state, reason=reason)
        )

    def trigger_detection(
        self,
        event_class: str,
        severity_score: float,
        ts_sim: float,
        is_sos: bool = False,
        coma_mode: bool = False,
    ) -> str:
        """
        Process a classified sensor event or manual SOS.
        Returns the resulting state ('IDLE', 'HOLD', or 'SENT').
        """
        if is_sos:
            self.is_sos = True
            self.event_class = "SOS"
            self.severity_score = max(severity_score, 95.0)
            self.detected_sim_t = ts_sim
            self.hold_expires_sim_t = None
            self.recall_expires_sim_t = ts_sim + self.recall_window_sim_sec
            self._transition("DETECTED", ts_sim, "Manual SOS pressed by rider")
            self._transition("SENT", ts_sim, "SOS bypasses hold and transmits immediately over LoRa")
            return self.state

        if event_class in ("POTHOLE", "HARD_BRAKING", "SPEED_BREAKER", "NORMAL"):
            return self.state

        # Allow escalation if currently in HOLD and a SEVERE event occurs
        if self.state not in ("IDLE", "HOLD"):
            return self.state

        self.event_class = event_class
        self.severity_score = severity_score
        self.coma_mode = coma_mode
        self.detected_sim_t = ts_sim
        self.recall_expires_sim_t = ts_sim + self.recall_window_sim_sec

        if event_class == "SEVERE":
            self.hold_expires_sim_t = None
            label = "Severe crash detected (unresponsive/coma: zero victim action)" if coma_mode else "Severe crash detected"
            self._transition("DETECTED", ts_sim, label)
            self._transition("SENT", ts_sim, "Severe impact triggers immediate zero-action LoRa transmission")
            return self.state

        if event_class == "MINOR" and self.state == "IDLE":
            self.hold_expires_sim_t = ts_sim + self.hold_duration_sim_sec
            self._transition("DETECTED", ts_sim, "Minor jolt detected")
            self._transition(
                "HOLD",
                ts_sim,
                f"Holding {int(self.hold_duration_sim_sec // 60)} simulated minutes for conscious rider cancel",
            )
            return self.state

        return self.state

    def step(self, ts_sim: float) -> Optional[str]:
        """Advance timers; returns 'SENT' if a HOLD just escalated, else None."""
        if self.state == "HOLD" and self.hold_expires_sim_t is not None:
            if ts_sim >= self.hold_expires_sim_t:
                self.hold_expires_sim_t = None
                self.recall_expires_sim_t = ts_sim + self.recall_window_sim_sec
                self._transition(
                    "SENT",
                    ts_sim,
                    "10-minute simulated hold expired without cancel; escalating to LoRa emergency alert",
                )
                return self.state
        return None

    def mark_relayed(self, ts_sim: float, relay_id: str) -> None:
        if self.state == "SENT":
            self._transition("RELAYED", ts_sim, f"Packet carried/relayed via {relay_id}")

    def mark_received(self, ts_sim: float, gateway_id: str) -> None:
        if self.state in ("SENT", "RELAYED"):
            self._transition("RECEIVED", ts_sim, f"Verified packet received at gateway {gateway_id}")

    def mark_accepted(self, ts_sim: float, hospital_name: str) -> None:
        if self.state == "RECEIVED":
            self._transition("ACCEPTED", ts_sim, f"Accepted by {hospital_name}")

    def mark_ambulance_dispatched(self, ts_sim: float, hospital_name: str) -> None:
        if self.state == "ACCEPTED":
            self._transition("AMBULANCE_DISPATCHED", ts_sim, f"Ambulance en route from {hospital_name}")

    def cancel(self, ts_sim: float) -> Tuple[bool, str]:
        """
        Cancel a HOLD alert before transmission, or recall an active alert within
        10 simulated minutes of detection.
        """
        if self.state in ("IDLE", "CANCELLED"):
            return False, "No active alert to cancel"

        if self.state == "HOLD":
            self.hold_expires_sim_t = None
            self._transition("CANCELLED", ts_sim, "Rider cancelled minor-jolt hold; no LoRa alert transmitted")
            return True, "Minor-jolt alert cancelled during hold window"

        if self.recall_expires_sim_t is not None and ts_sim <= self.recall_expires_sim_t:
            self.recalled_after_send = True
            self._transition(
                "CANCELLED",
                ts_sim,
                "Rider recalled alert within 10-minute simulated window; recall broadcast to 112 & ambulance",
            )
            return True, "Alert recalled within 10-minute simulated window"

        return False, "10-minute simulated recall window has expired"

    def hold_remaining_sim_sec(self, ts_sim: float) -> float:
        if self.state != "HOLD" or self.hold_expires_sim_sec_missing():
            return 0.0
        return max(0.0, float(self.hold_expires_sim_t - ts_sim))

    def hold_expires_sim_sec_missing(self) -> bool:
        return self.hold_expires_sim_t is None

    def recall_remaining_sim_sec(self, ts_sim: float) -> float:
        if self.state in ("IDLE", "CANCELLED", "HOLD") or self.recall_expires_sim_t is None:
            return 0.0
        return max(0.0, float(self.recall_expires_sim_t - ts_sim))

    def to_dict(self, ts_sim: float) -> Dict[str, object]:
        return {
            "state": self.state,
            "event_class": self.event_class,
            "severity_score": self.severity_score,
            "is_sos": self.is_sos,
            "coma_mode": self.coma_mode,
            "hold_remaining_sim_sec": round(self.hold_remaining_sim_sec(ts_sim), 1),
            "recall_remaining_sim_sec": round(self.recall_remaining_sim_sec(ts_sim), 1),
            "recalled_after_send": self.recalled_after_send,
            "can_cancel": self.state == "HOLD" or (
                self.state not in ("IDLE", "CANCELLED") and self.recall_remaining_sim_sec(ts_sim) > 0
            ),
            "history": [
                {
                    "ts_sim": h.ts_sim,
                    "from_state": h.from_state,
                    "to_state": h.to_state,
                    "reason": h.reason,
                }
                for h in self.history
            ],
        }
