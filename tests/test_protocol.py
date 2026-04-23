"""Tests for the wire protocol (pure, no network)."""

import pytest

import protocol as proto


def test_encode_decode_roundtrip():
    msg = proto.fire(7)
    raw = proto.encode(msg)
    assert proto.decode(raw) == msg


def test_decode_rejects_non_dict():
    with pytest.raises(ValueError):
        proto.decode("[1, 2, 3]")


def test_decode_rejects_missing_type():
    with pytest.raises(ValueError):
        proto.decode('{"slot": 0}')


def test_hello_fields():
    m = proto.hello(proto.HOST, "abc", 8, 4)
    assert m == {"type": "hello", "role": "host", "room": "abc",
                 "size": 8, "num_atoms": 4}


def test_place_cells_normalized_to_lists():
    m = proto.place([(0, 1), (2, 3)])
    assert m["atoms"] == [[0, 1], [2, 3]]


def test_ray_exit_can_be_none():
    m = proto.ray(0, "hit", None)
    assert m["exit"] is None


def test_as_cell_list_accepts_valid_payload():
    assert proto.as_cell_list([[0, 0], [1, 2]]) == [(0, 0), (1, 2)]


@pytest.mark.parametrize("bad", [
    "not a list",
    [[0]],                 # wrong arity
    [[0, "x"]],            # non-int
    [[0, 1, 2]],           # too long
])
def test_as_cell_list_rejects_bad_payload(bad):
    with pytest.raises(ValueError):
        proto.as_cell_list(bad)
