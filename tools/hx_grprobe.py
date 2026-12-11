#!/usr/bin/env python3
"""hx_grprobe.py - reads the GR probe of a test build (HX_GR_PROBE=1, src/m4/gr_probe.s): the stock gain-reduction events of the
selected block, as the HX Stomp's parameter map publishes them. HX Edit must be closed.

    python3 tools/hx_grprobe.py [--every S] [--count N]     one line a reply: step, subscriptions, callbacks, the values in dB
"""
import argparse
import struct
import sys
import time

import hx_ctl
import usb_commands

CMD = usb_commands.by_feature()['gr_probe']
NAMES = ('?', 'GainEvent/Low', 'Mid', 'High', '4')


def decode(blob):
    b = bytes(blob)
    if b[:4] != b'GRPB':
        raise SystemExit('gr_probe: no probe data in the reply (a build without HX_GR_PROBE=1?): %r' % b[:16])
    w = struct.unpack_from('<8I', b, 0)
    vals = struct.unpack_from('<5f', b, 32)
    counts = struct.unpack_from('<5I', b, 52)
    cb, last = struct.unpack_from('<2I', b, 72)
    knobs = [struct.unpack_from('<iI4s', b, 0x60 + 12 * i) for i in range((len(b) - 0x60) // 12)]
    return {'calls': w[1], 'id': w[2], 'step': struct.unpack('<i', struct.pack('<I', w[3]))[0], 'handle': w[4],
            'subs': w[5], 'model': w[6], 'us': w[7], 'values': vals, 'counts': counts, 'callbacks': cb, 'last': last, 'knobs': knobs}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--every', type=float, default=0.5)
    ap.add_argument('--count', type=int, default=1)
    ap.add_argument('--knobs', action='store_true', help="also the block's parameters 0..9 as the knob drawer's getter reads them")
    a = ap.parse_args()
    ctl = hx_ctl.HxCtl(timeout=5.0)
    for k in range(a.count):
        d = decode(ctl.ed.request(CMD, timeout=5))
        v = ' '.join('%s=%.2f(%d)' % (NAMES[i], d['values'][i], d['counts'][i]) for i in range(5) if d['counts'][i])
        print('%.3f id=%d step=%d handle=%#x model=%d subs=%d cb=%d %s' % (
            d['us'] / 1e6, d['id'], d['step'], d['handle'], d['model'], d['subs'], d['callbacks'], v), flush=True)
        if a.knobs:
            for i, (st, w0, w1) in enumerate(d['knobs']):
                print('  knob %d: status %d, req+0xc %#010x, req+0x10 %s = %#010x / %g' % (
                    i, st, w0, w1.hex(), struct.unpack('<I', w1)[0], struct.unpack('<f', w1)[0]), flush=True)
        if k + 1 < a.count:
            time.sleep(a.every)


if __name__ == '__main__':
    sys.exit(main())
