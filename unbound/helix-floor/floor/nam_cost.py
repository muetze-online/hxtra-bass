"""The lowest DSP cost a build may declare for each NAM block: what the block measures on a Floor.

The Floor admits a preset while 1500 + its blocks' declared costs <= 9000 a DSP (FINDINGS.md, "Per-DSP budget");
about 100 units are 1% of a DSP's time. That check is the only thing that keeps a DSP from being overloaded, and an
overloaded DSP plays on while the screen and USB stop answering until a power cycle (FINDINGS.md, 2026-11-06). So a
cost declared below what the block really takes switches the protection off without a word: a build with 2700 for
the NAM block let two running NAM blocks and a boost onto one DSP (7,409 counted, about 97 to 100% real), and the
Floor stopped answering when one was removed (issue #21; the same preset counts 9,209 at 3600 and is refused).

So stage_main and build_floor2 refuse a cost below the block's measured share, for the kernel layout being built.
NAM_COST_UNSAFE=1 builds it anyway, for an experiment (a cost bracket, a reproduction of #21), with a warning.

The figures are cycles a call, median, measured on a unit with the meter images:
  NAM A2 Lite, default layout   52,800  savedadodo's unit, 2026-11-07 (FINDINGS.md: NOMASK and GATHER2, 35%)
  NAM A2 Lite, NAM_PAIR=1       47,430  2026-11-29 (stage_main.py's note; 47,168 on 2026-11-11)
  NAM Lite 16 / NAM Lite 14     40,665 / 37,340  2026-11-29, same image
  NAM Pedal                      9,888  2026-11-18 (README.md)
  NAM Full build's Lite kernels (image L: PAIR + NOSENT, fn6_relink's placement), meter image on a Floor, 2026-12-16:
    NAM A2 Lite 47,752 (slot 1 alone; 47,496 to 47,528 with two running), NAM Lite 16 41,404, NAM Lite 14 38,128
    (the Lite beside the Full on DSP 0 is 1.5 to 3 % faster; image L is the slower, so it sets the floor)
A floor is that share of the 150,000-cycle block in units, rounded up. It is the kernel call alone, typical, on one
unit: the shipped costs (3600, 3250, 2800, 2575, 750) stay a little above it, and should. A floor is a lower bound,
not a cost to ship: build with the tested cost (TESTED). A new measurement on a unit (a faster kernel, another block)
goes into CYCLES, with its date and source in the table above, and a newly tested cost into TESTED.
"""
import math
import os
import sys

BLOCK_CYCLES = 150_000                      # 16 samples at 48 kHz on the 450 MHz SHARC
UNITS = 10_000                              # a whole DSP in Table 1 units (100 = 1%)
CYCLES = {"default": {"NAM_DSP_COST": 52_800},
          "pair": {"NAM_DSP_COST": 47_430, "NAM_LITE16_COST": 40_665, "NAM_LITE14_COST": 37_340, "NAM_PEDAL_COST": 9_888},
          "full": {"NAM_DSP_COST": 47_752, "NAM_LITE16_COST": 41_404, "NAM_LITE14_COST": 38_128}}
# the cost each block has been run at on a Floor, per kernel layout (3250 for PAIR: two-hour soaks, FINDINGS.md; the
# NAM Full build's Lite: 3250 / 2800 / 2575 on a Floor, 2026-12-16, with the A2 Lite's DSP 0 at the budget cap)
TESTED = {"default": {"NAM_DSP_COST": 3600},
          "pair": {"NAM_DSP_COST": 3250, "NAM_LITE16_COST": 2800, "NAM_LITE14_COST": 2575, "NAM_PEDAL_COST": 750},
          "full": {"NAM_DSP_COST": 3250, "NAM_LITE16_COST": 2800, "NAM_LITE14_COST": 2575}}
# stage_main.py takes its default costs from here, so the guard checks what a build without these variables writes
DEFAULTS = {"NAM_DSP_COST": 3600, "NAM_LITE16_COST": 2800, "NAM_LITE14_COST": 2575, "NAM_PEDAL_COST": 750}
# a NAM Full build's NAM A2 Lite is the kernel image L measures (CYCLES "full"): its tested cost is the builder's 3250
FULL_DEFAULTS = dict(DEFAULTS, NAM_DSP_COST=3250)
KERNELS = {"default": "the default kernel layout (no NAM_PAIR=1)", "pair": "the NAM_PAIR=1 kernel layout",
           "full": "the NAM Full build's Lite kernel layout (image L: PAIR + NOSENT)"}
BLOCKS = {"NAM_DSP_COST": "NAM A2 Lite", "NAM_LITE16_COST": "NAM Lite 16", "NAM_LITE14_COST": "NAM Lite 14",
          "NAM_PEDAL_COST": "NAM Pedal"}
OVERRIDE = "NAM_COST_UNSAFE"


def full_lite(env):
    """A NAM Full build with its Lite kernels (release or debug profile): NAM_FULL, NAM_FN6A and the Lite pool. The
    Full-only fallback (NAM_FN_FULL_ONLY=1) has no pool, so it keeps the default layout and costs."""
    return env.get("NAM_FULL") == "1" and env.get("NAM_FN6A") == "1" and env.get("NAM_LITE_POOL") == "1" and \
        env.get("NAM_FN_FULL_ONLY") != "1"


def layout(env):
    # From the build's environment, not from the kernel in the image: build_floor2 and the browser builder run every
    # stage with one environment, so the two agree. Stages run by hand with different environments are not covered.
    # A NAM Full build drops NAM_PAIR (its Lite kernels are built in the images steps with PAIR + NOSENT).
    return "full" if full_lite(env) else "pair" if env.get("NAM_PAIR") == "1" else "default"


def default(var, env):
    """The cost a build without `var` set writes: DEFAULTS', the NAM Full build's A2 Lite FULL_DEFAULTS'."""
    return (FULL_DEFAULTS if layout(env) == "full" else DEFAULTS)[var]


def built(env):
    """The cost variables of the blocks this build has. A NAM Full build has the NAM A2 Lite, NAM Lite 16 and NAM Lite 14
    (its NAM Pedal block has no measurement yet)."""
    if layout(env) == "full":
        return ["NAM_DSP_COST", "NAM_LITE16_COST", "NAM_LITE14_COST"]
    return ["NAM_DSP_COST"] + (["NAM_PEDAL_COST"] if env.get("NAM_PEDAL") == "1" else []) + \
        (["NAM_LITE16_COST", "NAM_LITE14_COST"] if env.get("NAM_LAYERS") == "1" else [])


def floor(var, env):
    """The lowest cost `var` may have in this build, or None when the block was never measured on this layout."""
    cycles = CYCLES[layout(env)].get(var)
    return None if cycles is None else math.ceil(cycles * UNITS / BLOCK_CYCLES)


def problems(env):
    """One plain sentence for each block this build would count cheaper than it measures."""
    out = []
    for var in built(env):
        cost, low = int(env.get(var, default(var, env))), floor(var, env)
        if low is not None and cost < low:
            tested = TESTED[layout(env)].get(var)
            kernel = KERNELS[layout(env)]
            out.append(f"{var}={cost} counts a {BLOCKS[var]} block cheaper than it measures on a Floor with {kernel}: "
                       f"{CYCLES[layout(env)][var]:,} cycles a call is {low} units. {low} is a lower bound (the kernel call "
                       f"alone, typical, on one unit), not a tested cost"
                       + (f"; the cost tested on a Floor for this layout is {tested}." if tested else ".")
                       + (f" The default is {default(var, env)}." if default(var, env) >= low else "")
                       + " If this block measures differently now, update CYCLES in nam_cost.py with the new measurement.")
    return out


def check(env=None, out=None):
    """Stop a build that declares a NAM block cheaper than it measures, unless NAM_COST_UNSAFE=1."""
    env, out = os.environ if env is None else env, sys.stderr if out is None else out
    bad = problems(env)
    if not bad:
        return
    why = ("The Floor's own budget would then let presets overload a DSP: audio plays on, but the screen and USB stop "
           "answering until a power cycle (issue #21).")
    if env.get(OVERRIDE) == "1":
        print("WARNING, " + OVERRIDE + "=1: " + " ".join(bad) + " " + why + " Not an image to play through.", file=out)
        return
    sys.exit("\n".join(bad) + "\n" + why + f"\nFor an experiment, set {OVERRIDE}=1 to build it anyway.")


if __name__ == "__main__":
    check()
    print("costs: " + ", ".join(f"{BLOCKS[v]} {os.environ.get(v, default(v, os.environ))} (floor {floor(v, os.environ)})"
                                for v in built(os.environ)))
