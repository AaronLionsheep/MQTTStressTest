import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Receipt:
    """A stress test message as it was received."""

    seq: int
    sent: float
    """time.monotonic() when the message was published"""
    received: float
    """time.monotonic() when the plugin fetched the message from the MQTT Connector"""

    @property
    def latency_ms(self) -> float:
        return (self.received - self.sent) * 1000


def percentile(values: list[float], pct: float) -> float | None:
    """
    Nearest-rank percentile.

    :param values: The values, in any order.
    :param pct: The percentile, from 0 to 100.
    :return: The value at that percentile, or None if there are no values.
    """
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


@dataclass(frozen=True)
class RunSummary:
    """The results of one stress test run."""

    sent: int
    received: int
    """Unique sequence numbers received"""
    missing: int
    duplicates: int
    out_of_order: int
    """Messages that arrived after a message with a higher sequence number"""
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    max_ms: float | None
    publish_rate: float
    """Messages per second actually published"""
    throughput: float
    """Unique messages per second received, from the first publish to the last receipt"""
    drain_s: float
    """Seconds from the last publish to the last receipt"""

    @classmethod
    def from_receipts(
        cls,
        sent: int,
        receipts: list[Receipt],
        publish_start: float,
        publish_end: float,
    ) -> "RunSummary":
        """
        Summarize a run.

        :param sent: How many messages were published.
        :param receipts: The received messages, in the order they were received.
        :param publish_start: time.monotonic() when publishing started.
        :param publish_end: time.monotonic() when publishing finished.
        :return: The summary.
        """
        seen = set()
        duplicates = out_of_order = 0
        highest = -1
        for receipt in receipts:
            if receipt.seq in seen:
                duplicates += 1
                continue
            seen.add(receipt.seq)
            if receipt.seq < highest:
                out_of_order += 1
            highest = max(highest, receipt.seq)

        latencies = [r.latency_ms for r in receipts]
        last_received = max((r.received for r in receipts), default=publish_end)
        publish_s = publish_end - publish_start
        receive_s = last_received - publish_start
        return cls(
            sent=sent,
            received=len(seen),
            missing=max(0, sent - len(seen)),
            duplicates=duplicates,
            out_of_order=out_of_order,
            p50_ms=percentile(latencies, 50),
            p95_ms=percentile(latencies, 95),
            p99_ms=percentile(latencies, 99),
            max_ms=max(latencies, default=None),
            publish_rate=sent / publish_s if publish_s > 0 else 0.0,
            throughput=len(seen) / receive_s if receive_s > 0 else 0.0,
            drain_s=max(0.0, last_received - publish_end),
        )
