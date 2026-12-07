import json
from dataclasses import dataclass


@dataclass(frozen=True)
class StressMessage:
    """One stress test message, identified by its run and sequence number."""

    run: str
    seq: int
    sent: float
    """time.monotonic() when the message was published"""

    def encode(self, size: int = 0) -> bytes:
        """
        Encode the message as JSON, padded with a "pad" field to at least size bytes.

        :param size: The minimum payload size in bytes.
        :return: The encoded payload.
        """
        data = {"run": self.run, "seq": self.seq, "sent": self.sent}
        payload = json.dumps(data, separators=(",", ":")).encode()
        # Adding the pad field costs 9 bytes (,"pad":"") before any padding
        if size > len(payload) + 9:
            data["pad"] = "x" * (size - len(payload) - 9)
            payload = json.dumps(data, separators=(",", ":")).encode()
        return payload

    @classmethod
    def decode(cls, payload: bytes | str) -> "StressMessage | None":
        """
        Decode a payload published by encode.

        :param payload: The raw payload from the MQTT Connector.
        :return: The message, or None if the payload isn't a stress test message.
        """
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None

        run, seq, sent = data.get("run"), data.get("seq"), data.get("sent")
        if (
            not isinstance(run, str)
            or isinstance(seq, bool)
            or not isinstance(seq, int)
        ):
            return None
        if isinstance(sent, bool) or not isinstance(sent, (int, float)):
            return None
        return cls(run=run, seq=seq, sent=float(sent))
