#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard - entry program.

Draws one funny picture, Not Me!, with a small signed-distance
rasteriser in pure Python (no dependencies), and writes it to
/output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png).
Deterministic: two runs produce byte-identical PNG files.
The gibberish on the monitor screen is part of the joke itself.
"""
import math, os, struct, zlib

W = H = 1024

# ---------- tiny PNG writer ----------
def png_write(path, w, h, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    blob = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(blob)

# ---------- canvas with smooth shapes ----------
class Canvas:
    def __init__(self, w, h, top, bottom):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)
        for y in range(h):
            t = y / (h - 1)
            r = int(top[0] + (bottom[0] - top[0]) * t)
            g = int(top[1] + (bottom[1] - top[1]) * t)
            b = int(top[2] + (bottom[2] - top[2]) * t)
            row = y * w * 3
            for x in range(w):
                i = row + x * 3
                self.px[i], self.px[i + 1], self.px[i + 2] = r, g, b

    def blend(self, x, y, color, a):
        if 0 <= x < self.w and 0 <= y < self.h and a > 0.0:
            i = (y * self.w + x) * 3
            ia = 1.0 - a
            self.px[i] = int(self.px[i] * ia + color[0] * a)
            self.px[i + 1] = int(self.px[i + 1] * ia + color[1] * a)
            self.px[i + 2] = int(self.px[i + 2] * ia + color[2] * a)

    def _fill(self, bbox, dist, color):
        x0, y0, x1, y1 = bbox
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                d = dist(x, y)
                a = 0.5 - d
                if a > 0.0:
                    self.blend(x, y, color, min(1.0, a))

    def rect(self, x0, y0, x1, y1, color):
        for y in range(max(0, int(y0)), min(self.h, int(y1))):
            row = y * self.w * 3
            for x in range(max(0, int(x0)), min(self.w, int(x1))):
                i = row + x * 3
                self.px[i], self.px[i + 1], self.px[i + 2] = color

    def circle(self, cx, cy, r, color):
        self._fill((int(cx - r - 2), int(cy - r - 2), int(cx + r + 3), int(cy + r + 3)),
                   lambda x, y: math.hypot(x - cx, y - cy) - r, color)

    def ring(self, cx, cy, r, wdt, color):
        self._fill((int(cx - r - wdt), int(cy - r - wdt), int(cx + r + wdt + 1), int(cy + r + wdt + 1)),
                   lambda x, y: abs(math.hypot(x - cx, y - cy) - r) - wdt / 2, color)

    def ellipse(self, cx, cy, rx, ry, color):
        m = max(rx, ry)
        self._fill((int(cx - rx - 2), int(cy - ry - 2), int(cx + rx + 3), int(cy + ry + 3)),
                   lambda x, y: (math.hypot((x - cx) / rx, (y - cy) / ry) - 1.0) * m, color)

    def ellipse_ring(self, cx, cy, rx, ry, wdt, color):
        m = max(rx, ry)
        self._fill((int(cx - rx - wdt), int(cy - ry - wdt), int(cx + rx + wdt + 1), int(cy + ry + wdt + 1)),
                   lambda x, y: abs(math.hypot((x - cx) / rx, (y - cy) / ry) - 1.0) * m - wdt / 2, color)

    def triangle(self, p1, p2, p3, color):
        def sd(x, y):
            def seg(px, py, ax, ay, bx, by):
                vx, vy = px - ax, py - ay
                wx, wy = bx - ax, by - ay
                t = max(0.0, min(1.0, (vx * wx + vy * wy) / (wx * wx + wy * wy)))
                return math.hypot(vx - wx * t, vy - wy * t)
            d = min(seg(x, y, *p1, *p2), seg(x, y, *p2, *p3), seg(x, y, *p3, *p1))
            s = ((p2[0] - p1[0]) * (y - p1[1]) - (p2[1] - p1[1]) * (x - p1[0]))
            s2 = ((p3[0] - p2[0]) * (y - p2[1]) - (p3[1] - p2[1]) * (x - p2[0]))
            s3 = ((p1[0] - p3[0]) * (y - p3[1]) - (p1[1] - p3[1]) * (x - p3[0]))
            inside = (s >= 0 and s2 >= 0 and s3 >= 0) or (s <= 0 and s2 <= 0 and s3 <= 0)
            return -d if inside else d
        xs = [p1[0], p2[0], p3[0]]; ys = [p1[1], p2[1], p3[1]]
        self._fill((int(min(xs) - 2), int(min(ys) - 2), int(max(xs) + 3), int(max(ys) + 3)), sd, color)

    def rrect(self, x0, y0, x1, y1, r, color):
        def sd(x, y):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
            qx, qy = abs(x - cx) - (hx - r), abs(y - cy) - (hy - r)
            return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
        self._fill((x0 - 2, y0 - 2, x1 + 3, y1 + 3), sd, color)

    def line(self, x1, y1, x2, y2, wdt, color):
        def sd(x, y):
            vx, vy = x - x1, y - y1
            wx, wy = x2 - x1, y2 - y1
            t = max(0.0, min(1.0, (vx * wx + vy * wy) / (wx * wx + wy * wy)))
            return math.hypot(vx - wx * t, vy - wy * t) - wdt / 2
        self._fill((int(min(x1, x2) - wdt), int(min(y1, y2) - wdt),
                    int(max(x1, x2) + wdt + 1), int(max(y1, y2) + wdt + 1)), sd, color)

    def arc(self, cx, cy, r, a0, a1, wdt, color):
        steps = max(8, int(abs(a1 - a0) * r / 6))
        pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / steps),
                cy + r * math.sin(a0 + (a1 - a0) * i / steps)) for i in range(steps + 1)]
        for i in range(steps):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], wdt, color)

# palette: warm room, glowing screen, orange tabby
INK = (52, 40, 44)
CREAM = (255, 246, 226)
ORANGE = (244, 150, 62); ORANGE_D = (214, 108, 36); ORANGE_L = (252, 198, 132)
PINK = (246, 150, 158); PINK_D = (224, 102, 118)
WHITE = (255, 252, 246)
RED = (222, 62, 52); GOLD = (246, 190, 64); GOLD_D = (214, 150, 34)
NAVY = (34, 44, 66); SCREEN = (24, 92, 96); SCREEN_L = (38, 122, 124)
GLOW = (168, 255, 196); GLOW_Y = (255, 232, 140)
KEY = (244, 238, 226); KEY_D = (206, 198, 182); BOARD = (58, 58, 74)

# ---------- 5x7 bitmap font for the screen gibberish ----------
FONT = {
"A":".###./#...#/#...#/#####/#...#/#...#/#...#",
"B":"####./#...#/#...#/####./#...#/#...#/####.",
"C":".####/#..../#..../#..../#..../#..../.####",
"D":"####./#...#/#...#/#...#/#...#/#...#/####.",
"E":"#####/#..../#..../####./#..../#..../#####",
"F":"#####/#..../#..../####./#..../#..../#....",
"G":".####/#..../#..../#.###/#...#/#...#/.###.",
"H":"#...#/#...#/#...#/#####/#...#/#...#/#...#",
"I":".###./..#../..#../..#../..#../..#../.###.",
"J":"..###/...#./...#./...#./...#./#..#./.##..",
"K":"#...#/#..#./#.#../##.../#.#../#..#./#...#",
"L":"#..../#..../#..../#..../#..../#..../#####",
"M":"#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
"N":"#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
"O":".###./#...#/#...#/#...#/#...#/#...#/.###.",
"P":"####./#...#/#...#/####./#..../#..../#....",
"Q":".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
"R":"####./#...#/#...#/####./#.#../#..#./#...#",
"S":".####/#..../#..../.###./....#/....#/####.",
"T":"#####/..#../..#../..#../..#../..#../..#..",
"U":"#...#/#...#/#...#/#...#/#...#/#...#/.###.",
"V":"#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
"W":"#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
"X":"#...#/.#.#./..#../..#../..#../.#.#./#...#",
"Y":"#...#/#...#/.#.#./..#../..#../..#../..#..",
"Z":"#####/....#/...#./..#../.#.../#..../#####",
"0":".###./#..##/#.#.#/##..#/#...#/#...#/.###.",
"1":"..#../.##../..#../..#../..#../..#../.###.",
"2":".###./#...#/....#/...#./..#../.#.../#####",
"3":"####./....#/....#/.###./....#/....#/####.",
"4":"...#./..##./.#.#./#..#./#####/...#./...#.",
"5":"#####/#..../####./....#/....#/#...#/.###.",
"6":".###./#..../#..../####./#...#/#...#/.###.",
"7":"#####/....#/...#./..#../..#../..#../..#..",
"8":".###./#...#/#...#/.###./#...#/#...#/.###.",
"9":".###./#...#/#...#/.####/....#/....#/.###.",
"!":"..#../..#../..#../..#../..#../...../..#..",
"?":".###./#...#/....#/...#./..#../...../..#..",
"'":"..#../..#../.#.../...../...../...../.....",
".":"...../...../...../...../...../...../..#..",
";":"...../..#../..#../...../..#../..#../.#...",
":":"...../..#../..#../...../..#../..#../.....",
"-":"...../...../...../#####/...../...../.....",
"=":"...../...../#####/...../#####/...../.....",
"/":"....#/....#/...#./..#../.#.../#..../#....",
" ":"...../...../...../...../...../...../.....",
}

def text_w(s, scale):
    return len(s) * 6 * scale - scale

def draw_text(c, x, y, s, scale, color):
    # blocky monospace letters, exactly like typed terminal gibberish
    for ch in s.upper():
        glyph = FONT.get(ch, FONT[" "]).split("/")
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "#":
                    c.rect(x + gx * scale, y + gy * scale,
                           x + (gx + 1) * scale - 1, y + (gy + 1) * scale - 1, color)
        x += 6 * scale

def draw_text_centred(c, cx, y, s, scale, color):
    draw_text(c, cx - text_w(s, scale) // 2, y, s, scale, color)

# ---------- shared props ----------
def draw_monitor(c, x0, y0, x1, y1, lines, scale=6, line_gap=62):
    # dark frame, glowing screen, window dots, gibberish lines
    c.rrect(x0, y0, x1, y1, 34, NAVY)
    c.rrect(x0 + 26, y0 + 26, x1 - 26, y1 - 26, 22, SCREEN)
    c.rrect(x0 + 26, y0 + 26, x1 - 26, y0 + 78, 22, SCREEN_L)
    for i, col in enumerate((RED, GOLD, GLOW)):
        c.circle(x0 + 66 + i * 44, y0 + 52, 14, col)
    y = y0 + 104
    for s, col in lines:
        draw_text(c, x0 + 56, y, s, scale, col)
        y += line_gap
    # blinking cursor block after the last typed line
    c.rect(x0 + 56, y - line_gap + 8 * scale, x0 + 56 + 5 * scale, y - line_gap + 9 * scale, GLOW_Y)

def draw_keyboard(c, x0, y0, x1, y1, hot=(), letters=True):
    # chunky close-up keyboard: dark base, cream keys, spacebar
    c.rrect(x0, y0 + 14, x1, y1, 36, (40, 40, 54))
    c.rrect(x0, y0, x1, y1 - 14, 36, BOARD)
    rows = ["QWERTYUIOP", "ASDFGHJKL;", "ZXCVBNM,.?"]
    kw = (x1 - x0 - 70) / 10.0
    kh = (y1 - y0 - 110) / 3.0
    for r, row in enumerate(rows):
        for i, ch in enumerate(row):
            kx = x0 + 35 + i * kw + (14 if r == 1 else 28 if r == 2 else 0)
            ky = y0 + 26 + r * kh
            col = GOLD if (r, i) in hot else KEY
            c.rrect(int(kx), int(ky), int(kx + kw - 12), int(ky + kh - 14), 12, KEY_D)
            c.rrect(int(kx), int(ky - 5), int(kx + kw - 12), int(ky + kh - 19), 12, col)
            if letters:
                draw_text_centred(c, int(kx + (kw - 12) / 2), int(ky + kh / 2 - 16), ch, 4, INK)
    # wide spacebar along the bottom edge
    sy = y1 - 72
    c.rrect(int(x0 + 220), sy, int(x1 - 220), sy + 44, 14, KEY_D)
    c.rrect(int(x0 + 220), sy - 5, int(x1 - 220), sy + 39, 14, KEY)

def speech_bubble(c, x0, y0, x1, y1, tail_x, tail_y, s, scale=8):
    # white denial bubble with a tail pointing at the guilty cat
    c.triangle(((x0 + x1) / 2 - 34, y1 - 8), ((x0 + x1) / 2 + 40, y1 - 8), (tail_x, tail_y), INK)
    c.triangle(((x0 + x1) / 2 - 24, y1 - 14), ((x0 + x1) / 2 + 30, y1 - 14), (tail_x, tail_y - 6), WHITE)
    c.rrect(x0 - 7, y0 - 7, x1 + 7, y1 + 7, 40, INK)
    c.rrect(x0, y0, x1, y1, 36, WHITE)
    draw_text_centred(c, (x0 + x1) // 2, (y0 + y1) // 2 - 7 * scale // 2, s, scale, INK)

def paw_on_keys(c, px, py, s=1.0):
    # one guilty paw planted flat on the keys, toes spread wide
    for dx in (-58, -20, 20, 58):
        c.ellipse(px + dx * s, py - 44 * s, 30 * s, 40 * s, ORANGE)
    c.ellipse(px, py, 96 * s, 66 * s, ORANGE)
    c.ellipse(px, py + 14 * s, 66 * s, 40 * s, ORANGE_L)
    for dx in (-39, 0, 39):
        c.line(px + dx * s, py - 62 * s, px + dx * s, py - 18 * s, 9 * s, ORANGE_D)

def raised_paw(c, px, py, s=1.0):
    # the other paw held up in denial, pink pads facing the viewer
    c.ellipse(px, py, 72 * s, 84 * s, ORANGE)
    for dx, dy in ((-52, -66), (-18, -84), (18, -84), (52, -66)):
        c.ellipse(px + dx * s, py + dy * s, 21 * s, 27 * s, ORANGE)
        c.ellipse(px + dx * s, py + dy * s + 4 * s, 12 * s, 16 * s, PINK)
    c.ellipse(px, py + 22 * s, 38 * s, 32 * s, PINK)
    c.ellipse(px, py + 12 * s, 22 * s, 18 * s, PINK_D)

def draw_cat(c, hx, hy, s, look=(-1, -1), tail=True):
    # sitting orange tabby: body loaf, huge head, innocent face.
    # Pupils look away from the crime; brows are raised in denial.
    # tail curling round the side onto the keyboard
    if tail:
        c.arc(hx + 215 * s, hy + 300 * s, 190 * s, -0.4, 2.2, 52 * s, ORANGE_D)
        c.arc(hx + 215 * s, hy + 300 * s, 190 * s, -0.4, 2.2, 36 * s, ORANGE)
    # body sitting upright on the keyboard
    c.ellipse(hx, hy + 290 * s, 238 * s, 215 * s, ORANGE)
    c.ellipse(hx, hy + 330 * s, 150 * s, 165 * s, ORANGE_L)
    # ears, slightly flattened like a cat that has been caught
    c.triangle((hx - 132 * s, hy - 88 * s), (hx - 176 * s, hy - 232 * s), (hx - 30 * s, hy - 150 * s), ORANGE)
    c.triangle((hx + 132 * s, hy - 88 * s), (hx + 176 * s, hy - 232 * s), (hx + 30 * s, hy - 150 * s), ORANGE)
    c.triangle((hx - 122 * s, hy - 108 * s), (hx - 148 * s, hy - 198 * s), (hx - 52 * s, hy - 142 * s), PINK)
    c.triangle((hx + 122 * s, hy - 108 * s), (hx + 148 * s, hy - 198 * s), (hx + 52 * s, hy - 142 * s), PINK)
    # big round head
    c.circle(hx, hy, 178 * s, ORANGE)
    c.ellipse(hx, hy + 76 * s, 118 * s, 86 * s, ORANGE_L)
    for dx in (-58, 0, 58):
        c.line(hx + dx * s, hy - 172 * s, hx + dx * 0.8 * s, hy - 122 * s, 18 * s, ORANGE_D)
    # raised innocent eyebrows, high above the eyes
    c.arc(hx - 72 * s, hy - 52 * s, 48 * s, 3.55, 5.85, 14 * s, ORANGE_D)
    c.arc(hx + 72 * s, hy - 52 * s, 48 * s, 3.55, 5.85, 14 * s, ORANGE_D)
    # huge wide eyes, pupils slid sideways away from the evidence
    for side in (-1, 1):
        ex = hx + side * 72 * s
        c.ellipse(ex, hy - 6 * s, 47 * s, 56 * s, WHITE)
        c.ellipse_ring(ex, hy - 6 * s, 47 * s, 56 * s, 7 * s, INK)
        px = ex + look[0] * 20 * s
        py = hy - 6 * s + look[1] * 16 * s
        c.circle(px, py, 21 * s, INK)
        c.circle(px - 7 * s, py - 8 * s, 7 * s, WHITE)
    # blush, nose and a tiny flat "who, me?" mouth
    c.ellipse(hx - 126 * s, hy + 58 * s, 34 * s, 20 * s, PINK)
    c.ellipse(hx + 126 * s, hy + 58 * s, 34 * s, 20 * s, PINK)
    c.triangle((hx - 19 * s, hy + 42 * s), (hx + 19 * s, hy + 42 * s), (hx, hy + 64 * s), PINK_D)
    c.line(hx - 30 * s, hy + 96 * s, hx + 30 * s, hy + 96 * s, 12 * s, INK)
    c.line(hx - 30 * s, hy + 96 * s, hx - 42 * s, hy + 86 * s, 10 * s, INK)
    c.line(hx + 30 * s, hy + 96 * s, hx + 42 * s, hy + 86 * s, 10 * s, INK)
    # whiskers stiff with alarm
    for side in (-1, 1):
        for i, dy in enumerate((-14, 8, 30)):
            c.line(hx + side * 104 * s, hy + (44 + dy) * s,
                   hx + side * 222 * s, hy + (30 + dy + i * 14) * s, 7 * s, WHITE)


def scene(c):
    # desk surface under everything
    c.rrect(-10, 640, 1034, 1034, 4, (168, 116, 84))
    c.line(0, 640, 1024, 640, 8, (142, 94, 64))
    # monitor on the right, gibberish clearly readable beside the cat
    draw_monitor(c, 452, 52, 976, 566, [
        ("ASDFJKL;", GLOW),
        ("QWERTY!!", GLOW),
        ("ZXCVBNM;", GLOW),
        ("MEOW;;;;", GLOW_Y),
    ], scale=8, line_gap=78)
    # keyboard across the whole foreground
    draw_keyboard(c, 36, 714, 988, 990, hot=((0, 6), (0, 7), (1, 6), (1, 7), (2, 7)))
    # cat caught on the left, head turned to the viewer
    draw_cat(c, 296, 462, 1.0, look=(-1, -1), tail=False)
    # speech bubble denial, top left
    speech_bubble(c, 36, 40, 414, 172, 300, 292, "NOT ME!", scale=8)
    # long guilty arm stretched right across to the keys
    c.line(420, 648, 630, 800, 82, ORANGE)
    paw_on_keys(c, 658, 844, 1.05)
    # other paw up in a stop gesture
    c.line(196, 650, 116, 566, 78, ORANGE)
    raised_paw(c, 104, 508, 0.95)
    # hind foot splayed on the keyboard
    c.ellipse(150, 926, 90, 46, ORANGE)
    for dx in (-40, 0, 40):
        c.line(150 + dx, 902, 150 + dx, 930, 9, ORANGE_D)

def main():
    c = Canvas(W, H, (255, 231, 196), (250, 205, 162))
    scene(c)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    png_write(os.path.join(out_dir, "entry.png"), W, H, c.px)

if __name__ == "__main__":
    main()
