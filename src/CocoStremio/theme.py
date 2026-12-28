"""Colours of the themes, and the pictures in icons/ in those colours."""
import base64
import colorsys
import json
import os
import re
import shutil
import struct
import tempfile
import zlib

from . import VERSION

ICONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
MADE = os.path.join(tempfile.gettempdir(), "cocostremio-icons")  # Memory on a receiver. They are made again when needed.
# Background, card, round button, the same when it can do nothing, its sign, grey text.
BACKGROUNDS = {
	"green": ("0d1614", "182523", "2c423d", "1d2c29", "4a5e58", "93a59d"),
	"black": ("000000", "191919", "333333", "222222", "5a5a5a", "9c9c9c"),
	"grey": ("17181a", "26282b", "3d4045", "2c2e32", "62666d", "a0a4aa"),
	"blue": ("0b1220", "162033", "2a3a57", "1b273c", "4d5d7a", "94a3bb")}
DARK = .022  # The brightest background on which the letters and all highlight colours can be read.
# The letters on them are dark, so all are bright enough. The second one lies behind bright letters.
ACCENTS = {
	"amber": ("f2a541", "5a4218"), "white": ("f2f2f2", "4a4a4a"), "red": ("ee6258", "5c2622"), "blue": ("5b9ff2", "223c5c"),
	"violet": ("b784f0", "46325c"), "green": ("63bd6c", "25482a"), "rose": ("f0628e", "5c2636")}
NORMAL = ("green", "amber")
_drawings = {}


def rgb(text):
	return tuple(int(text[n:n + 2], 16) for n in (0, 2, 4))


def light(color):
	"""How bright a colour looks, 0 to 1."""
	return sum(w * (v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), color))


def dimmed(color, most):
	"""The same colour, only as bright as allowed."""
	low, high = 0.0, 1.0
	if light(color) <= most:
		return tuple(color)
	for _step in range(12):
		middle = (low + high) / 2
		low, high = (middle, high) if light([v * middle for v in color]) <= most else (low, middle)
	return tuple(int(v * low) for v in color)


def background_of(text):
	"""A colour typed as #abc or #aabbcc, dark enough for a background. None if it is not a colour."""
	text = (text or "").strip().lstrip("#").lower()
	if re.match(r"[0-9a-f]{3}$", text):
		text = "".join(c * 2 for c in text)
	return "%02x%02x%02x" % dimmed(rgb(text), DARK) if re.match(r"[0-9a-f]{6}$", text) else None


def shades(background):
	"""The colours that belong to a background, which is a name or six hex digits."""
	if background in BACKGROUNDS:
		return BACKGROUNDS[background]
	return (background,) + tuple("%02x%02x%02x" % tuple(int(v + (255 - v) * part + .5) for v in rgb(background)) for part in (.07, .18, .11, .33, .62))


def palette():
	"""Rows of ten dark colours to choose from: grey, then around the colour circle."""
	rows = []
	for grey, strength, most in ((0, .45, .005), (.004, .45, .012), (.009, .45, .021), (.015, .85, .009), (.021, .85, .021)):
		colors = [dimmed((255, 255, 255), grey)] + [dimmed([v * 255 for v in colorsys.hsv_to_rgb(n / 9.0, strength, 1)], most) for n in range(9)]
		rows.append(["%02x%02x%02x" % c for c in colors])
	return rows


for _name, _color in (("purple", "170f24"), ("red", "1e0e10"), ("brown", "1b140d")):
	BACKGROUNDS[_name] = shades(_color)


def picture(name, background, accent):
	"""Path of a picture in the colours of the theme. If it cannot be made it is the one of the normal look."""
	normal = os.path.join(ICONS, name + ".png")
	if (background, accent) == NORMAL:
		return normal
	folder = os.path.join(MADE, "%s-%s-%s" % (VERSION, background, accent))
	path = os.path.join(folder, name + ".png")
	if os.path.exists(path):
		return path
	try:
		if not _drawings:
			with open(os.path.join(ICONS, "theme.json")) as handle:
				_drawings.update(json.load(handle))
		data = draw(_drawings[name], background, accent)
		if not os.path.isdir(folder):
			shutil.rmtree(MADE, ignore_errors=True)  # Those of the last theme.
			os.makedirs(folder)
		with open(path + ".new", "wb") as out:
			out.write(data)
		os.replace(path + ".new", path)
		return path
	except (OSError, KeyError, ValueError, zlib.error):
		return normal


def draw(drawing, background, accent):
	back, card, circle, off, sign, _muted = (rgb(c) for c in shades(background))
	theme = (back, card, rgb(ACCENTS[accent][0]), circle, off, sign)  # The order of THEME in icons.py.
	width, height = drawing["size"]
	points = zlib.decompress(base64.b64decode(drawing["data"]))
	if "colors" in drawing:
		colors = [[min(255, max(0, int(c[n] + sum(share * shade[n] for share, shade in zip(c[3:], theme)) / 100.0 + .5))) for n in range(3)] for c in drawing["colors"]]
		planes = [points.translate(bytes(c[n] for c in colors) + bytes(256 - len(colors))) for n in range(3)]
	else:
		planes = [bytes([value]) * len(points) for value in back] + [points]
	count = len(planes)
	pixels = bytearray(len(points) * count)
	for n, plane in enumerate(planes):
		pixels[n::count] = plane
	line = width * count
	rows = b"".join(b"\0" + pixels[y * line:(y + 1) * line] for y in range(height))

	def chunk(kind, data):
		return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
	return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6 if count == 4 else 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b"")
