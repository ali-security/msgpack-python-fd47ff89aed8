#!/usr/bin/env python

from pytest import raises, mark
from msgpack import packb, unpackb, Unpacker, FormatError, StackError, OutOfData, ExtType

import datetime
import sys


class DummyException(Exception):
    pass


def test_raise_on_find_unsupported_value():
    with raises(TypeError):
        packb(datetime.datetime.now())


def test_raise_from_object_hook():
    def hook(obj):
        raise DummyException

    raises(DummyException, unpackb, packb({}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": "buzz"}), object_pairs_hook=hook)
    raises(DummyException, unpackb, packb({"fizz": {"buzz": "spam"}}), object_hook=hook)
    raises(
        DummyException,
        unpackb,
        packb({"fizz": {"buzz": "spam"}}),
        object_pairs_hook=hook,
    )

    up = Unpacker(object_hook=hook)

    def up_unpack(x):
        up.feed(x)
        return up.unpack()

    raises(DummyException, up_unpack, packb({}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": "buzz"}))
    raises(DummyException, up_unpack, packb({"fizz": {"buzz": "spam"}}))
    raises(
        DummyException,
        up_unpack,
        packb({"fizz": {"buzz": "spam"}}),
    )


def test_invalidvalue():
    incomplete = b"\xd9\x97#DL_"  # raw8 - length=0x97
    with raises(ValueError):
        unpackb(incomplete)

    with raises(OutOfData):
        unpacker = Unpacker()
        unpacker.feed(incomplete)
        unpacker.unpack()

    with raises(FormatError):
        unpackb(b"\xc1")  # (undefined tag)

    with raises(FormatError):
        unpackb(b"\x91\xc1")  # fixarray(len=1) [ (undefined tag) ]

    with raises(StackError):
        unpackb(b"\x91" * 3000)  # nested fixarray(len=1)


def test_strict_map_key():
    valid = {"unicode": 1, b"bytes": 2}
    packed = packb(valid, use_bin_type=True)
    assert valid == unpackb(packed, raw=False, strict_map_key=True)

    invalid = {42: 1}
    packed = packb(invalid, use_bin_type=True)
    with raises(ValueError):
        unpackb(packed, raw=False, strict_map_key=True)


def test_unpacker_should_not_crash_after_exception():
    up = Unpacker()  # default: strict_map_key=True
    up.feed(b"\x83\x73\xc4\x00")  # fixmap(3): int key (rejected) + empty bin8
    try:
        up.unpack()  # ValueError: int is not allowed for map key ...
    except Exception:
        pass
    up.skip()  # SIGSEGV (resumes from a corrupt parser context)


def test_unpacker_should_not_crash_after_format_error():
    up = Unpacker()
    up.feed(b"\x92\x01\xc1")  # fixarray(2): 1 + undefined tag
    with raises(FormatError):
        up.skip()
    try:
        up.read_bytes(1)  # drop the undefined tag, if it is still buffered
    except OutOfData:
        pass
    up.feed(packb([3]))
    try:
        up.unpack()  # SIGSEGV (resumes the skipped array, which has no container)
    except FormatError:
        pass


@mark.skipif(
    not hasattr(sys, "getrefcount"),
    reason="sys.getrefcount() is needed to pass this test",
)
def test_unpacker_releases_references_after_exception():
    class Key:
        pass

    key = Key()

    def ext_hook(code, data):
        return key

    def hook(obj):
        raise DummyException

    up = Unpacker(object_hook=hook, ext_hook=ext_hook, strict_map_key=False)
    # The inner map's key is consumed by the inner map before object_hook fails.
    up.feed(packb({ExtType(1, b"k"): {ExtType(1, b"k"): 1}}))
    basecnt = sys.getrefcount(key)
    try:
        up.unpack()
    except DummyException:
        pass
    assert sys.getrefcount(key) == basecnt


@mark.skipif(
    not hasattr(sys, "getrefcount"),
    reason="sys.getrefcount() is needed to pass this test",
)
def test_unpacker_skip_error_keeps_previous_objects():
    up = Unpacker()
    up.feed(packb([[1]]))
    inner = up.unpack()[0]
    basecnt = sys.getrefcount(inner)
    up.feed(b"\x91\x91\xc1")  # fixarray(1) [ fixarray(1) [ (undefined tag) ] ]
    with raises(FormatError):
        up.skip()
    assert sys.getrefcount(inner) == basecnt
