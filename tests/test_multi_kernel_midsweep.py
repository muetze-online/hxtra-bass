"""The kernel build.py ships (tools/sharc/nam_multi.py --mid-sweep): the tone stack's coefficients against the
RBJ formulas, and the kernel in the SHARC simulator bit for bit with that switch (tests/test_multi_kernel.py
checks the kernel without it, and only with -m nam)."""
import math

import pytest

import nam_multi

FS = 48000.0


def peak(db, hz, q):
    """RBJ peaking EQ in double precision, as (b0, b1, b2, -a1, -a2) over a0."""
    a, w = 10 ** (db / 40), 2 * math.pi * hz / FS
    al = math.sin(w) / (2 * q)
    a0 = 1 + al / a
    return [(1 + al * a) / a0, -2 * math.cos(w) / a0, (1 - al * a) / a0, 2 * math.cos(w) / a0, -(1 - al / a) / a0]


def gain(c, hz):
    """|H| of (b0, b1, b2, -a1, -a2) at hz."""
    z = complex(math.cos(2 * math.pi * hz / FS), -math.sin(2 * math.pi * hz / FS))
    return abs((c[0] + c[1] * z + c[2] * z * z) / (1 - c[3] * z - c[4] * z * z))


@pytest.mark.parametrize("k", [0.0, 0.13, 0.5, 0.77, 1.0])
@pytest.mark.parametrize("hz", [150.0, 400.0, 1234.5, 3000.0])
@pytest.mark.parametrize("q", [0, 1, 2])
def test_the_mid_band_is_an_rbj_peak(k, hz, q):
    step = int(k * 100 + 0.5)
    want = peak((step - 50) * 0.24, hz, nam_multi.MID_Q[q])
    assert nam_multi.mid_coefficients(k, hz, q) == pytest.approx(want, abs=1e-5)


def test_the_mid_frequency_is_clamped_to_its_range():
    lo, hi = nam_multi.MID_HZ
    assert nam_multi.mid_coefficients(0.9, lo / 3, 1) == nam_multi.mid_coefficients(0.9, lo, 1)
    assert nam_multi.mid_coefficients(0.9, hi * 3, 1) == nam_multi.mid_coefficients(0.9, hi, 1)


@pytest.mark.parametrize("step", [0, 1, 50, 98, 99])
def test_high_cut_is_a_butterworth_low_pass(step):
    c = nam_multi.hicut_coefficients(step)
    f0 = nam_multi.HICUT[0] * (nam_multi.HICUT[1] / nam_multi.HICUT[0]) ** (step / 99)
    assert gain(c, 0.0) == pytest.approx(1.0, abs=1e-12)
    assert 20 * math.log10(gain(c, f0)) == pytest.approx(-3.0103, abs=1e-3)
    assert (f0 == pytest.approx(2000.0)) == (step == 0) and (f0 == pytest.approx(20000.0)) == (step == 99)


def test_high_cut_at_step_100_is_off():
    assert nam_multi.hicut_coefficients(100) == [1.0, 0.0, 0.0, 0.0, 0.0]
    assert nam_multi.hicut_coefficients(101) == [1.0, 0.0, 0.0, 0.0, 0.0]


@pytest.mark.slow
@pytest.mark.parametrize("slots", [3, 1])          # 110 s and 30 s; 2 slots (70 s) only in tests/test_multi_kernel.py, without the switch
def test_the_shipped_kernel(weights, slots):
    with nam_multi.flags(["--mid-sweep"]):
        assert nam_multi.MIDQ
        asm, lay = nam_multi.build(slots)
        ok, res, _ = nam_multi.check(asm, lay, weights)
    assert ok, res
    assert res["worst"] <= 36000
    assert not nam_multi.MIDQ
