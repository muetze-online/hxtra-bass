"""ssim's number helpers, and the flow of a program in internal RAM and in DDR2 (VISA)."""
import json
from pathlib import Path

import pytest

import sasm
import ssim


@pytest.mark.parametrize("x", [0.0, 1.0, -2.5, 0.1, 1e-30, 3.4e38])
def test_f2b_b2f_round_trip(x):
    assert ssim.f2b(ssim.b2f(ssim.f2b(x))) == ssim.f2b(x)


def test_f2b_overflow_is_infinity():
    assert ssim.f2b(1e300) == 0x7F800000
    assert ssim.f2b(-1e300) == 0xFF800000


def test_ftz_flushes_denormals_keeping_sign():
    assert ssim.ftz(0x00000001) == 0
    assert ssim.ftz(0x80000001) == 0x80000000
    assert ssim.ftz(0x3F800000) == 0x3F800000


@pytest.mark.parametrize("v, n", [(0, 32), (1, 31), (0x80000000, 0), (0x00010000, 15)])
def test_clz32(v, n):
    assert ssim.clz32(v) == n


@pytest.mark.parametrize("v, bits, want", [(0x7F, 8, 127), (0x80, 8, -128), (0xFFFF, 16, -1)])
def test_sx(v, bits, want):
    assert ssim.sx(v, bits) == want


def test_recips_is_close_to_one_over_x():
    for x in (1.0, 1.5, 3.0, 100.0, -0.25):
        r = ssim.b2f(ssim.recips_hw(ssim.f2b(x)))
        assert r == pytest.approx(1 / x, rel=1 / 128)


# a counted loop with a call and a delayed call in it, then a delayed jump: R0..R3 count what ran
FLOW = """
.section pm {at:#x}
    R0 = 0;
    R1 = 0;
    R2 = 0;
    R3 = 0;
    LCNTR = 5, DO last UNTIL LCE;
    CALL sub;
    CALL sub (DB);
    R0 = R0 + 1;
    R0 = R0 + 1;
    R1 = R1 + 1;
    NOP;
    NOP;
last:
    R1 = R1 + 1;
    JUMP done (DB);
    R2 = R2 + 1;
    R2 = R2 + 1;
    R3 = R3 + 1;
done:
    RTS;
sub:
    R2 = R2 + 1;
    RTS;
"""


@pytest.mark.parametrize("blocks", (False, True))
@pytest.mark.parametrize("at", (0x90000, sasm.DDR_VISA), ids=("on-chip", "ddr2"))
def test_loop_call_and_delayed_branches(monkeypatch, at, blocks):
    """In DDR2 an instruction takes three addresses: the loop's end, the return addresses and the delay slots count by them."""
    monkeypatch.setattr(ssim, "BLOCKS", blocks)
    s = ssim.Sim()
    s.load(sasm.assemble(FLOW.format(at=at))[0])
    s.call(at, limit=1000)
    assert s.u[:4] == [10, 10, 12, 0]
