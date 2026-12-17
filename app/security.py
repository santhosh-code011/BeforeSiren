"""
Cryptographic alert signing and anti-replay verification (Tier 3).
Uses HMAC-SHA256 over canonical packet fields plus a monotonic/unique nonce cache
so forged or replayed LoRa alerts are rejected at the gateway.
"""

from __future__ import annotations

from collections import deque
import hashlib
import hmac
from typing import Deque, Dict, Set, Tuple

from config import DEVICE_SECRET_KEYS, MAX_CLOCK_SKEW_SEC, REPLAY_CACHE_MAX
from app.models import AlertPacket


def canonical_payload(packet: AlertPacket) -> str:
    """Build deterministic canonical string for HMAC-SHA256 signing."""
    return (
        f"{packet.msg_id}|{packet.device_id}|{packet.created_sim_t:.3f}|"
        f"{packet.s_m:.2f}|{packet.event_class}|{packet.severity_score:.1f}|"
        f"{int(packet.is_sos)}|{packet.nonce}"
    )


def sign_packet(packet: AlertPacket, secret_key: str) -> str:
    """Compute hex HMAC-SHA256 signature for an AlertPacket."""
    msg = canonical_payload(packet).encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


class GatewayVerifier:
    """Verifies incoming LoRa alert signatures and blocks replayed nonces/msg_ids."""

    def __init__(self, key_store: Dict[str, str] | None = None) -> None:
        self.key_store = dict(key_store or DEVICE_SECRET_KEYS)
        self._seen_order: Deque[str] = deque(maxlen=REPLAY_CACHE_MAX)
        self._seen_keys: Set[str] = set()
        self.rejected_count: int = 0

    def reset(self) -> None:
        self._seen_order.clear()
        self._seen_keys.clear()
        self.rejected_count = 0

    def verify(self, packet: AlertPacket, current_sim_t: float) -> Tuple[bool, str]:
        """
        Verify device registration, timestamp freshness, HMAC signature, and anti-replay.
        Returns (accepted, reason).
        """
        if packet.device_id not in self.key_store:
            self.rejected_count += 1
            return False, f"REJECTED: Unregistered device ID '{packet.device_id}'"

        expected_sig = sign_packet(packet, self.key_store[packet.device_id])
        if not hmac.compare_digest(packet.signature, expected_sig):
            self.rejected_count += 1
            return False, f"REJECTED: Invalid HMAC-SHA256 signature on {packet.msg_id} (tampered or forged)"

        if abs(current_sim_t - packet.created_sim_t) > MAX_CLOCK_SKEW_SEC:
            self.rejected_count += 1
            return False, f"REJECTED: Stale timestamp ({packet.created_sim_t:.1f}s vs {current_sim_t:.1f}s)"

        replay_token = f"{packet.device_id}:{packet.msg_id}:{packet.nonce}"
        if replay_token in self._seen_keys:
            self.rejected_count += 1
            return False, f"REJECTED: Replay attack detected for {packet.msg_id} (nonce {packet.nonce})"

        # Record in bounded replay cache
        if len(self._seen_order) == self._seen_order.maxlen:
            evicted = self._seen_order.popleft()
            self._seen_keys.discard(evicted)
        self._seen_order.append(replay_token)
        self._seen_keys.add(replay_token)

        return True, f"VERIFIED: Valid HMAC-SHA256 from {packet.device_id}"
