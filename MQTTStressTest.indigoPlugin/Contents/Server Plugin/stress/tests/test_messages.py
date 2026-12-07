import json

import pytest
from stress.messages import StressMessage


def test_round_trip():
    """A decoded payload matches the message that encoded it, so latency uses the original send time"""
    message = StressMessage(run="abc12345", seq=42, sent=1234.5678)
    assert StressMessage.decode(message.encode()) == message


def test_decode_str_payload():
    """Payloads may arrive as str instead of bytes and still decode"""
    message = StressMessage(run="r", seq=1, sent=2.0)
    assert StressMessage.decode(message.encode().decode()) == message


def test_decode_int_sent():
    """An integer send time is accepted and stored as a float"""
    decoded = StressMessage.decode(b'{"run":"r","seq":1,"sent":5}')
    assert decoded == StressMessage(run="r", seq=1, sent=5.0)
    assert isinstance(decoded.sent, float)


def test_encode_without_size_has_no_pad():
    """With no size requested the payload carries only the message fields"""
    assert "pad" not in json.loads(StressMessage(run="r", seq=1, sent=2.0).encode())


@pytest.mark.parametrize("size", [48, 100, 511, 512, 4096])
def test_encode_pads_to_exact_size(size):
    """Padding hits the requested size exactly, so tests above and below the connector's 512 byte cut-off are precise"""
    payload = StressMessage(run="abc12345", seq=7, sent=1.25).encode(size)
    assert len(payload) == size
    assert StressMessage.decode(payload) == StressMessage(
        run="abc12345", seq=7, sent=1.25
    )


@pytest.mark.parametrize("size", [0, 10])
def test_encode_smaller_than_message(size):
    """A size smaller than the message itself leaves the payload unpadded rather than truncating it"""
    message = StressMessage(run="abc12345", seq=7, sent=1.25)
    assert message.encode(size) == message.encode()


def test_encode_one_byte_too_small_for_pad():
    """A size that can't fit the pad field leaves the payload unpadded, slightly under the requested size"""
    message = StressMessage(run="r", seq=1, sent=2.0)
    base = len(message.encode())
    assert message.encode(base + 9) == message.encode()
    assert len(message.encode(base + 10)) == base + 10


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"not json",
        b"\xff\xfe",
        None,
        b"[1, 2, 3]",
        b'"string"',
        b"{}",
        b'{"run":"r","seq":1}',
        b'{"run":"r","sent":1.0}',
        b'{"seq":1,"sent":1.0}',
        b'{"run":1,"seq":1,"sent":1.0}',
        b'{"run":"r","seq":"1","sent":1.0}',
        b'{"run":"r","seq":1.5,"sent":1.0}',
        b'{"run":"r","seq":true,"sent":1.0}',
        b'{"run":"r","seq":1,"sent":"1.0"}',
        b'{"run":"r","seq":1,"sent":false}',
        b'{"run":"r","seq":1,"sent":null}',
    ],
)
def test_decode_rejects_other_payloads(payload):
    """Anything that isn't a well-formed stress test message is ignored instead of raising"""
    assert StressMessage.decode(payload) is None


def test_decode_ignores_extra_fields():
    """Unknown fields such as pad don't stop a message from decoding"""
    assert StressMessage.decode(
        b'{"run":"r","seq":1,"sent":2.0,"other":[1]}'
    ) == StressMessage(run="r", seq=1, sent=2.0)
