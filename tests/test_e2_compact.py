"""tools/e2_compact.py: Entry 2's LDR stream in fewer words, the memory it loads the same."""
import os
import struct

import pytest

import e2_compact as ec
import patch_amp as pa

HEAD = [0x5a5a5a5a] * ec.HEAD
FINAL = [0, 0, 0x8c000] + [7] * 384


def stream(*blocks):
    """Entry 2's bytes: the kernel, blocks as (tag, count, address, data words), FINAL_INIT."""
    w = list(HEAD)
    for tag, cnt, addr, data in blocks:
        assert len(data) == ec.DATA.get(tag, lambda c: 0)(cnt)
        w += [tag, cnt, addr] + list(data)
    return struct.pack('<%dI' % len(w + FINAL), *(w + FINAL))


def shape(e2):
    _, bl, _ = ec.blocks(e2)
    return [(t, c, hex(a)) for t, c, a, _ in bl]


ROWS = list(range(1, 33))           # a registry of four 8-word rows


def test_a_row_rewrite_folds_into_the_registry():
    old = stream((4, 32, 0x200000, ROWS), (5, 2, 0xe4000, [1, 2, 3]), (4, 8, 0x200008, [9] * 8))
    new, folded, runs = ec.compact(old)
    assert (folded, runs) == (1, 0)
    assert shape(new) == [(4, 32, '0x200000'), (5, 2, '0xe4000')]
    assert ec.memory(new) == ec.memory(old)
    assert len(old) - len(new) == 11 * 4


def test_two_rewrites_of_one_row_keep_the_last():
    old = stream((4, 32, 0x200000, ROWS), (4, 8, 0x200010, [8] * 8), (4, 8, 0x200010, [9] * 8))
    new, folded, _ = ec.compact(old)
    assert folded == 2 and shape(new) == [(4, 32, '0x200000')]
    assert ec.memory(new)[0x200010] == ('L32', 9)


def test_a_block_in_between_on_the_range_stops_the_fold():
    # the block in between reaches past the registry, so it stays, and the row after it may not move before it
    old = stream((4, 32, 0x200000, ROWS), (4, 4, 0x20001e, [5] * 4), (4, 8, 0x200018, [9] * 8))
    new, folded, _ = ec.compact(old)
    assert folded == 0 and new == old


def test_a_block_in_between_that_folds_itself_lets_the_next_fold():
    old = stream((4, 32, 0x200000, ROWS), (4, 4, 0x200006, [5] * 4), (4, 8, 0x200008, [9] * 8))
    new, folded, _ = ec.compact(old)
    assert folded == 2 and ec.memory(new) == ec.memory(old)
    assert [ec.memory(new)[0x200000 + k][1] for k in range(6, 16)] == [5, 5] + [9] * 8


def test_a_block_not_inside_one_stays():
    old = stream((4, 32, 0x200000, ROWS), (4, 8, 0x20001c, [9] * 8))
    assert ec.compact(old) == (old, 0, 0)


def test_zero_runs_become_zero_fill():
    data = [1] + [0] * ec.RUN + [2, 0, 0, 3] + [0] * (ec.RUN + 2)
    old = stream((4, len(data), 0xe7000, data))
    new, folded, runs = ec.compact(old)
    assert (folded, runs) == (0, 2)
    assert shape(new) == [(4, 1, '0xe7000'), (1, ec.RUN, '0xe7001'), (4, 4, '0xe7009'), (1, ec.RUN + 2, '0xe700d')]
    assert ec.memory(new) == ec.memory(old)
    assert len(new) < len(old)


def test_short_zero_runs_and_other_tags_stay():
    old = stream((4, 6, 0xe7000, [1, 0, 0, 0, 0, 2]), (1, 40, 0xe8000, []), (5, 2, 0xe4000, [0, 0, 0]))
    assert ec.compact(old) == (old, 0, 0)


def test_memory_tells_a_changed_load_apart():
    a = stream((4, 2, 0xe7000, [1, 2]), (4, 1, 0xe7000, [3]))
    b = stream((4, 1, 0xe7000, [3]), (4, 2, 0xe7000, [1, 2]))
    assert ec.memory(a) != ec.memory(b)


def test_a_stream_without_final_init_stops():
    w = HEAD + [4, 1, 0xe7000]
    with pytest.raises(SystemExit):
        ec.blocks(struct.pack('<%dI' % len(w), *w))


@pytest.mark.firmware
def test_stock_comes_out_unchanged():
    stock = os.environ.get('HX_STOMP_HXF')
    if not stock:
        pytest.skip('HX_STOMP_HXF is not set')
    data, _ = pa.load_l6ia_from_any(stock)
    assert ec.patch(data, log=lambda s: None) is data
