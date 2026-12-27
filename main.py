#!/usr/bin/env python3
"""One picture, drawn entirely with code: a lone penguin works the night
shift at a tiny lighthouse, keeping the lamp lit for sleepy boats.

The gag is scale. The lighthouse is far too small for its keeper, so the
penguin stands outside on the rock in a nightcap and scarf, one flipper
stretched all the way up to crank the lamp by hand, the other holding a
steaming mug of cocoa to stay awake. His eyelids are drooping, he is
mid-yawn, and the warm beam he is working so hard to keep lit falls on
two little boats that are already fast asleep under it, nightcaps on
their masts, Zzz drifting up. No caption needed.

Pure standard library. The scene is rasterised at twice the final size
with scanline shape fills (separate R/G/B planes, so alpha blending is a
bytes.translate per span) and box-downsampled to a 1024x1024 PNG, which
gives clean anti-aliased edges without any imaging library.
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor while drawing
W = SIZE * SS
H = SIZE * SS

# Palette: deep night blues against one warm pool of lamp light.
SKY_TOP = (13, 24, 64)
SKY_LOW = (38, 62, 112)
SEA_TOP = (18, 64, 92)
SEA_LOW = (9, 38, 66)
CREAM = (255, 243, 214)
LAMP = (255, 205, 92)
LAMP_HOT = (255, 240, 190)
RED = (214, 64, 64)
RED_DARK = (168, 42, 52)
INK = (24, 30, 52)        # penguin back / outlines
INK_SOFT = (44, 54, 86)
ORANGE = (245, 146, 52)
PINK = (248, 168, 168)
ROCK = (52, 66, 92)
ROCK_LIGHT = (86, 104, 134)
SNOW = (226, 238, 250)
WOOD = (122, 78, 52)
TEAL_WAVE = (92, 168, 190)

_SHIFT = bytes(v >> 1 for v in range(256))


def _blend_table(src, alpha):
    """Table mapping a destination byte to src*alpha + dst*(1-alpha)."""
    return bytes(min(255, int(src * alpha + v * (1.0 - alpha) + 0.5))
                 for v in range(256))


class Canvas:
    """RGB canvas as three byte planes; coordinates are in final-image
    pixels and scaled by SS internally."""

    def __init__(self):
        self.ch = [bytearray(W * H) for _ in range(3)]
        self._tables = {}

    # -- low level spans -------------------------------------------------
    def _span(self, y, x0, x1, color):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = y * W
        n = x1 - x0 + 1
        for c in range(3):
            self.ch[c][base + x0:base + x1 + 1] = bytes([color[c]]) * n

    def _span_blend(self, y, x0, x1, color, alpha):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = y * W
        for c in range(3):
            key = (color[c], alpha)
            table = self._tables.get(key)
            if table is None:
                table = _blend_table(color[c], alpha)
                self._tables[key] = table
            seg = bytes(self.ch[c][base + x0:base + x1 + 1])
            self.ch[c][base + x0:base + x1 + 1] = seg.translate(table)

    # -- shapes (final-image coordinates) --------------------------------
    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._span(y, int(x0 * SS), int(x1 * SS), color)

    def gradient(self, y0, y1, top, bottom):
        """Full-width vertical gradient between two colours."""
        rows = max(1, int((y1 - y0) * SS))
        for i in range(rows + 1):
            t = i / rows
            color = tuple(int(top[c] + (bottom[c] - top[c]) * t)
                          for c in range(3))
            self._span(int(y0 * SS) + i, 0, W - 1, color)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            if alpha is None:
                self._span(y, int(cx - dx), int(cx + dx), color)
            else:
                self._span_blend(y, int(cx - dx), int(cx + dx), color, alpha)

    def ellipse_ring(self, cx, cy, rx, ry, thick, color):
        """Elliptical outline of the given thickness."""
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        irx, iry = rx - thick * SS, ry - thick * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            ti = (y - cy) / iry if iry > 0 else 2
            if abs(ti) < 1:
                idx = irx * math.sqrt(1.0 - ti * ti)
                self._span(y, int(cx - dx), int(cx - idx), color)
                self._span(y, int(cx + idx), int(cx + dx), color)
            else:
                self._span(y, int(cx - dx), int(cx + dx), color)

    def polygon(self, points, color, alpha=None):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                if alpha is None:
                    self._span(y, int(nodes[i]), int(nodes[i + 1]), color)
                else:
                    self._span_blend(y, int(nodes[i]), int(nodes[i + 1]),
                                     color, alpha)

    def line(self, p1, p2, width, color):
        """Thick round-capped line."""
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
                      (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)],
                     color)
        self.ellipse(p1[0], p1[1], width / 2, width / 2, color)
        self.ellipse(p2[0], p2[1], width / 2, width / 2, color)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color):
        steps = max(8, int(abs(end_deg - start_deg) / 4))
        for i in range(steps + 1):
            a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         width / 2, width / 2, color)

    def rounded_rect(self, x0, y0, x1, y1, r, color):
        self.rect(x0 + r, y0, x1 - r, y1, color)
        self.rect(x0, y0 + r, x1, y1 - r, color)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.ellipse(cx, cy, r, r, color)

    # -- output ----------------------------------------------------------
    def _downsample(self, plane):
        """Box-average one SS plane down to SIZE x SIZE.

        Pair averaging is (a>>1)+(b>>1); done with translate tables and
        big-int addition so whole rows are processed in C. Values after
        the shift are <=127, so byte-wise addition never carries.
        """
        rows = []
        for y in range(H):
            row = bytes(plane[y * W:(y + 1) * W])
            even = row[0::2].translate(_SHIFT)
            odd = row[1::2].translate(_SHIFT)
            summed = int.from_bytes(even, "big") + int.from_bytes(odd, "big")
            rows.append(summed.to_bytes(SIZE, "big"))
        out = bytearray(SIZE * SIZE)
        for y in range(SIZE):
            a = rows[2 * y].translate(_SHIFT)
            b = rows[2 * y + 1].translate(_SHIFT)
            summed = int.from_bytes(a, "big") + int.from_bytes(b, "big")
            out[y * SIZE:(y + 1) * SIZE] = summed.to_bytes(SIZE, "big")
        return out

    def png_bytes(self):
        planes = [self._downsample(p) for p in self.ch]
        rgb = bytearray(SIZE * SIZE * 3)
        for c in range(3):
            rgb[c::3] = planes[c]
        raw = bytearray()
        stride = SIZE * 3
        for y in range(SIZE):
            raw.append(0)  # filter: none
            raw += rgb[y * stride:(y + 1) * stride]

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

        ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


# ----------------------------------------------------------------------
# Scene pieces
# ----------------------------------------------------------------------

def draw_sky(cv):
    cv.gradient(0, 706, SKY_TOP, SKY_LOW)
    # Deterministic stars (small LCG, no random module state).
    seed = 20261228
    for _ in range(190):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        x = seed % 1000 + 12
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        y = seed % 620 + 14
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        r = 1.6 + (seed % 3)
        bright = 150 + seed % 105
        cv.ellipse(x, y, r, r, (bright, bright, min(255, bright + 30)))
        if seed % 9 == 0:  # a few four-point sparkles
            cv.line((x - 9, y), (x + 9, y), 2.4, (200, 214, 245))
            cv.line((x, y - 9), (x, y + 9), 2.4, (200, 214, 245))
    # Crescent moon, top left, with a sleepy closed eye.
    cv.ellipse(112, 112, 56, 56, (250, 230, 170))
    cv.ellipse(140, 96, 50, 50, (19, 32, 76))
    cv.arc(92, 116, 13, 9, 15, 165, 4.5, (196, 164, 96))
    cv.ellipse(84, 138, 10, 7, (244, 196, 150))


def draw_beam_and_sea(cv):
    # Sea first, so the beam can fall across the water onto the boats.
    cv.gradient(700, 1024, SEA_TOP, SEA_LOW)
    cv.rect(0, 698, 1024, 704, (64, 110, 140))
    # The lamp beam: layered translucent wedges down to the boats.
    cv.polygon([(462, 258), (1024, 520), (1024, 920), (462, 330)],
               LAMP, alpha=0.16)
    cv.polygon([(462, 272), (1024, 600), (1024, 880), (462, 322)],
               LAMP, alpha=0.20)
    cv.polygon([(462, 284), (1024, 672), (1024, 848), (462, 314)],
               (255, 224, 140), alpha=0.22)
    # A faint counter-beam to the left so the lamp feels like it turns.
    cv.polygon([(398, 272), (0, 150), (0, 330), (398, 322)],
               LAMP, alpha=0.07)
    # Warm reflection dashes where the beam lands: short, thin, broken.
    for x, y, w in [(648, 744, 54), (772, 774, 72), (676, 808, 60),
                    (836, 840, 78), (716, 878, 64), (872, 914, 72),
                    (756, 950, 58), (636, 924, 46), (920, 800, 52),
                    (700, 726, 40)]:
        cv.rounded_rect(x, y, x + w, y + 6, 3, (196, 150, 80))
    # Cool wave strokes elsewhere.
    for x, y, w in [(60, 742, 70), (210, 786, 56), (40, 856, 84),
                    (520, 742, 62), (560, 820, 52), (120, 946, 96),
                    (430, 966, 76), (930, 740, 60), (300, 900, 60)]:
        cv.arc(x + w / 2, y, w / 2, 13, 195, 345, 5, TEAL_WAVE)


def draw_boat(cv, cx, cy, scale, hull, sail_color, flip=False):
    """A little boat fast asleep: closed eye on the sail, nightcap on
    the mast, Zzz drifting up. cy is the waterline."""
    s = scale
    d = -1 if flip else 1
    # Hull.
    cv.polygon([(cx - 92 * s, cy - 34 * s), (cx + 92 * s, cy - 34 * s),
                (cx + 58 * s, cy + 26 * s), (cx - 58 * s, cy + 26 * s)],
               hull)
    cv.rect(cx - 92 * s, cy - 44 * s, cx + 92 * s, cy - 30 * s, WOOD)
    # Porthole, dark: everyone aboard is asleep.
    cv.ellipse(cx - 34 * s, cy - 6 * s, 11 * s, 11 * s, (250, 226, 160))
    cv.ellipse(cx + 30 * s, cy - 6 * s, 11 * s, 11 * s, (70, 60, 70))
    # Mast and sail.
    cv.line((cx, cy - 40 * s), (cx, cy - 196 * s), 9 * s, WOOD)
    cv.polygon([(cx + 8 * s * d, cy - 190 * s), (cx + 8 * s * d, cy - 52 * s),
                (cx + 86 * s * d, cy - 52 * s)], sail_color)
    cv.polygon([(cx - 8 * s * d, cy - 176 * s), (cx - 8 * s * d, cy - 52 * s),
                (cx - 58 * s * d, cy - 52 * s)], (238, 224, 198))
    # Sleepy face on the big sail: closed curved eye + cheek.
    ex, ey = cx + 34 * s * d, cy - 104 * s
    cv.arc(ex, ey, 15 * s, 10 * s, 15, 165, 5 * s, INK)
    cv.ellipse(ex + 16 * s * d, ey + 20 * s, 11 * s, 7 * s, PINK)
    # Nightcap drooping off the mast top.
    cv.polygon([(cx - 16 * s, cy - 196 * s), (cx + 18 * s, cy - 196 * s),
                (cx + 52 * s * d, cy - 158 * s)], RED)
    cv.ellipse(cx + 54 * s * d, cy - 156 * s, 11 * s, 11 * s, CREAM)
    cv.rounded_rect(cx - 18 * s, cy - 204 * s, cx + 20 * s, cy - 190 * s,
                    6 * s, CREAM)
    # Wake: two soft arcs, barely moving.
    cv.arc(cx, cy + 34 * s, 96 * s, 16 * s, 20, 160, 5 * s, TEAL_WAVE)


def draw_zzz(cv, x, y, s, color=(214, 226, 250)):
    """Three Z letters, growing as they drift up and away."""
    for dx, dy, k in ((0, 0, 0.65), (34, -44, 0.9), (78, -96, 1.25)):
        w, h = 30 * s * k, 34 * s * k
        x0, y0 = x + dx * s, y + dy * s
        cv.line((x0, y0), (x0 + w, y0), 7 * s * k, color)
        cv.line((x0 + w, y0), (x0, y0 + h), 7 * s * k, color)
        cv.line((x0, y0 + h), (x0 + w, y0 + h), 7 * s * k, color)


def draw_island(cv):
    # Rocky islet with a snowy cap; the lighthouse and penguin share it.
    cv.polygon([(0, 1024), (0, 880), (90, 806), (250, 766), (430, 758),
                (560, 800), (620, 884), (600, 1024)], ROCK)
    cv.polygon([(0, 1024), (0, 930), (180, 884), (420, 876), (600, 930),
                (600, 1024)], (40, 52, 76))
    cv.ellipse(300, 782, 268, 44, SNOW)
    cv.ellipse(300, 776, 240, 36, (240, 248, 255))
    for x, y, rx in ((120, 880, 54), (470, 900, 66), (300, 952, 80)):
        cv.ellipse(x, y, rx, 20, ROCK_LIGHT)


def draw_lighthouse(cv):
    # Tapered tower, red and white bands. Deliberately tiny next to
    # its keeper: the door at its foot is knee-high on the penguin.
    top_y, bot_y = 362, 782
    def hw(y):  # tower half-width: linear taper, 38 at top, 64 at foot
        return 38 + 26 * (y - top_y) / (bot_y - top_y)
    cx = 432
    cv.polygon([(cx - hw(top_y), top_y), (cx + hw(top_y), top_y),
                (cx + hw(bot_y), bot_y), (cx - hw(bot_y), bot_y)], CREAM)
    for y0, y1 in ((430, 512), (588, 676)):
        cv.polygon([(cx - hw(y0), y0), (cx + hw(y0), y0),
                    (cx + hw(y1), y1), (cx - hw(y1), y1)], RED)
    cv.line((cx - hw(top_y), top_y), (cx - hw(bot_y), bot_y), 6, INK)
    cv.line((cx + hw(top_y), top_y), (cx + hw(bot_y), bot_y), 6, INK)
    # Round window, warmly lit; tiny arched door.
    cv.ellipse(cx, 550, 17, 17, LAMP)
    cv.ellipse_ring(cx, 550, 19, 19, 5, INK)
    cv.rounded_rect(cx - 17, 716, cx + 17, 782, 16, WOOD)
    cv.ellipse(cx + 9, 752, 4, 4, LAMP)
    # Gallery platform and railing.
    cv.rect(cx - 88, 340, cx + 88, 364, INK)
    for x in range(cx - 80, cx + 84, 20):
        cv.line((x, 340), (x, 312), 5, INK)
    cv.line((cx - 84, 314), (cx + 84, 314), 6, INK)
    # Lamp room: glowing glass, the lamp itself, mullions, roof.
    cv.ellipse(cx, 292, 96, 76, LAMP, alpha=0.14)    # halo
    cv.ellipse(cx, 292, 68, 56, LAMP, alpha=0.18)
    cv.rect(cx - 46, 248, cx + 46, 340, (255, 214, 110))
    cv.ellipse(cx, 294, 27, 34, LAMP_HOT)
    cv.ellipse(cx, 294, 15, 20, (255, 252, 235))
    for x in (cx - 46, cx - 15, cx + 15, cx + 46):
        cv.line((x, 248), (x, 340), 7, INK)
    cv.line((cx - 46, 248), (cx + 46, 248), 7, INK)
    cv.polygon([(cx - 66, 250), (cx + 66, 250), (cx, 178)], RED_DARK)
    cv.ellipse(cx, 172, 10, 10, LAMP)
    # The hand crank the penguin is turning, beside the gallery.
    wx, wy, wr = 548, 372, 52
    cv.ellipse_ring(wx, wy, wr, wr, 11, WOOD)
    for a in (0, 60, 120):
        r = math.radians(a)
        cv.line((wx - wr * math.cos(r), wy - wr * math.sin(r)),
                (wx + wr * math.cos(r), wy + wr * math.sin(r)), 8, WOOD)
    cv.ellipse(wx, wy, 13, 13, INK)
    cv.line((wx - 30, wy - 42), (cx + 60, 330), 7, INK)  # drive link


def draw_penguin(cv):
    cx = 212
    # Feet first, splayed on the snow.
    cv.ellipse(cx - 72, 902, 58, 20, ORANGE)
    cv.ellipse(cx + 76, 902, 58, 20, ORANGE)
    # Body: one big egg, far too large for the lighthouse behind him.
    cv.ellipse(cx, 688, 138, 212, INK)
    cv.ellipse(cx - 42, 640, 96, 168, INK_SOFT, alpha=0.55)  # sheen
    cv.ellipse(cx + 8, 736, 92, 152, CREAM)                  # belly
    # Left flipper down to the cocoa mug.
    cv.line((cx - 118, 664), (cx - 152, 796), 54, INK)
    # Right flipper stretched up to the crank handle.
    cv.line((cx + 112, 636), (512, 404), 48, INK)
    cv.ellipse(516, 400, 30, 26, INK)
    # Face patch.
    cv.ellipse(cx, 548, 86, 80, CREAM)
    # Drooping eyelids over sleepy eyes, looking toward the boats.
    for ex in (cx - 34, cx + 38):
        cv.ellipse(ex, 540, 15, 17, INK)
        cv.ellipse(ex + 5, 534, 5, 6, (255, 255, 255))
        cv.polygon([(ex - 18, 524), (ex + 18, 524), (ex + 16, 542),
                    (ex - 16, 542)], INK)          # heavy lid
        cv.arc(ex, 518, 17, 8, 200, 340, 5, INK)   # brow crease
    # Cheeks and a small open yawn of a beak.
    cv.ellipse(cx - 62, 578, 17, 11, PINK)
    cv.ellipse(cx + 66, 578, 17, 11, PINK)
    cv.polygon([(cx - 24, 566), (cx + 28, 566), (cx + 2, 592)], ORANGE)
    cv.ellipse(cx + 2, 584, 13, 10, (122, 52, 44))
    # Nightcap, flopped over to one side with a pompom.
    cv.polygon([(cx - 84, 512), (cx + 80, 500), (cx + 30, 428),
                (cx - 118, 452), (cx - 140, 520)], RED)
    cv.polygon([(cx - 60, 506), (cx - 6, 500), (cx - 52, 444),
                (cx - 92, 462)], (238, 120, 110))
    cv.rounded_rect(cx - 90, 496, cx + 86, 528, 15, CREAM)
    cv.ellipse(cx - 140, 528, 22, 22, CREAM)
    # Scarf: wrap plus a tail down the belly, striped.
    cv.ellipse(cx, 622, 104, 34, RED)
    cv.polygon([(cx + 52, 640), (cx + 96, 648), (cx + 84, 756),
                (cx + 44, 748)], RED)
    for y in (676, 706, 736):
        cv.line((cx + 48, y), (cx + 90, y + 6), 9, (250, 214, 120))
    for x in range(cx - 84, cx + 90, 28):
        cv.line((x, 600), (x + 8, 646), 8, (250, 214, 120))
    # Cocoa mug in the left flipper, steam curling up.
    mx, my = cx - 136, 806
    cv.ellipse_ring(mx - 34, my + 6, 20, 24, 9, RED_DARK)
    cv.rounded_rect(mx - 34, my - 26, mx + 36, my + 40, 12, RED)
    cv.ellipse(mx + 1, my - 26, 35, 10, (122, 74, 44))
    cv.ellipse(mx + 1, my - 27, 26, 7, (160, 104, 62))
    cv.ellipse(mx + 1, my + 8, 13, 13, CREAM)      # mug spot
    for dx in (-13, 11):
        cv.arc(mx + dx, my - 52, 10, 17, 310, 545, 5, (226, 236, 248))
    cv.ellipse(cx - 128, 794, 26, 22, INK)          # flipper over mug
    # Crank handle knob gripped at the end of the stretched flipper.
    cv.ellipse(516, 400, 15, 15, ORANGE)
    cv.ellipse(511, 395, 5, 5, (255, 214, 150))


def render():
    cv = Canvas()
    draw_sky(cv)
    draw_beam_and_sea(cv)
    # Sleepy boats inside the beam, biggest nearest.
    draw_boat(cv, 668, 748, 0.52, (70, 110, 150), CREAM)
    draw_zzz(cv, 700, 640, 0.55)
    draw_boat(cv, 852, 856, 1.0, RED_DARK, (255, 248, 226))
    draw_zzz(cv, 896, 640, 0.95)
    draw_island(cv)
    draw_lighthouse(cv)
    draw_penguin(cv)
    # Foreground wavelets lapping the rock.
    for x, y, w in [(560, 936, 90), (700, 982, 110), (60, 986, 100)]:
        cv.arc(x + w / 2, y, w / 2, 14, 195, 345, 6, TEAL_WAVE)
    return cv


def output_path():
    """MAKEFUN_OUTPUT_DIR wins; then /output (the grader's folder);
    then a local output/ folder for development runs."""
    env = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return os.path.join(env, "entry.png")
    try:
        os.makedirs("/output", exist_ok=True)
        return "/output/entry.png"
    except OSError:
        os.makedirs("output", exist_ok=True)
        return os.path.join("output", "entry.png")


def main():
    path = output_path()
    data = render().png_bytes()
    with open(path, "wb") as fh:
        fh.write(data)
    print(f"wrote {path} ({len(data)} bytes, {SIZE}x{SIZE})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
