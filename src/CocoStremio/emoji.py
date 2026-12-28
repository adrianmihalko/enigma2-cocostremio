"""Colour emoji in the text of Enigma2, which itself can only draw one-colour characters.

cocostremio.ttf holds each emoji as a few shapes without width that lie on top of each other. Enigma2 changes the text
colour at "\\cAARRGGBB", so writing the shapes one after the other, each in its colour, gives the full picture.
fonts/colors.txt has a line for each emoji: the emoji, a tab, and for each shape 5 digits (character) and 6 (colour).
"""
import os
import re

from . import skin

_FIND = re.compile("([\U0001f1e6-\U0001f1ff]{2}|[\u2190-\u32ff\U0001f000-\U0001faff])[\ufe0e\ufe0f\U0001f3fb-\U0001f3ff]*")
_RIGHT_TO_LEFT = re.compile("[\u0590-\u08ff]")  # Enigma2 turns the order of the characters round here.
_table = None
_known = {}


def _shapes(sign):
	global _table
	if sign not in _known:
		if _table is None:
			try:
				with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "colors.txt"), "rb") as f:
					_table = b"\n" + f.read()
			except OSError:
				_table = b""
		key = b"\n" + sign.encode("utf-8") + b"\t"
		start = _table.find(key)
		found = ""
		if start >= 0:
			line = _table[start + len(key):_table.index(b"\n", start + 1)].decode("ascii")
			found = "".join("\\c00%s%s" % (line[i + 5:i + 11], chr(int(line[i:i + 5], 16))) for i in range(0, len(line), 11))
		_known[sign] = found
	return _known[sign]


def paint(text, color):
	"""color: the colour of the other text, as in the skin. An unknown emoji keeps its one-colour form."""
	if skin.FONT == "Regular" or not _FIND.search(text) or _RIGHT_TO_LEFT.search(text):
		return text

	def replace(match):
		shapes = _shapes(match.group(1))
		return shapes + "\\c" + color[1:] if shapes else match.group(0)
	return _FIND.sub(replace, text)
