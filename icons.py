#!/usr/bin/env python3
"""Draw the remote-control button icons into src/CocoStremio/icons. Needs only Python.

Colours of the theme are kept apart while drawing: a colour is (red, green, blue) and then the shares of the theme colours in THEME.
So the same drawing gives the PNG files of the normal look and theme.json, from which the receiver makes those of the other themes.

They are opaque on the background colour of CocoStremio, so the receiver needs no blending. Only "fade" and "edge" lie on pictures.
"""
import base64, json, multiprocessing, os, struct, zlib

# Background, card, highlight, round button, the same when it can do nothing, and its sign.
THEME = ((13, 22, 20), (24, 37, 35), (242, 165, 65), (44, 66, 61), (29, 44, 41), (74, 94, 88))


def plain(*color):
	return color + (0,) * len(THEME)


def themed(number):
	return (0, 0, 0) + tuple(int(n == number) for n in range(len(THEME)))


BACK, PANEL, AMBER, CIRCLE, OFF, OFF_SIGN = (themed(n) for n in range(len(THEME)))
PAPER = plain(238, 242, 234)
COLORS = {"red": plain(222, 56, 50), "green": plain(52, 168, 83), "yellow": plain(240, 196, 40), "blue": plain(52, 120, 222), "menu": plain(108, 122, 118)}


def mix(a, b, t):
	return tuple(x + (y - x) * t for x, y in zip(a, b))


def inside(x, y, w, h, r):
	dx, dy = max(r - x, x - (w - r), 0), max(r - y, y - (h - r), 0)
	return dx * dx + dy * dy <= r * r


def pixel(name, x, y):
	"""Colour at a point of a 36x24 key: dark rim, shaded cap, soft light at the top."""
	if not inside(x, y, 36, 24, 7):
		return BACK
	color = COLORS[name]
	if not inside(x - 1.5, y - 1.5, 33, 20, 5.5):
		return mix(color, plain(0, 0, 0), .55)
	shade = mix(mix(color, plain(255, 255, 255), .22), mix(color, plain(0, 0, 0), .18), (y - 1.5) / 20)
	if inside(x - 4, y - 3.5, 28, 5, 2.5):
		shade = mix(shade, plain(255, 255, 255), .32)
	if name == "menu" and 11 <= x <= 25 and any(abs(y - line) <= 1 for line in (8, 12, 16)):
		return plain(238, 242, 234)
	return shade


def watched(x, y):
	"""A white check on green, 40x40, for the corner of a poster."""
	for (ax, ay), (bx, by) in (((10, 20.5), (17, 27.5)), ((17, 27.5), (30, 12.5))):
		t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
		if (x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2 <= 2.4 ** 2:
			return plain(255, 255, 255)
	return plain(30, 142, 72) if 2 <= x and y <= 38 else BACK


SIGNS = {  # Lines in a circle of 64.
	"up": (((32, 46), (32, 19)), ((32, 18), (21, 29)), ((32, 18), (43, 29))),
	"down": (((32, 18), (32, 45)), ((32, 46), (21, 35)), ((32, 46), (43, 35))),
	"remove": (((22, 22), (42, 42)), ((42, 22), (22, 42))),
	"pick": (), "picked": (((20, 33), (28, 41)), ((28, 41), (44, 24))),
	"seen": (), "unseen": (((20, 20), (44, 44)),)}


def eye(x, y):
	def almond(radius):
		return all((x - 32) ** 2 + (y - 32 - side) ** 2 <= radius ** 2 for side in (-9, 9))
	return (almond(19.5) and not almond(16.5)) or (x - 32) ** 2 + (y - 32) ** 2 <= 4.2 ** 2


def sign(name, state):
	"""A round button on a card: normal, "on" for the chosen one and "off" when it can do nothing."""
	circle, line = {"": (CIRCLE, PAPER), "on": (AMBER, BACK), "off": (OFF, OFF_SIGN)}[state]

	def draw(x, y):
		x, y = x * 64, y * 64
		for (ax, ay), (bx, by) in SIGNS[name]:
			t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
			if (x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2 <= 2.6 ** 2:
				return line
		if name.endswith("seen") and eye(x, y):
			return line
		return circle if (x - 32) ** 2 + (y - 32) ** 2 <= 31 ** 2 else PANEL
	return draw


def fade(width, height):
	"""The background colour, solid at the left and at the bottom and clear at the top right."""
	def soft(t):
		t = max(0, min(1, t))
		return t * t * (3 - 2 * t)
	rows = bytearray()
	for y in range(height):
		rows.append(0)
		for x in range(width):
			clear = soft((x / width - .02) / .55) * soft((1 - (y + 1) / height) / .5)
			rows += bytes(THEME[0] + (int(255 * (1 - clear * .92) + .5),))
	return packed(width, height, 6, rows), clear_only(width, height, rows)


def edge(width, height, left):
	"""The background colour, solid at the edge of the screen and clear 40 of 52 points further in."""
	rows = bytearray()
	for y in range(height):
		rows.append(0)
		for x in range(width):
			t = min(1, (width - 1 - x if left else x) / width * 52 / 40)
			rows += bytes(THEME[0] + (int(255 * (.15 + .85 * t) + .5),))
	return packed(width, height, 6, rows), clear_only(width, height, rows)


def card(chosen, high=84, r=18, wide=1800):
	def draw(x, y):
		x, y = x * wide, y * high
		if not inside(x, y, wide, high, r):
			return BACK
		return AMBER if chosen and not inside(x - 4, y - 4, wide - 8, high - 8, r - 4) else PANEL
	return draw


def color(mixed):
	"""A mixed colour in the normal theme."""
	return tuple(mixed[n] + sum(share * theme[n] for share, theme in zip(mixed[3:], THEME)) for n in range(3))


def clear_only(width, height, rows):
	"""For theme.json: only how solid each point is, the colour is that of the background."""
	return {"size": (width, height), "data": base64.b64encode(zlib.compress(bytes(rows[y * (width * 4 + 1) + 4 + x * 4 + 0] for y in range(height) for x in range(width)), 9)).decode()}


def png(name, width, height, samples=5, draw=None):
	rows, points = bytearray(), []
	for py in range(height):
		rows.append(0)
		for px in range(width):
			total = [0] * len(BACK)
			for sy in range(samples):
				for sx in range(samples):
					fx, fy = (px + (sx + .5) / samples) / width, (py + (sy + .5) / samples) / height
					c = draw(fx, fy) if draw else watched(fx * 40, fy * 40) if name == "watched" else pixel(name, fx * 36, fy * 24)
					total = [a + b for a, b in zip(total, c)]
			point = [t / samples ** 2 for t in total]
			points.append(point)
			rows += bytes(int(t + .5) for t in color(point))
	for step in (1, 2, 4, 6, 8, 12):  # Few enough colours for one byte per point.
		found = {}
		index = [found.setdefault(tuple(round(v / step) * step for v in p[:3]) + tuple(round(v * 100 / step) * step for v in p[3:]), len(found)) for p in points]
		if len(found) <= 256:
			break
	return packed(width, height, 2, rows), {"size": (width, height), "colors": list(found), "data": base64.b64encode(zlib.compress(bytes(index), 9)).decode()}


def packed(width, height, kind_of_colour, rows):
	def chunk(kind, data):
		return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
	return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind_of_colour, 0, 0, 0))
		+ chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def jobs():
	"""(file name, function, arguments)"""
	for name in COLORS:
		for width, height in ((36, 24), (24, 16)):
			yield "%s_%d" % (name, width), png, (name, width, height)
	for size in (40, 27):
		yield "watched_%d" % size, png, ("watched", size, size)
	for name in SIGNS:
		for state in {"pick": ("",), "picked": ("on",)}.get(name, ("", "on", "off")):
			for size in (64, 43):
				yield "row_%s%s_%d" % (name, "_" + state if state else "", size), signed, (name, state, size)
	for name, high, wide in (("card", 84, 1800), ("slim", 56, 1800), ("line", 56, 1130)):
		for chosen in (False, True):
			for width, height in ((wide, high), (int(wide / 1.5), 37 if high == 56 else 56)):
				yield "%s%s_%d" % (name, "_on" if chosen else "", width), carded, (width, height, chosen, high, wide)
	for width, height in ((1060, 596), (707, 397)):
		yield "fade_%d" % width, fade, (width, height)
	for side in ("left", "right"):
		for width, height in ((52, 270), (35, 180)):
			yield "edge_%s_%d" % (side, width), edge, (width, height, side == "left")


def signed(name, state, size):
	return png(name, size, size, draw=sign(name, state))


def carded(width, height, chosen, high, wide):
	return png("card", width, height, 3, card(chosen, high, 18 if high == 84 else 14, wide))


def run(job):
	name, function, arguments = job
	return (name,) + function(*arguments)


if __name__ == "__main__":
	folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "CocoStremio", "icons")
	os.makedirs(folder, exist_ok=True)
	theme = {}
	with multiprocessing.Pool(max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
		for name, picture, theme[name] in pool.imap(run, sorted(jobs(), key=lambda j: -j[2][-3] if j[1] is carded else 0)):
			with open(os.path.join(folder, name + ".png"), "wb") as out:
				out.write(picture)
	with open(os.path.join(folder, "theme.json"), "w") as out:
		json.dump(theme, out, separators=(",", ":"))
