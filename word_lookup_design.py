"""Colours, icons and rounded ttk styles. Drawn here at the screen scale, without Pillow or image files."""
from functools import lru_cache
import math
import struct
import sys
import tkinter as tk
from tkinter import ttk
import zlib

from word_lookup_theme import FONT

BRAND, ON_BRAND = "#ffd43b", "#14171d"  # The program's icon looks the same with every theme.

ROLES = ("BG", "SIDEBAR", "SURFACE", "RAISED", "HOVER", "PRESSED", "BORDER", "TEXT", "DIM", "FAINT",
         "ACCENT", "ACCENT_HOVER", "ACCENT_PRESSED", "ON_ACCENT", "GREEN", "ORANGE", "RED", "BLUE",
         "OFF_ACCENT", "OFF_BUTTON", "NAV_HOVER", "NAV_ON")
# Colours of one palette never repeat: repainting finds the role of a colour by its value.
PALETTES = {
    "dark": ("#0f1115", "#14171d", "#191d24", "#252b35", "#303744", "#3b4454", "#2a303b", "#eef0f4", "#a0a8b7", "#6f7889",
             "#ffd43b", "#ffe27a", "#e6bd2e", "#14171c", "#5fd38d", "#ffb454", "#ff7b7b", "#7cb7ff",
             "#2a2f39", "#1e232b", "#1e222b", "#252b36"),
    "light": ("#f3f5f9", "#e9edf4", "#ffffff", "#e5eaf3", "#d8dfeb", "#bfcadb", "#d2dae6", "#1b2433", "#53607a", "#78849a",
              "#2459cf", "#3a6de0", "#1b479f", "#fefefe", "#1a7f45", "#a94f08", "#c42d2d", "#2c68c4",
              "#dde3ec", "#eef1f6", "#dee4ee", "#d0dbf1"),
    "sepia": ("#f1e8d3", "#e8dcc1", "#fbf5e8", "#ebdfc5", "#e0d0af", "#cbb78f", "#d9caa8", "#3b2f1e", "#69583f", "#8d7a5b",
              "#9a4e25", "#b05d31", "#7d3d1b", "#fffaf0", "#46732b", "#98500c", "#ad3828", "#38628f",
              "#e3d6b9", "#f3ead7", "#dfd1b2", "#d5c194"),
}


class Skin:
    """The current colours; read them when drawing, because the theme changes while the program runs."""
    BG: str
    SIDEBAR: str
    SURFACE: str
    RAISED: str
    HOVER: str
    PRESSED: str
    BORDER: str
    TEXT: str
    DIM: str
    FAINT: str
    ACCENT: str
    ACCENT_HOVER: str
    ACCENT_PRESSED: str
    ON_ACCENT: str
    GREEN: str
    ORANGE: str
    RED: str
    BLUE: str
    OFF_ACCENT: str
    OFF_BUTTON: str
    NAV_HOVER: str
    NAV_ON: str

    def __init__(self):
        self.use("dark")

    def use(self, name):
        self.name = name if name in PALETTES else "dark"
        self.__dict__.update(zip(ROLES, PALETTES[self.name]))


skin = Skin()

# Line icons on a 24-unit grid: polylines, circles (x, y, r) and arcs (x, y, r, from, to in degrees).
_ICONS = {
    "home": ([(3, 11), (12, 3.5), (21, 11)], [(5.5, 9.5), (5.5, 20), (18.5, 20), (18.5, 9.5)],
             [(10, 20), (10, 14.5), (14, 14.5), (14, 20)]),
    "library": ([(6.5, 3.5), (17.5, 3.5), (17.5, 20.5), (12, 16.5), (6.5, 20.5), (6.5, 3.5)],),
    "keyboard": ([(3, 6.5), (21, 6.5), (21, 17.5), (3, 17.5), (3, 6.5)], [(7, 10), (7.1, 10)], [(12, 10), (12.1, 10)],
                 [(17, 10), (17.1, 10)], [(8, 14), (16, 14)]),
    "card": ([(4, 4.5), (20, 4.5), (20, 19.5), (4, 19.5), (4, 4.5)], [(8, 9), (14, 9)], [(8, 12.5), (16, 12.5)],
             [(8, 15.7), (12, 15.7)]),
    "book": ([(12, 6.5), (9, 4.7), (3.5, 4.5), (3.5, 18), (9, 18.3), (12, 20), (15, 18.3), (20.5, 18), (20.5, 4.5),
              (15, 4.7), (12, 6.5), (12, 20)],),
    "game": ([(8, 7), (16, 7)], (16, 12, 5, -90, 90), (8, 12, 5, 90, 270), [(8, 17), (16, 17)], [(8, 10), (8, 14)],
             [(6, 12), (10, 12)], [(15, 13.4), (15.1, 13.4)], [(17.2, 10.7), (17.3, 10.7)]),
    "sliders": ([(4, 7), (12.6, 7)], [(17.4, 7), (20, 7)], (15, 7, 2.3), [(4, 17), (6.6, 17)], [(11.4, 17), (20, 17)],
                (9, 17, 2.3)),
    "search": ((10.5, 10.5, 6.3), [(15.2, 15.2), (20.5, 20.5)]),
    "copy": ([(9, 9), (20, 9), (20, 20), (9, 20), (9, 9)], [(5.5, 15), (4, 15), (4, 4), (15, 4), (15, 5.5)]),
    "pin": ([(8.5, 3.5), (15.5, 3.5)], [(9.8, 3.5), (9.8, 9.5), (6.5, 14), (17.5, 14), (14.2, 9.5), (14.2, 3.5)],
            [(12, 14), (12, 21)]),
    "more": ([(5, 12), (5.1, 12)], [(12, 12), (12.1, 12)], [(19, 12), (19.1, 12)]),
    "close": ([(6, 6), (18, 18)], [(18, 6), (6, 18)]),
    "speaker": ([(4, 9.5), (8, 9.5), (12.5, 5.5), (12.5, 18.5), (8, 14.5), (4, 14.5), (4, 9.5)],
                (12.5, 12, 4, -45, 45), (12.5, 12, 7.8, -45, 45)),
    "edit": ([(4.5, 19.5), (5.5, 15), (16, 4.5), (19.5, 8), (9, 18.5), (4.5, 19.5)], [(13.5, 7), (17, 10.5)]),
    "check": ([(5, 12.5), (10, 17.5), (19.5, 7)],),
    "pause": ([(8.5, 5.5), (8.5, 18.5)], [(15.5, 5.5), (15.5, 18.5)]),
    "play": ([(7.5, 5), (18.5, 12), (7.5, 19), (7.5, 5)],),
    "crop": ([(4, 8.5), (4, 4), (8.5, 4)], [(15.5, 4), (20, 4), (20, 8.5)], [(20, 15.5), (20, 20), (15.5, 20)],
             [(8.5, 20), (4, 20), (4, 15.5)]),
    "target": ((12, 12, 6.5), [(12, 2.5), (12, 7.5)], [(12, 16.5), (12, 21.5)], [(2.5, 12), (7.5, 12)],
               [(16.5, 12), (21.5, 12)]),
    "refresh": ((12, 12, 7.5, -50, 235), [(17.2, 2.8), (17, 6.5), (13.3, 6.3)]),
    "trash": ([(4.5, 6.5), (19.5, 6.5)], [(9, 6.5), (9.5, 3.8), (14.5, 3.8), (15, 6.5)],
              [(6.5, 6.5), (7.5, 20.2), (16.5, 20.2), (17.5, 6.5)]),
    "download": ([(12, 4), (12, 15)], [(7.5, 10.8), (12, 15.3), (16.5, 10.8)], [(4.5, 19.5), (19.5, 19.5)]),
    "send": ([(4, 12), (20, 4.5), (14, 20), (11, 13), (4, 12)], [(11, 13), (20, 4.5)]),
    "eye": ([(2.5, 12), (6, 8), (12, 5.8), (18, 8), (21.5, 12), (18, 16), (12, 18.2), (6, 16), (2.5, 12)], (12, 12, 3)),
    "down": ([(7, 10), (12, 15), (17, 10)],),
    "up": ([(7, 14.5), (12, 9.5), (17, 14.5)],),
    "right": ([(10, 6.5), (15.5, 12), (10, 17.5)],),
}


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _png(width, height, pixels):
    """RGBA bytes to PNG, the only format with transparency that Tk reads from memory."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    stride = width * 4
    rows = b"".join(b"\0" + pixels[y * stride:(y + 1) * stride] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b""))


def _cover(distance):
    return min(1.0, max(0.0, 0.5 - distance))


@lru_cache(maxsize=512)
def box_png(width, height, radius, fill, border=None, line=1.0, behind=None):
    """A rounded box; `behind` gives opaque corners, which are much cheaper to draw on large cards."""
    fill_rgb, border_rgb = _rgb(fill), _rgb(border or fill)
    back = _rgb(behind) if behind else None
    columns, rows = (width + 1) // 2, (height + 1) // 2

    def pixel(distance):
        outer, inner = _cover(distance), _cover(distance + line) if border else 1.0
        color = [b + (f - b) * inner for f, b in zip(fill_rgb, border_rgb)]
        if back:
            color = [b + (c - b) * outer for c, b in zip(color, back)]
        return bytes((*map(round, color), 255 if back else round(255 * outer)))
    corner = math.ceil(radius)
    edge = [pixel(-y - 0.5) for y in range(rows)]  # The same along each straight side.
    quarter = []
    for y in range(rows):
        row = [pixel(math.hypot(radius - x - 0.5, radius - y - 0.5) - radius) if y < corner else edge[x]
               for x in range(min(corner, columns))]
        row += [edge[min(y, corner)]] * (columns - len(row))
        quarter.append(b"".join(row + row[::-1][width % 2:]))
    return _png(width, height, b"".join(quarter + quarter[::-1][height % 2:]))


def _strokes(name):
    for shape in _ICONS[name]:
        if isinstance(shape, list):
            yield from zip(shape, shape[1:])
            continue
        x, y, radius, start, end = shape if len(shape) == 5 else (*shape, 0, 360)
        steps = max(6, round((end - start) / 18))
        points = [(x + radius * math.cos(math.radians(start + (end - start) * i / steps)),
                   y + radius * math.sin(math.radians(start + (end - start) * i / steps))) for i in range(steps + 1)]
        yield from zip(points, points[1:])


@lru_cache(maxsize=256)
def _icon_alpha(name, size):
    """Anti-aliased coverage of round-capped strokes."""
    scale, half = size / 24, max(1.4, 1.75 * size / 20) / 2
    alpha = bytearray(size * size)
    for (x1, y1), (x2, y2) in _strokes(name):
        x1, y1, x2, y2 = x1 * scale, y1 * scale, x2 * scale, y2 * scale
        dx, dy = x2 - x1, y2 - y1
        length = dx * dx + dy * dy or 1.0
        left, right = max(0, int(min(x1, x2) - half - 0.5)), min(size, int(max(x1, x2) + half + 1.5))
        inside, outside = max(0.0, half - 0.5) ** 2, (half + 0.5) ** 2
        for py in range(max(0, int(min(y1, y2) - half - 0.5)), min(size, int(max(y1, y2) + half + 1.5))):
            cy, row = py + 0.5 - y1, py * size
            for px in range(left, right):
                if alpha[row + px] == 255:
                    continue
                cx = px + 0.5 - x1
                t = (cx * dx + cy * dy) / length
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                distance = (cx - t * dx) ** 2 + (cy - t * dy) ** 2
                if distance < outside:
                    value = 255 if distance <= inside else round(255 * (half + 0.5 - math.sqrt(distance)))
                    if value > alpha[row + px]:
                        alpha[row + px] = value
    return bytes(alpha)


@lru_cache(maxsize=512)
def icon_png(name, size, color):
    rgb = bytes(_rgb(color))
    return _png(size, size, b"".join(rgb + bytes((value,)) for value in _icon_alpha(name, size)))


@lru_cache(maxsize=64)
def _over(size, *layers):
    """Composite rounded boxes, dots and icons of one size into an indicator image."""
    width, height = size
    red, green, blue, alpha = ([0.0] * (width * height) for _ in range(4))
    for kind, color, *spec in layers:
        r, g, b = _rgb(color)
        icon_alpha = _icon_alpha(spec[0], width) if kind == "icon" else None
        if kind == "dot":
            spec = (spec[0] - spec[2], spec[1] - spec[2], spec[0] + spec[2], spec[1] + spec[2], spec[2])
        if icon_alpha is None:
            x0, y0, x1, y1, radius = spec
        across = [] if icon_alpha is not None else [max(x0 + radius - x - 0.5, x + 0.5 - x1 + radius) for x in range(width)]
        for y in range(height):
            qy = 0.0 if icon_alpha is not None else max(y0 + radius - y - 0.5, y + 0.5 - y1 + radius)
            for x in range(width):
                index = y * width + x
                if icon_alpha is not None:
                    a = icon_alpha[index] / 255
                else:
                    qx = across[x]
                    distance = (math.sqrt(qx * qx + qy * qy) if qx > 0 and qy > 0 else qx if qx > qy else qy) - radius
                    a = 1.0 if distance <= -0.5 else 0.0 if distance >= 0.5 else 0.5 - distance
                if not a:
                    continue
                if a == 1.0:
                    red[index], green[index], blue[index], alpha[index] = r, g, b, 1.0
                    continue
                kept = alpha[index] * (1 - a)
                total = a + kept
                red[index] = (r * a + red[index] * kept) / total
                green[index] = (g * a + green[index] * kept) / total
                blue[index] = (b * a + blue[index] * kept) / total
                alpha[index] = total
    pixels = bytearray(4 * width * height)
    for offset, channel, factor in ((0, red, 1), (1, green, 1), (2, blue, 1), (3, alpha, 255)):
        pixels[offset::4] = bytes(round(value * factor) for value in channel)
    return _png(width, height, bytes(pixels))


@lru_cache(maxsize=8)
def app_icon_png(size):
    """The program's own mark: the search icon on a yellow tile."""
    glyph = round(size * 0.68) // 2 * 2 + size % 2
    tile = box_png(size, size, size * 0.24, BRAND)
    pixels = bytearray(zlib.decompress(tile[tile.index(b"IDAT") + 4:-16]))
    dark, offset = _rgb(ON_BRAND), (size - glyph) // 2
    for index, value in enumerate(_icon_alpha("search", glyph)):
        y, x = divmod(index, glyph)
        at = (y + offset) * (4 * size + 1) + 1 + 4 * (x + offset)
        pixels[at:at + 3] = bytes(round(old + (new - old) * value / 255) for old, new in zip(pixels[at:at + 3], dark))
    return _png(size, size, b"".join(pixels[y * (4 * size + 1) + 1:(y + 1) * (4 * size + 1)] for y in range(size)))


def app_icon_ico(sizes=(16, 24, 32, 48, 64, 256)):
    """The same mark for the EXE file; Windows reads PNG images inside an icon."""
    images = [app_icon_png(size) for size in sizes]
    header, offset = struct.pack("<3H", 0, 1, len(images)), 6 + 16 * len(images)
    for size, data in zip(sizes, images):
        header += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return header + b"".join(images)


def _ground(width, height):
    """The card behind an indicator; opaque images are drawn without reading the screen."""
    return "box", skin.SURFACE, -1, -1, width + 1, height + 1, 0


# ttk keeps the wrap width of a check button in its style, and a style made later redraws every widget.
SWITCH_WIDTHS = (120, 180, 240, 300, 360, 420, 480, 540, 600, 660, 720, 780, 900, 1200, 1600, 2100)


_PAINTED = ("-background", "-foreground", "-activebackground", "-activeforeground", "-selectcolor", "-insertbackground",
            "-selectbackground", "-selectforeground", "-highlightbackground", "-highlightcolor", "-disabledforeground")


class Design:
    """Images and styles of one Tk interpreter."""

    def __init__(self, root, theme=None):
        # Styles belong here, before the widgets: a style added later makes Tk recompute every widget.
        self.root, self.images, self.themes, self._widths = root, {}, set(), {}
        self._drawn = {}  # Colour of an icon and how to draw it in another one, by the image name.
        self.scale = min(3.0, max(1.0, root.winfo_fpixels("1i") / 96))
        root._word_lookup_design = self
        self._use(theme or skin.name)

    def _use(self, theme):
        skin.use(theme)
        style, name = ttk.Style(self.root), f"word-lookup-{skin.name}"
        if name in style.theme_names():
            style.theme_use(name)
        else:
            style.theme_create(name, parent="clam")
            style.theme_use(name)
            self._styles()
        self._listboxes()

    def repaint(self, theme):
        """Change the theme of all ordinary windows; word cards and overlays are drawn by their owners."""
        if theme == skin.name:
            return
        before = PALETTES[skin.name]
        self._use(theme)
        new = dict(zip(before, PALETTES[skin.name]))
        call, split = self.root.tk.call, self.root.tk.splitlist

        def image(name):
            color, draw = self._drawn.get(name, (None, None))
            return str(draw(new[color])) if color in new else name

        def paint(path):
            window = str(call("winfo", "class", path)) in ("Toplevel", "Tk") or path == "."
            if window and call("wm", "overrideredirect", path):
                return
            for option in _PAINTED:
                try:
                    value = str(call(path, "cget", option))
                except tk.TclError:
                    continue  # This kind of widget has no such colour.
                if value in new:
                    call(path, "configure", option, new[value])
            try:
                value = call(path, "cget", "-image")
            except tk.TclError:
                value = ()
            # Splitting the object itself would turn the widget's own value into a list.
            shown = [str(item) for item in (value if isinstance(value, tuple) else split(str(value)))]
            if any(name in self._drawn for name in shown):
                call(path, "configure", "-image", tuple(image(name) for name in shown))
            for child in split(call("winfo", "children", path)):
                paint(str(child))
            if window:
                title_bar(self.root.nametowidget(path))
        paint(".")

    def px(self, value):
        return round(value * self.scale)

    def image(self, data):
        if data not in self.images:
            self.images[data] = tk.PhotoImage(master=self.root, data=data)
        return self.images[data]

    def text_widths(self, size, bold):
        """Measured widths of words in the interface font: {word: pixels}, for the caller to fill."""
        widths = self._widths.setdefault((size, bool(bold)), {})
        if len(widths) > 5000:
            widths.clear()
        return widths

    def box(self, fill, border=None, radius=8, behind=None):
        """Opaque and with a large middle: Tk repeats the middle, and reads the screen for each translucent piece."""
        radius = self.px(radius)
        return self.image(box_png(2 * radius + 200, 2 * radius + 64, radius, fill, border, max(1.0, self.scale), behind or skin.SURFACE))

    def flat(self, color, border):
        """A plain area; Tk repeats the middle of an image, so it must stay wider than both borders."""
        side = 2 * border + 32
        return self.image(box_png(side, side, 1, color, behind=color))

    def icon(self, name, color=None, size=18):
        color = color or skin.TEXT
        image = self.image(icon_png(name, self.px(size), color))
        self._drawn[str(image)] = color, lambda other: self.icon(name, other, size)
        return image

    def dot(self, color):
        side = self.px(10)
        image = self.image(_over((side, side), ("dot", color, side / 2, side / 2, side / 2 - 0.5)))
        self._drawn[str(image)] = color, self.dot
        return image

    def switch(self, track, knob, on):
        w, h, m = self.px(38), self.px(22), self.px(4)
        r = h / 2
        return self.image(_over((w, h), _ground(w, h), ("box", track, 0, 0, w, h, r), ("dot", knob, w - r if on else r, r, r - m)))

    def tick(self, fill, edge, mark=None):
        side = self.px(20)
        line = max(1.0, 1.4 * self.scale)
        layers = [_ground(side, side), ("box", edge, 1, 1, side - 1, side - 1, self.px(5)),
                  ("box", fill, 1 + line, 1 + line, side - 1 - line, side - 1 - line, self.px(4))]
        if mark:
            layers.append(("icon", mark, "check"))
        return self.image(_over((side, side), *layers))

    def radio(self, edge, fill, mark=None, ground=True):
        side = self.px(20)
        c = side / 2
        layers = [_ground(side, side)] if ground else []
        layers += [("dot", edge, c, c, c - 1), ("dot", fill, c, c, c - 1 - max(1.0, 1.4 * self.scale))]
        if mark:
            layers.append(("dot", mark, c, c, c - self.px(5.5)))
        return self.image(_over((side, side), *layers))

    def _element(self, style, name, default, *states, radius=8, **options):
        border = self.px(radius) + 1
        self._check(name, (border, border), default, *(state[-1] for state in states))
        style.element_create(name, "image", default, *states,
                             **{"border": border, "sticky": "nsew", "padding": 0, "width": 2 * border,
                                "height": 2 * border, **options})

    @staticmethod
    def _check(name, border, *images):
        """Tk draws an image without a middle forever, which would freeze the whole program."""
        if any(image.width() <= 2 * border[0] or image.height() <= 2 * border[1] for image in images):
            raise ValueError(f"{name}: image is not larger than its borders")

    def _styles(self):
        style, px = ttk.Style(self.root), self.px
        # Controls stand on cards (skin.SURFACE) unless the style name says Page or Sidebar.
        style.configure(".", font=(FONT, 10), background=skin.SURFACE, foreground=skin.TEXT, troughcolor=skin.SURFACE,
                        bordercolor=skin.BORDER, lightcolor=skin.BORDER, darkcolor=skin.BORDER, selectbackground=skin.ACCENT,
                        selectforeground=skin.ON_ACCENT, insertcolor=skin.ACCENT, focuscolor=skin.ACCENT)
        for prefix, color in (("Page", skin.BG), ("Sidebar", skin.SIDEBAR)):
            style.configure(f"{prefix}.TFrame", background=color)
            style.configure(f"{prefix}.TLabel", background=color)
        style.configure("Sidebar.TLabel", foreground=skin.DIM)
        style.configure("Dim.TLabel", foreground=skin.DIM)
        style.configure("PageDim.TLabel", background=skin.BG, foreground=skin.DIM)
        style.configure("Section.TLabel", background=skin.BG, foreground=skin.TEXT, font=(FONT, 11, "bold"))
        style.configure("Line.TFrame", background=skin.BORDER)
        # A theme takes only the layouts of its parent, not these settings.
        style.configure("TButton", width=-11)
        style.configure("ComboboxPopdownFrame", relief="solid", borderwidth=1)

        self._element(style, "WLCard.background", self.box(skin.SURFACE, skin.BORDER, 12, skin.BG), radius=12)
        style.layout("Card.TFrame", [("WLCard.background", {"sticky": "nsew"})])
        style.configure("Card.TFrame", background=skin.BG)
        self._element(style, "WLTile.background", self.box(skin.RAISED, None, 10, skin.SURFACE), radius=10)
        style.layout("Tile.TFrame", [("WLTile.background", {"sticky": "nsew"})])
        style.configure("Tile.TLabel", background=skin.RAISED)
        style.configure("TileDim.TLabel", background=skin.RAISED, foreground=skin.DIM)
        self._element(style, "WLKey.background", self.box(skin.RAISED, skin.PRESSED, 6), radius=6)
        style.layout("Key.TLabel", [("WLKey.background", {"sticky": "nsew", "children": [
            ("Label.padding", {"sticky": "nsew", "children": [("Label.label", {"sticky": "nsew"})]})]})])
        style.configure("Key.TLabel", anchor="center", padding=(px(8), px(4)), font=(FONT, 9, "bold"))

        self._buttons(style)
        self._fields(style)
        self._indicators(style)
        self._bars(style)
        style.configure("Pages.TNotebook", borderwidth=0, background=skin.BG, tabmargins=0, padding=0,
                        bordercolor=skin.BG, lightcolor=skin.BG, darkcolor=skin.BG)
        style.layout("Pages.TNotebook", [("Notebook.client", {"sticky": "nsew"})])
        style.layout("Pages.TNotebook.Tab", [])
        for name in ("Treeview", "Library.Treeview"):
            style.layout(name, [("Treeview.treearea", {"sticky": "nsew"})])
            style.configure(name, fieldbackground=skin.SURFACE, background=skin.SURFACE, foreground=skin.TEXT, borderwidth=0,
                            font=(FONT, 11), rowheight=max(px(42), 42))
            style.map(name, background=[("selected", skin.HOVER)], foreground=[("selected", skin.TEXT)])
            style.configure(f"{name}.Heading", font=(FONT, 9), foreground=skin.DIM, background=skin.SURFACE, padding=8,
                            relief="flat", borderwidth=0, lightcolor=skin.SURFACE, darkcolor=skin.SURFACE, bordercolor=skin.SURFACE)
            style.map(f"{name}.Heading", background=[("active", skin.RAISED)])
        for name, color in (("WLProgress.trough", skin.RAISED), ("WLProgress.pbar", skin.ACCENT)):
            style.element_create(name, "image", self.image(box_png(40, px(4), 1, color, behind=color)), sticky="ew")
        style.layout("Horizontal.TProgressbar", [("WLProgress.trough", {"sticky": "ew", "children": [
            ("WLProgress.pbar", {"side": "left", "sticky": "ew"})]})])
        style.configure("Horizontal.TProgressbar", background=skin.BG)

    def _listboxes(self):
        """The lists of combo boxes made from now on."""
        self.root.configure(bg=skin.BG)
        for option, value in (("background", skin.RAISED), ("foreground", skin.TEXT), ("selectBackground", skin.ACCENT),
                              ("selectForeground", skin.ON_ACCENT), ("borderWidth", 0), ("font", (FONT, 10))):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

    @staticmethod
    def _button_layout(style, name, element):
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])

    def _accent(self, style, name, back):
        box = self.box
        self._element(style, name, box(skin.ACCENT, behind=back), ("disabled", box(skin.OFF_ACCENT, behind=back)),
                      ("pressed", box(skin.ACCENT_PRESSED, behind=back)), ("focus", box(skin.ACCENT_HOVER, skin.TEXT, behind=back)),
                      ("active", box(skin.ACCENT_HOVER, behind=back)))

    def _buttons(self, style):
        px, box = self.px, self.box
        for prefix, back in (("", skin.SURFACE), ("Page", skin.BG)):
            self._element(style, f"WL{prefix}Button.border", box(skin.RAISED, behind=back),
                          ("disabled", box(skin.OFF_BUTTON, behind=back)), ("pressed", box(skin.PRESSED, behind=back)),
                          ("focus", box(skin.RAISED, skin.ACCENT, behind=back)), ("active", box(skin.HOVER, behind=back)))
        for prefix, back in (("", skin.SURFACE), ("Page", skin.BG), ("Sidebar", skin.SIDEBAR)):
            self._accent(style, f"WL{prefix}Accent.border", back)
        clear = self.flat(skin.SURFACE, px(8) + 1)
        self._element(style, "WLGhost.border", clear, ("disabled", clear), ("pressed", box(skin.HOVER)),
                      ("focus", box(skin.SURFACE, skin.ACCENT)), ("active", box(skin.RAISED)))
        side = self.flat(skin.SIDEBAR, px(8) + 1)
        self._element(style, "WLNav.border", side, ("selected", box(skin.NAV_ON, behind=skin.SIDEBAR)),
                      ("focus", box(skin.SIDEBAR, skin.ACCENT, behind=skin.SIDEBAR)), ("active", box(skin.NAV_HOVER, behind=skin.SIDEBAR)))
        for name, element, background in (("TButton", "WLButton.border", skin.SURFACE),
                                          ("Page.TButton", "WLPageButton.border", skin.BG),
                                          ("Accent.TButton", "WLAccent.border", skin.SURFACE),
                                          ("PageAccent.TButton", "WLPageAccent.border", skin.BG),
                                          ("SidebarAccent.TButton", "WLSidebarAccent.border", skin.SIDEBAR),
                                          ("Ghost.TButton", "WLGhost.border", skin.SURFACE),
                                          ("Sidebar.TButton", "WLNav.border", skin.SIDEBAR),
                                          ("SidebarLibrary.TButton", "WLNav.border", skin.SIDEBAR)):
            self._button_layout(style, name, element)
            style.configure(name, background=background, foreground=skin.TEXT, anchor="center", relief="flat",
                            borderwidth=0, padding=(px(14), px(8)), font=(FONT, 10))
            style.map(name, background=[], foreground=[("disabled", skin.FAINT)])
        for grade, color in enumerate((skin.RED, skin.ORANGE, skin.GREEN, skin.BLUE), start=1):
            style.configure(f"Grade{grade}.Page.TButton", foreground=color, font=(FONT, 10, "bold"),
                            padding=(px(4), px(9)))
        for name in ("Accent.TButton", "PageAccent.TButton", "SidebarAccent.TButton"):
            style.configure(name, foreground=skin.ON_ACCENT, font=(FONT, 10, "bold"))
        style.configure("Ghost.TButton", padding=(px(8), px(6)), foreground=skin.DIM)
        style.map("Ghost.TButton", foreground=[("disabled", skin.FAINT), ("active", skin.TEXT)])
        for name in ("Sidebar.TButton", "SidebarLibrary.TButton"):
            style.configure(name, anchor="w", foreground=skin.DIM, padding=(px(11), px(9)))
            style.map(name, foreground=[("selected", skin.TEXT), ("active", skin.TEXT)])

    def _fields(self, style):
        px, box = self.px, self.box
        for prefix, back in (("", skin.SURFACE), ("Page", skin.BG)):
            self._element(style, f"WL{prefix}Field.field", box(skin.BG, skin.BORDER, behind=back),
                          ("disabled", box(skin.SURFACE, skin.BORDER, behind=back)), ("focus", box(skin.BG, skin.ACCENT, behind=back)),
                          ("active", box(skin.BG, skin.PRESSED, behind=back)), padding=(0, 0, px(6), 0))
        for name, icon in (("WLCombo.downarrow", "down"), ("WLSpin.downarrow", "down"), ("WLSpin.uparrow", "up")):
            size = 18 if name.startswith("WLCombo") else 13
            style.element_create(name, "image", self.icon(icon, skin.DIM, size), ("active", self.icon(icon, skin.TEXT, size)),
                                 sticky="")
        text = {"foreground": skin.TEXT, "background": skin.SURFACE, "fieldbackground": skin.BG, "insertwidth": 2}
        style.layout("TEntry", [("WLField.field", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        style.configure("TEntry", padding=(px(10), px(7)), **text)
        style.layout("Page.TEntry", [("WLPageField.field", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        style.configure("Page.TEntry", padding=(px(10), px(7)), **{**text, "background": skin.BG})
        for name, field, back in (("TCombobox", "WLField.field", skin.SURFACE), ("Page.TCombobox", "WLPageField.field", skin.BG)):
            style.layout(name, [(field, {"sticky": "nsew", "children": [
                ("WLCombo.downarrow", {"side": "right", "sticky": ""}),
                ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
                    ("Combobox.textarea", {"sticky": "nsew"})]})]})])
            style.configure(name, padding=(px(10), px(6), px(2), px(6)), **{**text, "background": back})
            # Without this a read-only choice keeps a bright text selection.
            style.map(name, selectbackground=[("readonly", skin.BG)], selectforeground=[("readonly", skin.TEXT)],
                      foreground=[("disabled", skin.FAINT)])
        style.layout("TSpinbox", [("WLField.field", {"sticky": "nsew", "children": [
            ("null", {"side": "right", "sticky": "", "children": [
                ("WLSpin.uparrow", {"side": "top", "sticky": "e"}),
                ("WLSpin.downarrow", {"side": "bottom", "sticky": "e"})]}),
            ("Spinbox.padding", {"sticky": "nsew", "children": [("Spinbox.textarea", {"sticky": "nsew"})]})]})])
        style.configure("TSpinbox", padding=(px(10), px(6), px(2), px(6)), **text)
        style.map("TEntry", foreground=[("disabled", skin.FAINT)])

    def _indicators(self, style):
        px = self.px
        for name, images, side in (
                ("WLSwitch.indicator", (self.switch(skin.PRESSED, skin.DIM, False), ("disabled", self.switch(skin.RAISED, skin.FAINT, False)),
                                        ("selected", self.switch(skin.ACCENT, skin.ON_ACCENT, True)),
                                        ("active", self.switch(skin.FAINT, skin.TEXT, False))), "right"),
                ("WLCheck.indicator", (self.tick(skin.BG, skin.FAINT), ("disabled", self.tick(skin.RAISED, skin.BORDER)),
                                       ("selected", self.tick(skin.ACCENT, skin.ACCENT, skin.ON_ACCENT)),
                                       ("active", self.tick(skin.BG, skin.DIM))), "left"),
                ("WLRadio.indicator", (self.radio(skin.FAINT, skin.BG), ("selected", self.radio(skin.ACCENT, skin.BG, skin.ACCENT)),
                                       ("active", self.radio(skin.DIM, skin.BG))), "left")):
            style.element_create(name, "image", *images, sticky="", width=px(48 if side == "right" else 28))
        self._element(style, "WLFocus.focus", self.flat(skin.SURFACE, px(6) + 1),
                      ("focus", self.box(skin.SURFACE, skin.PRESSED, 6)), radius=6)
        for name, indicator, side in (("Switch.TCheckbutton", "WLSwitch.indicator", "right"),
                                      ("TCheckbutton", "WLCheck.indicator", "left"),
                                      ("TRadiobutton", "WLRadio.indicator", "left")):
            style.layout(name, [("WLFocus.focus", {"sticky": "nsew", "children": [
                ("Checkbutton.padding", {"sticky": "nsew", "children": [
                    (indicator, {"side": side, "sticky": ""}),
                    ("Checkbutton.label", {"side": "left", "sticky": "w", "expand": "1"})]})]})])
            style.configure(name, background=skin.SURFACE, foreground=skin.TEXT, padding=(px(2), px(5)), wraplength=px(520),
                            justify="left")
            style.map(name, background=[], foreground=[("disabled", skin.FAINT)])
        for width in SWITCH_WIDTHS:
            style.configure(f"W{width}.Switch.TCheckbutton", wraplength=width)

    def _bars(self, style):
        for prefix, trough in (("", skin.BG), ("Library.", skin.SURFACE), ("Card.", skin.SURFACE)):
            for orientation in ("Vertical", "Horizontal"):
                self._bar(style, f"{prefix}{orientation}.TScrollbar", orientation, trough, skin.PRESSED, skin.FAINT)
        knob = self.radio(skin.ACCENT, skin.ACCENT, ground=False)  # It covers a part of the track.
        style.element_create("WLScale.slider", "image", knob, sticky="")
        style.element_create("WLScale.trough", "image", self.image(box_png(16, max(3, self.px(4)), 2, skin.PRESSED)),
                             border=(2, 0), sticky="ew")
        style.layout("Horizontal.TScale", [("WLScale.trough", {"sticky": "ew", "children": [
            ("WLScale.slider", {"side": "left", "sticky": ""})]})])
        style.configure("Horizontal.TScale", background=skin.SURFACE)

    def _bar(self, style, name, orientation, trough, thumb, active):
        """A slim thumb without arrows; nothing is drawn when the whole page fits."""
        width, radius = self.px(10), self.px(4)
        element = f"WL{name.replace('.', '')}.thumb"
        normal, hover = (self.image(_over((width, width * 3) if orientation == "Vertical" else (width * 3, width),
                         ("box", color, 1, 1, *((width - 1, width * 3 - 1) if orientation == "Vertical" else
                                                (width * 3 - 1, width - 1)), radius))) for color in (thumb, active))
        empty = self.flat(trough, radius + 1)
        border = (radius, radius + 1) if orientation == "Vertical" else (radius + 1, radius)
        self._check(element, border, normal, hover, empty)
        style.element_create(element, "image", normal, ("disabled", empty), ("pressed", hover), ("active", hover),
                             border=border, sticky="nsew")
        along = "ns" if orientation == "Vertical" else "ew"
        style.layout(name, [(f"{orientation}.Scrollbar.trough", {"sticky": along, "children": [
            (element, {"expand": "1", "sticky": "nsew"})]})])
        style.configure(name, background=thumb, troughcolor=trough, bordercolor=trough, lightcolor=trough,
                        darkcolor=trough, borderwidth=0, relief="flat")
        style.map(name, background=[("active", active)])

    def popup(self, theme, colors):
        """Rounded parts of the word card in its own colour theme."""
        if (skin.name, theme) in self.themes:
            return
        self.themes.add((skin.name, theme))
        style, px, box = ttk.Style(self.root), self.px, self.box
        bg, line = colors["bg"], colors["line"]
        self._element(style, f"WLChip{theme}.background", box(line, None, 9, bg), radius=9)
        for name, color in (("Chip", colors["link"]), ("ChipMuted", colors["dim"])):
            style.layout(f"{name}{theme}.TLabel", [(f"WLChip{theme}.background", {"sticky": "nsew", "children": [
                ("Label.padding", {"sticky": "nsew", "children": [("Label.label", {"sticky": "nsew"})]})]})])
            style.configure(f"{name}{theme}.TLabel", background=bg, foreground=color, padding=(px(9), px(4)))
        self._accent(style, f"WLPopup{theme}.border", bg)
        self._button_layout(style, f"Popup{theme}.TButton", f"WLPopup{theme}.border")
        style.configure(f"Popup{theme}.TButton", background=bg, foreground=skin.ON_ACCENT, padding=(px(14), px(8)),
                        borderwidth=0, relief="flat")
        self._element(style, f"WLSaved{theme}.border", box(line, behind=bg), ("focus", box(line, colors["link"], behind=bg)))
        self._button_layout(style, f"PopupSaved{theme}.TButton", f"WLSaved{theme}.border")
        style.configure(f"PopupSaved{theme}.TButton", background=bg, foreground=colors["dim"],
                        padding=(px(14), px(8)), borderwidth=0, relief="flat")
        for name in (f"Popup{theme}.TButton", f"PopupSaved{theme}.TButton"):
            style.map(name, background=[], foreground=[])
        self._bar(style, f"Popup{theme}.Vertical.TScrollbar", "Vertical", bg, colors["border"], colors["dim"])


def design(widget) -> Design:
    root = widget._root()
    return getattr(root, "_word_lookup_design", None) or Design(root)


def icon(widget, name, color=None, size=18):
    return design(widget).icon(name, color, size)


def title_bar(window):
    """Dark or light like the rest. Windows 10 2004+ and 11; older systems keep their ordinary title bar."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        from ctypes import wintypes
        window.update_idletasks()
        handle, enabled = wintypes.HWND(int(window.wm_frame(), 16)), ctypes.c_int(int(skin.name == "dark"))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
        # Without it a window already shown keeps the former bar until it is moved: no size, position, order, activation.
        ctypes.windll.user32.SetWindowPos(handle, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    except (AttributeError, OSError, ValueError, tk.TclError):
        return


# ---------- parts of a settings page ----------
def wrap(label, margin=4):
    """Wrap a label to the width it really has, at any window size."""
    label.bind("<Configure>", lambda event: label.configure(wraplength=max(80, event.width - margin)))
    return label


def note(parent, text="", variable=None, style="Dim.TLabel", pady=(2, 6)):
    options = {"textvariable": variable} if variable is not None else {"text": text}
    label = ttk.Label(parent, style=style, justify="left", wraplength=520, **options)
    label.pack(fill="x", pady=pady)
    if variable is not None:
        # An empty status takes no line.
        normal = label.cget("font") or (FONT, 10)
        def resize(*_args):
            if label.winfo_exists():
                label.configure(font=normal if variable.get() else (FONT, 1))
        label._trace = variable.trace_add("write", resize)
        label.bind("<Destroy>", lambda _e: variable.trace_remove("write", label._trace))
        resize()
    return wrap(label)


def section(parent, title="", hint=""):
    """A heading on the page and a rounded card under it; returns the card's content frame."""
    d = design(parent)
    outer = ttk.Frame(parent, style="Page.TFrame")
    outer.pack(fill="x", pady=(0, d.px(20)))
    if title:
        ttk.Label(outer, text=title, style="Section.TLabel").pack(anchor="w", pady=(0, d.px(3 if hint else 8)))
    if hint:
        note(outer, hint, style="PageDim.TLabel", pady=(0, d.px(8)))
    card = ttk.Frame(outer, style="Card.TFrame", padding=(d.px(16), d.px(10)))
    card.pack(fill="x")
    return card


def line(card):
    ttk.Frame(card, style="Line.TFrame", height=1).pack(fill="x", pady=design(card).px(6))


def row(card, title, hint=""):
    """A setting: its name on the left; pack the control into the returned frame on the right."""
    d = design(card)
    box = ttk.Frame(card)
    box.pack(fill="x", pady=d.px(4))
    control = ttk.Frame(box)
    control.pack(side="right", padx=(d.px(16), 0))
    text = ttk.Frame(box)
    text.pack(side="left", fill="x", expand=True)
    wrap(ttk.Label(text, text=title, justify="left", wraplength=260)).pack(fill="x")
    if hint:
        note(text, hint, pady=(1, 0))
    return control


def switch(card, title, variable, hint="", command=None):
    options = {"command": command} if command else {}
    box = ttk.Checkbutton(card, text=title, variable=variable, style="Switch.TCheckbutton", **options)
    box.pack(fill="x", pady=(1, 0))

    def fit(event):
        available = event.width - design(card).px(68)
        width = max((width for width in SWITCH_WIDTHS if width <= available), default=SWITCH_WIDTHS[0])
        style = f"W{width}.Switch.TCheckbutton"
        if str(box.cget("style")) != style:
            box.configure(style=style)
    box.bind("<Configure>", fit)
    if hint:
        note(card, hint, pady=(0, 6))
    return box


def actions(card, *buttons, style="TButton"):
    """A wrapping row of (text, command[, icon]) buttons."""
    d = design(card)
    flow = ttk.Frame(card, style="Page.TFrame" if style.startswith("Page") else "TFrame")
    flow.pack(fill="x", pady=(d.px(6), d.px(4)))
    made = []
    for text, command, *extra in buttons:
        options = {"image": d.icon(extra[0], skin.TEXT, 16), "compound": "left"} if extra else {}
        made.append(ttk.Button(flow, text=f" {text}" if extra else text, command=command, style=style, **options))

    def arrange(event=None):
        available, x, line_no, column = event.width if event else 10_000, 0, 0, 0
        for button in made:
            width = button.winfo_reqwidth() + d.px(8)
            if x and x + width > available + d.px(8):
                x, line_no, column = 0, line_no + 1, 0
            button.grid(row=line_no, column=column, padx=(0, d.px(8)), pady=(0, d.px(4)), sticky="w")
            x, column = x + width, column + 1
    flow.bind("<Configure>", arrange)
    arrange()
    return made


def details(card, label, text):
    """A long explanation stays one click away."""
    d = design(card)
    box = ttk.Frame(card)
    box.pack(fill="x")
    body = ttk.Label(box, text=text, style="Dim.TLabel", justify="left", wraplength=520)
    wrap(body)

    def toggle():
        if body.winfo_manager():
            body.pack_forget()
        else:
            body.pack(fill="x", padx=d.px(8), pady=(0, d.px(6)))
        button.configure(image=d.icon("down" if body.winfo_manager() else "right", skin.DIM, 14))
    button = ttk.Button(box, text=f" {label}", style="Ghost.TButton", command=toggle, compound="left",
                        image=d.icon("right", skin.DIM, 14))
    button.pack(anchor="w")
    return button


class Tooltip:
    """A name for an icon button, after a short pause under the pointer."""

    def __init__(self, widget, text):
        self.widget, self.text, self.timer, self.window = widget, text, None, None
        widget.bind("<Enter>", self._wait, add="+")
        for event in ("<Leave>", "<Button-1>", "<Destroy>"):
            widget.bind(event, self._hide, add="+")

    def _wait(self, _event):
        self._hide()
        self.timer = self.widget.after(500, self._show)

    def _show(self):
        self.timer = None
        self.window = window = tk.Toplevel(self.widget)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        tk.Label(window, text=self.text, bg=skin.RAISED, fg=skin.TEXT, font=(FONT, 9), padx=8, pady=4).pack()
        window.update_idletasks()
        x = self.widget.winfo_rootx() + (self.widget.winfo_width() - window.winfo_reqwidth()) // 2
        window.geometry(f"+{x}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 4}")
        window.deiconify()

    def _hide(self, _event=None):
        try:
            if self.timer:
                self.widget.after_cancel(self.timer)
            if self.window:
                self.window.destroy()
        except tk.TclError:
            pass  # The card is already closed together with its tooltip.
        self.timer = self.window = None
