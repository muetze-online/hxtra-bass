#!/usr/bin/env python3
"""loxtra_art.py - LoXtra's logo as files: two waves cross in a blue ball, which reads as an X and as a waveform with the
strokes of an audio display between them.

usage:
  loxtra_art.py           # write docs/assets/{banner,loxtra-mark,loxtra-word,loxtra-wave,install-loxtra}.svg
  loxtra_art.py --boot    # also the boot pictures (rendered by Google Chrome, macOS): tools/splash_loxtra.png, 320x181, for the
                          # HX Stomp and HX Stomp XL, and tools/splash_loxtra_floor.png, 800x350, for the Helix Floor

The HX Stomp's boot view draws its loading bar across the picture at row 119 (docs/research/m4/boot-screen.md): the waves' axis
lies there. The Floor draws its bars and the text below the picture.
"""
import math
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'docs/assets'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
DARK, WHITE, BLUE = '#161b26', '#fff', '#0097e4'
TAGLINE = 'build your own firmware'
FONT = "Avenir Next, Jost, Century Gothic, sans-serif"

BOWL = 'M50 12A38 38 0 1 0 50 88A38 38 0 1 0 50 12Z'
LETTERS = {'l': ('M12 -50V100', 24), 'o': (BOWL, 100), 't': ('M14 -34V56A32 32 0 0 0 46 88H58M2 12H58', 58),
           'r': ('M12 100V0M12 50A38 38 0 0 1 50 12H58', 58), 'a': (BOWL + 'M88 0V100', 100)}     # centre lines, advance width
X_UNDER, X_OVER, X_WIDTH = 'M0 88C58 88 52 -38 110 -38', 'M0 -38C58 -38 52 88 110 88', 110
# In ball radii: the crest's distance from the crossing, the amplitude, the stroke, the gap at a crossing, the audio strokes' pitch and width
CREST, AMP, STROKE, GAP, PITCH, BAR = .78, .56, .235, .055, .105, .042
LEVELS = (.62, .95, .74, 1, .55, .86, .68, 1, .8, .5, .92, .7)       # the audio strokes' heights, as a level display shows them


def word(ink, under, over, ground):
    """(width, svg) of "loXtra", from y -50 to 100."""
    x, out = 0, ''
    for c in 'loxtra':
        if c == 'x':
            out += (f'<g transform="translate({x} 0)"><path d="{X_UNDER}" stroke="{under}"/><path d="{X_OVER}" stroke="{ground}" stroke-width="40"/>'
                    f'<path d="{X_OVER}" stroke="{over}"/></g>')
            w = X_WIDTH
        else:
            d, w = LETTERS[c]
            out += f'<path transform="translate({x} 0)" d="{d}" stroke="{ink}"/>'
        x += w + 13
    return x - 13, f'<g fill="none" stroke-width="24">{out}</g>'


def swell(u, far):
    """Amplitude and stroke outside the ball, fading to far with the distance u from its centre."""
    return 1 if abs(u) <= 1 else far + (1 - far) * math.exp(-((abs(u) - 1) / 1.1) ** 2)


def band(cx, cy, r, u0, u1, sign, far, more=0.0, stroke=STROKE):
    """A wave as an area; sign +1 runs down to the right through the centre; more widens it for the gap."""
    f = lambda u: sign * AMP * swell(u, far) * math.sin(math.pi / 2 * u / CREST)
    a, b, n = [], [], max(12, int((u1 - u0) * 40))
    for i in range(n + 1):
        u = u0 + (u1 - u0) * i / n
        slope = (f(u + 1e-3) - f(u - 1e-3)) / 2e-3
        length = math.hypot(1, slope)
        half = stroke / 2 * (.35 + .65 * (swell(u, far) - far) / (1 - far) if far < 1 else 1) + more
        a.append((cx + r * (u - slope / length * half), cy + r * (f(u) + half / length)))
        b.append((cx + r * (u + slope / length * half), cy + r * (f(u) - half / length)))
    return 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in a + b[::-1]) + 'Z'


def audio(cx, cy, r, u0, u1, far, colour):
    """The strokes between the waves, as high as a level display's and clear of the waves."""
    d = ''
    for k in range(math.ceil(u0 / PITCH), math.floor(u1 / PITCH) + 1):
        u = k * PITCH
        s = swell(u, far)
        room = AMP * s * abs(math.sin(math.pi / 2 * u / CREST)) - STROKE * s * .5 - .05
        h = room * LEVELS[k % len(LEVELS)]
        if h > .03:
            d += f'M{cx + r * u:.1f} {cy - r * h:.1f}V{cy + r * h:.1f}'
    return f'<path d="{d}" stroke="{colour}" stroke-width="{r * BAR:.2f}"/>'


def waves(cx, cy, r, u0, u1, far, ink, ground, strokes=True, stroke=STROKE):
    """Both waves; which one lies on top changes at every crossing."""
    path = lambda a, b, sign, more, fill: f'<path d="{band(cx, cy, r, a, b, sign, far, more, stroke)}" fill="{fill}"/>'
    out = audio(cx, cy, r, u0, u1, far, ink) if strokes else ''
    out += path(u0, u1, -1, 0, ink) + path(u0, u1, 1, GAP, ground) + path(u0, u1, 1, 0, ink)
    for k in range(-9, 10, 2):
        a, b = max(u0, 2 * CREST * k - .33), min(u1, 2 * CREST * k + .33)
        if a < b:
            out += path(a, b, -1, GAP, ground) + path(a - .02, b + .02, -1, 0, ink)
    return out


def ball(cx, cy, r, dark, name, strokes=True, stroke=STROKE):
    return (f'<clipPath id="{name}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath><circle cx="{cx}" cy="{cy}" r="{r - .4}" fill="{BLUE}"/>'
            f'<g clip-path="url(#{name})">{waves(cx, cy, r, -1.1, 1.1, 1, dark, BLUE, strokes, stroke)}</g>')


def scene(cx, cy, r, left, right, far, dark, name):
    """The waves from left to right, white outside the ball and dark in it."""
    return waves(cx, cy, r, (left - cx) / r, (right - cx) / r, far, WHITE, dark) + ball(cx, cy, r, dark, name)


def svg(w, h, body, label='', box=None):
    a11y = f' role="img" aria-label="{label}"' if label else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{box or f"0 0 {w} {h}"}"{a11y}>{body}</svg>\n'


def placed_word(x, y, width, ground):
    """The word mark, white with a blue strand, its top at y."""
    w, body = word(WHITE, WHITE, BLUE, ground)
    k = width / w
    return f'<g transform="translate({x} {y + 50 * k:.2f}) scale({k:.4f})">{body}</g>'


def text(x, y, size, fill, s, weight=500, anchor='start', font=FONT):
    return f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{s}</text>'


def files():
    w, body = word(WHITE, WHITE, BLUE, DARK)
    head = 'Futura, Jost, Century Gothic, sans-serif'
    return {
        'banner.svg': svg(1280, 400, f'<rect width="1280" height="400" fill="{DARK}"/>{scene(1030, 200, 176, 640, 1290, .3, DARK, "b")}'
                          f'{placed_word(70, 82, 510, DARK)}{text(70, 281, 30, WHITE, TAGLINE)}', 'LoXtra: build your own firmware'),
        'loxtra-mark.svg': svg(64, 64, ball(32, 32, 32, DARK, 'm', False, .27), 'LoXtra'),
        'loxtra-word.svg': svg(round(w * .3), 45, body, 'LoXtra', f'0 -50 {w} 150'),
        'loxtra-wave.svg': svg(420, 200, scene(280, 100, 92, 40, 430, .25, DARK, 'w')),
        'install-loxtra.svg': svg(640, 100, f'<rect width="640" height="100" fill="{BLUE}"/>{text(278, 63, 40, DARK, "Install LoXtra", 700, "middle", head)}'
                                  f'<path d="M458 50h38M482 34l16 16-16 16" fill="none" stroke="{DARK}" stroke-width="6"/>', 'Install LoXtra'),
    }


def boot_files():
    """{file: (width, height, svg)}, on black, as the boot screens leave the rows below."""
    def picture(w, h, body):
        return w, h, svg(w, h, f'<rect width="{w}" height="{h}" fill="#000"/>{body}')
    return {'splash_loxtra.png': picture(320, 181, f'{scene(212, 119, 56, 0, 324, .3, "#000", "s")}{placed_word(20, 9, 160, "#000")}'),
            'splash_loxtra_floor.png': picture(800, 350, f'{scene(560, 212, 126, 0, 810, .3, "#000", "f")}{placed_word(50, 28, 350, "#000")}')}


def render(w, h, body):
    """Chrome's rows of (r, g, b)."""
    import patch_splash as ps
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = pathlib.Path(tmp, 'boot.html'), pathlib.Path(tmp, 'boot.png')
        page.write_text(f'<style>body{{margin:0}}svg{{display:block}}</style>{body}')
        subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={tmp}/chrome', '--force-color-profile=srgb',
                        '--force-device-scale-factor=1', f'--window-size={w},{h}', f'--screenshot={shot}', page.as_uri()], check=True, capture_output=True)
        got_w, got_h, rows = ps.read_png(shot)
    if (got_w, got_h) != (w, h):
        raise SystemExit(f'loxtra_art.py: Chrome made {got_w}x{got_h}, not {w}x{h}')
    return rows


def main():
    for name, body in files().items():
        (ASSETS / name).write_text(body)
        print(f'[+] docs/assets/{name} ({len(body)} bytes)')
    if '--boot' in sys.argv[1:]:
        import patch_splash as ps
        for name, picture in boot_files().items():
            ps.write_png(ROOT / 'tools' / name, render(*picture))
            print(f'[+] tools/{name}')


if __name__ == '__main__':
    main()
