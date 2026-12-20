"""Deny Everything: The Cat on the Keyboard.

A program that draws ONE editorial cartoon and writes it to
/output/entry.png (or argv[1] / $OUTPUT_PATH when given).

The picture: an orange tabby sits ON the computer keyboard, caught
mid-crime, one paw still planted on the keys, wearing a wide-eyed
innocent denying look straight at the viewer. Behind it the monitor
glows with the gibberish it just typed. A speech bubble over the cat
says the denial out loud: "IT WASN'T ME." The incriminating evidence
is a keycap stuck to the cat's forehead, with one more keycap popped
loose on the desk.

Pure Python standard library only (no PIL, no network, no fonts on
disk): a tiny software rasteriser (discs, ellipses, scanline polygons,
thick lines, rounded rects, a hand-built 5x7 bitmap font) draws into
an RGB buffer, and a small PNG encoder (zlib + struct + crc32) writes
the file. Every coordinate is a fixed constant, so there is no
wall-clock time and no randomness anywhere: two runs produce
byte-identical output.

Scene, back to front: warm wall + wood desk, monitor with glowing
gibberish, keyboard with four rows of keys, the tabby sitting on it
with paws on the keys, tail curled at its side, and the speech bubble.
"""

import hashlib
import os
import struct
import sys
import zlib

W = H = 960

# --- palette (limited, punchy, editorial) ---------------------------------
WALL = (245, 223, 176)
DESK = (176, 116, 66)
DESK_LINE = (150, 94, 50)
FRAME = (38, 44, 54)
SCREEN = (14, 30, 26)
GLOW = (110, 255, 130)
GLOW_DIM = (40, 120, 60)
KEYBASE = (52, 56, 66)
KEY = (222, 224, 228)
KEY_DARK = (170, 174, 182)
KEY_PRESS = (140, 144, 152)
ORANGE = (232, 150, 60)
ORANGE_DARK = (198, 118, 40)
ORANGE_LIGHT = (248, 196, 120)
CREAM = (250, 230, 200)
INK = (34, 51, 63)
NOSE = (220, 110, 120)
BLUSH = (240, 170, 150)
EAR_IN = (220, 140, 130)
SWEAT = (140, 200, 240)
WHITE = (255, 255, 255)

SEED = 20261217  # fixed by the brief; no PRNG is used (all coords fixed)

# --- canvas -----------------------------------------------------------------
buf = bytearray(W * H * 3)


def _clip(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def hspan(y, x0, x1, c):
    """Fill one horizontal run of pixels (clipped)."""
    if y < 0 or y >= H:
        return
    x0 = _clip(x0, 0, W - 1)
    x1 = _clip(x1, 0, W - 1)
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    buf[i:(y * W + x1 + 1) * 3] = bytes(c) * (x1 - x0 + 1)


def rect(x, y, w, h, c):
    for yy in range(y, y + h):
        hspan(yy, x, x + w - 1, c)


def disc(cx, cy, r, c):
    r2 = r * r
    for dy in range(-r, r + 1):
        dx = int((r2 - dy * dy) ** 0.5)
        hspan(cy + dy, cx - dx, cx + dx, c)


def disc_o(cx, cy, r, c, oc, ow=4):
    disc(cx, cy, r + ow, oc)
    disc(cx, cy, r, c)


def ellipse(cx, cy, rx, ry, c):
    for dy in range(-ry, ry + 1):
        dx = int(rx * (1.0 - (dy * dy) / float(ry * ry)) ** 0.5)
        hspan(cy + dy, cx - dx, cx + dx, c)


def ellipse_o(cx, cy, rx, ry, c, oc, ow=4):
    ellipse(cx, cy, rx + ow, ry + ow, oc)
    ellipse(cx, cy, rx, ry, c)


def poly(pts, c):
    """Scanline fill of a polygon (half-open edge rule)."""
    ys = [p[1] for p in pts]
    ymin = max(0, min(ys))
    ymax = min(H - 1, max(ys))
    n = len(pts)
    for y in range(ymin, ymax + 1):
        xs = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                t = (y - y0) / float(y1 - y0)
                xs.append(x0 + t * (x1 - x0))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            hspan(y, int(round(xs[i])), int(round(xs[i + 1])), c)


def line(x0, y0, x1, y1, w, c):
    steps = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
    r = max(1, w // 2)
    for i in range(steps + 1):
        t = i / float(steps)
        disc(int(round(x0 + t * (x1 - x0))),
             int(round(y0 + t * (y1 - y0))), r, c)


def rrect(x, y, w, h, r, c):
    rect(x + r, y, w - 2 * r, h, c)
    rect(x, y + r, w, h - 2 * r, c)
    disc(x + r, y + r, r, c)
    disc(x + w - r, y + r, r, c)
    disc(x + r, y + h - r, r, c)
    disc(x + w - r, y + h - r, r, c)


# --- 5x7 bitmap font (only the glyphs this picture needs) -------------------
FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01110"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("11001", "11001", "10101", "10011", "10011", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "11011", "10001"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    ";": ("00000", "01100", "01100", "00000", "01100", "01100", "01000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
}


def draw_text(s, x, y, scale, c):
    cx = x
    for ch in s:
        g = FONT[ch]
        for row in range(7):
            bits = g[row]
            for col in range(5):
                if bits[col] == "1":
                    rect(cx + col * scale, y + row * scale, scale, scale, c)
        cx += 6 * scale


# --- the picture ------------------------------------------------------------
def draw():
    # wall + desk
    rect(0, 0, W, 700, WALL)
    rect(0, 700, W, 260, DESK)
    hspan(700, 0, W - 1, DESK_LINE)
    hspan(701, 0, W - 1, DESK_LINE)

    # --- monitor (behind the cat, top-left) ---
    rrect(70, 70, 520, 340, 14, FRAME)
    rect(90, 90, 480, 300, SCREEN)
    rect(310, 410, 40, 42, FRAME)          # stand
    rect(250, 450, 160, 16, FRAME)         # stand base
    # glowing gibberish the cat just typed (glow underlay, then bright)
    for line_y, text in ((130, "ASDFGHJKL;"), (205, "QWERTYUIOP"),
                         (280, "ZXCVBNM...")):
        draw_text(text, 112, line_y + 2, 5, GLOW_DIM)
        draw_text(text, 110, line_y, 5, GLOW)
    rect(424, 280, 18, 35, GLOW)           # blinking cursor block

    # --- keyboard (across the desk, bottom) ---
    rrect(60, 690, 840, 170, 14, KEYBASE)
    for row, ry in enumerate((702, 744, 786)):
        for k in range(13):
            kx = 76 + k * 62
            # the key under the cat's left paw is pressed down
            col = KEY_PRESS if (row == 0 and k == 7) else KEY
            rrect(kx, ry, 54, 32, 6, KEY_DARK)
            rrect(kx + 2, ry + 2, 50, 28, 5, col)
    # bottom row: small keys + wide spacebar
    for kx in (76, 138, 200):
        rrect(kx, 828, 54, 32, 6, KEY_DARK)
        rrect(kx + 2, 830, 50, 28, 5, KEY)
    rrect(262, 828, 336, 32, 6, KEY_DARK)
    rrect(264, 830, 332, 28, 5, KEY)
    for kx in (610, 672, 734, 796):
        rrect(kx, 828, 54, 32, 6, KEY_DARK)
        rrect(kx + 2, 830, 50, 28, 5, KEY)

    # --- tail curled at the cat's right side (behind the body) ---
    # a smooth thick curve (outline pass, then inner pass), striped
    tail_pts = [(792, 706), (826, 748), (846, 794), (846, 838), (824, 872)]
    for a, b in zip(tail_pts, tail_pts[1:]):
        line(a[0], a[1], b[0], b[1], 46, ORANGE_DARK)
    for a, b in zip(tail_pts, tail_pts[1:]):
        line(a[0], a[1], b[0], b[1], 38, ORANGE)
    # tabby stripes across the tail
    line(806, 730, 846, 762, 5, ORANGE_DARK)
    line(828, 786, 862, 812, 5, ORANGE_DARK)
    line(828, 830, 860, 852, 5, ORANGE_DARK)

    # --- the tabby, sitting ON the keyboard ---
    # body
    ellipse_o(620, 640, 195, 145, ORANGE, ORANGE_DARK, 5)
    ellipse(620, 660, 120, 110, CREAM)     # chest patch
    # front legs down to the keys
    rrect(540, 600, 44, 112, 16, ORANGE_DARK)
    rrect(544, 604, 36, 108, 13, ORANGE)
    rrect(676, 600, 44, 112, 16, ORANGE_DARK)
    rrect(680, 604, 36, 108, 13, ORANGE)
    # paws planted on the keys
    ellipse_o(562, 724, 34, 20, ORANGE_LIGHT, ORANGE_DARK, 3)
    ellipse_o(698, 724, 34, 20, ORANGE_LIGHT, ORANGE_DARK, 3)
    for px in (554, 570):
        line(px, 716, px, 732, 3, INK)
    for px in (690, 706):
        line(px, 716, px, 732, 3, INK)

    # ears: left upright, right flopped over (the guilty ear)
    poly([(525, 305), (505, 205), (600, 275)], ORANGE)
    poly([(538, 285), (528, 232), (575, 268)], EAR_IN)
    poly([(700, 295), (800, 258), (745, 332)], ORANGE)
    poly([(712, 298), (772, 272), (732, 318)], EAR_IN)
    # head
    disc_o(620, 390, 118, ORANGE, ORANGE_DARK, 5)
    # forehead tabby stripes
    line(580, 306, 575, 332, 6, ORANGE_DARK)
    line(620, 300, 620, 328, 6, ORANGE_DARK)
    line(660, 306, 665, 332, 6, ORANGE_DARK)
    # a keycap stuck to the forehead: the evidence
    rrect(583, 238, 54, 48, 8, KEY_DARK)
    rrect(585, 240, 50, 44, 8, KEY)
    draw_text("A", 603, 252, 2, INK)
    # huge wide innocent eyes, pupils up-left: caught
    disc_o(572, 385, 27, WHITE, INK, 3)
    disc_o(668, 385, 27, WHITE, INK, 3)
    disc(575, 382, 12, INK)
    disc(671, 382, 12, INK)
    disc(579, 378, 4, WHITE)
    disc(675, 378, 4, WHITE)
    # raised innocent eyebrows
    line(540, 335, 600, 322, 5, ORANGE_DARK)
    line(640, 322, 700, 335, 5, ORANGE_DARK)
    # nose + tiny strained smile
    poly([(606, 428), (634, 428), (620, 444)], NOSE)
    line(620, 444, 620, 460, 3, INK)
    line(596, 462, 644, 462, 4, INK)
    line(596, 462, 590, 455, 4, INK)
    line(644, 462, 650, 455, 4, INK)
    # blush of pure innocence
    ellipse(520, 440, 18, 10, BLUSH)
    ellipse(720, 440, 18, 10, BLUSH)
    # whiskers
    line(510, 420, 450, 405, 3, INK)
    line(510, 440, 448, 440, 3, INK)
    line(510, 460, 452, 475, 3, INK)
    line(730, 420, 790, 405, 3, INK)
    line(730, 440, 792, 440, 3, INK)
    line(730, 460, 788, 475, 3, INK)
    # nervous sweat drop
    poly([(770, 278), (758, 300), (782, 300)], SWEAT)
    disc(770, 300, 12, SWEAT)
    disc(766, 296, 3, WHITE)

    # --- a second keycap popped loose on the desk ---
    rrect(828, 888, 48, 42, 8, KEY_DARK)
    rrect(830, 886, 44, 38, 7, KEY)
    draw_text("X", 845, 896, 2, INK)

    # --- speech bubble: the denial, in the cat's own words ---
    poly([(700, 220), (660, 272), (760, 220)], INK)
    poly([(710, 212), (672, 258), (748, 212)], WHITE)
    rrect(600, 60, 330, 160, 26, INK)
    rrect(606, 66, 318, 148, 22, WHITE)
    draw_text("IT WASN'T", 640, 92, 5, INK)
    draw_text("ME.", 640, 132, 5, INK)


# --- PNG encoder (stdlib only) ------------------------------------------------
def png_bytes():
    raw = bytearray()
    for y in range(H):
        raw.append(0)  # filter: none
        raw += buf[y * W * 3:(y + 1) * W * 3]

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    out = None
    if len(sys.argv) > 1:
        out = sys.argv[1]
    else:
        out = os.environ.get("OUTPUT_PATH", "/output/entry.png")
    draw()
    data = png_bytes()
    d = os.path.dirname(out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    print("wrote %s %d bytes sha256=%s" % (
        out, len(data), hashlib.sha256(data).hexdigest()))


if __name__ == "__main__":
    main()
