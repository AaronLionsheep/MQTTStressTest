import pytest
from stress.results import Receipt, RunSummary, percentile


def test_receipt_latency_ms():
    """Latency is the receive time minus the send time, in milliseconds"""
    assert Receipt(seq=0, sent=1.0, received=1.25).latency_ms == pytest.approx(250)


def test_percentile_empty():
    """No values gives no percentile instead of raising"""
    assert percentile([], 50) is None


def test_percentile_single_value():
    """Every percentile of one value is that value"""
    assert percentile([7.0], 0) == 7.0
    assert percentile([7.0], 99) == 7.0


@pytest.mark.parametrize(
    ("pct", "expected"), [(0, 1), (1, 1), (50, 50), (95, 95), (99, 99), (100, 100)]
)
def test_percentile_nearest_rank(pct, expected):
    """Nearest rank picks an actual value, so p99 of 1..100 is 99"""
    assert percentile([float(v) for v in range(100, 0, -1)], pct) == expected


def test_summary_perfect_run():
    """A run where every message arrives once, in order, reports no losses and the right rates"""
    receipts = [
        Receipt(seq=i, sent=i * 0.1, received=i * 0.1 + 0.01) for i in range(10)
    ]
    summary = RunSummary.from_receipts(10, receipts, publish_start=0.0, publish_end=0.9)
    assert (summary.sent, summary.received, summary.missing) == (10, 10, 0)
    assert (summary.duplicates, summary.out_of_order) == (0, 0)
    assert summary.p50_ms == pytest.approx(10)
    assert summary.max_ms == pytest.approx(10)
    assert summary.publish_rate == pytest.approx(10 / 0.9)
    assert summary.throughput == pytest.approx(10 / 0.91)
    assert summary.drain_s == pytest.approx(0.01)


def test_summary_missing_messages():
    """Sequence numbers that never arrive count as missing, such as messages the connector's full queue dropped"""
    receipts = [Receipt(seq=i, sent=0.0, received=0.1) for i in (0, 1, 4)]
    summary = RunSummary.from_receipts(5, receipts, publish_start=0.0, publish_end=0.05)
    assert summary.received == 3
    assert summary.missing == 2


def test_summary_duplicates():
    """A repeated sequence number (QoS 1 redelivery) is a duplicate, not an extra received message"""
    receipts = [Receipt(seq=s, sent=0.0, received=0.1) for s in (0, 1, 1, 2, 1)]
    summary = RunSummary.from_receipts(3, receipts, publish_start=0.0, publish_end=0.05)
    assert summary.received == 3
    assert summary.duplicates == 2
    assert summary.missing == 0


def test_summary_out_of_order():
    """A message arriving after a higher sequence number is counted as out of order"""
    receipts = [Receipt(seq=s, sent=0.0, received=0.1) for s in (0, 2, 1, 3, 4, 3)]
    summary = RunSummary.from_receipts(5, receipts, publish_start=0.0, publish_end=0.05)
    assert summary.out_of_order == 1
    assert summary.duplicates == 1


def test_summary_no_receipts():
    """A run where nothing arrives reports everything missing, no latency, and no drain time"""
    summary = RunSummary.from_receipts(5, [], publish_start=0.0, publish_end=1.0)
    assert (summary.received, summary.missing) == (0, 5)
    assert summary.p50_ms is None
    assert summary.max_ms is None
    assert summary.throughput == 0.0
    assert summary.drain_s == 0.0


def test_summary_zero_duration():
    """A run with no measurable publish time (stopped right away) reports zero rates instead of dividing by zero"""
    summary = RunSummary.from_receipts(0, [], publish_start=3.0, publish_end=3.0)
    assert summary.publish_rate == 0.0
    assert summary.throughput == 0.0


def test_summary_receipts_before_publish_end():
    """Drain time never goes negative when the last message arrives before publishing officially ends"""
    receipts = [Receipt(seq=0, sent=0.0, received=0.5)]
    summary = RunSummary.from_receipts(1, receipts, publish_start=0.0, publish_end=1.0)
    assert summary.drain_s == 0.0


def test_summary_latency_includes_duplicates():
    """Every receipt counts toward latency, because each one cost a full trip through Indigo"""
    receipts = [
        Receipt(seq=0, sent=0.0, received=0.01),
        Receipt(seq=0, sent=0.0, received=0.5),
    ]
    summary = RunSummary.from_receipts(1, receipts, publish_start=0.0, publish_end=0.0)
    assert summary.max_ms == pytest.approx(500)
