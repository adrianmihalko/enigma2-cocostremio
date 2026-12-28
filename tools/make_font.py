#!/usr/bin/env python3
"""Build src/CocoStremio/fonts/cocostremio.ttf: Liberation Sans with the symbols of Noto Emoji,
and the shapes and colours (colors.txt) of Twemoji Mozilla.

Usage: make_font.py LiberationSans-Regular.ttf NotoEmoji[wght].ttf Twemoji.Mozilla.ttf     (needs python3-fonttools)
Only needed to change the font. Licenses: fonts/OFL.txt.
Enigma2 draws one symbol at a time, so joined emoji appear as their parts. src/CocoStremio/emoji.py puts the shapes together.
"""
import copy
import os
import sys

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.varLib import instancer

COLOR_SCALE, COLOR_DROP, MOST = .92, 0, 8
SCALE, DROP = .74, -40  # Makes a symbol about as high as a line of text.
# Joiners, variation selectors and skin tones would only show as boxes.
EMPTY = [0x200d, 0xfe0e, 0xfe0f, 0x20e3] + list(range(0x1f3fb, 0x1f400))

text = TTFont(sys.argv[1])
emoji = instancer.instantiateVariableFont(TTFont(sys.argv[2]), {"wght": 600})
for table in ("hdmx", "LTSH", "VDMX", "GDEF", "GPOS", "GSUB", "DSIG", "FFTM"):
	if table in text:
		del text[table]
cmap = dict(text.getBestCmap())
glyphs = emoji.getGlyphSet()
order = text.getGlyphOrder()
text["glyf"]  # Loads the table before glyphs are added.


def add(name, glyph, advance):
	text["glyf"][name] = glyph
	text["hmtx"][name] = (advance, getattr(glyph, "xMin", 0) or 0)


add("e.empty", TTGlyphPen(None).glyph(), 0)
for code in EMPTY:
	cmap[code] = "e.empty"
for code in range(26):  # A flag is a pair of these. Show its two letters.
	cmap[0x1f1e6 + code] = cmap[65 + code]
for code, source in sorted(emoji.getBestCmap().items()):
	if code in cmap or code < 0x2000 or 0xe0000 <= code:
		continue
	name = "e.%x" % code
	pen, record = TTGlyphPen(None), DecomposingRecordingPen(glyphs)
	glyphs[source].draw(record)
	record.replay(TransformPen(pen, (SCALE, 0, 0, SCALE, 0, DROP)))
	glyph = pen.glyph()
	glyph.recalcBounds(text["glyf"])
	add(name, glyph, int(glyphs[source].width * SCALE))
	cmap[code] = name

# Colour: every shape becomes a character without width, the last one of an emoji has the width.
color = TTFont(sys.argv[3])
palette, layers, shapes = color["CPAL"].palettes[0], color["COLR"].ColorLayers, color.getGlyphSet()
size = text["head"].unitsPerEm / color["head"].unitsPerEm * COLOR_SCALE
signs = {chr(c): n for c, n in color.getBestCmap().items() if 0x2190 <= c < 0x3300 or 0x1f000 <= c < 0x1fb00}
for lookup in color["GSUB"].table.LookupList.Lookup:
	for part in lookup.SubTable:
		part = getattr(part, "ExtSubTable", part)
		back = {n: c for c, n in color.getBestCmap().items()}
		for first, ligatures in getattr(part, "ligatures", {}).items():
			for ligature in ligatures:
				codes = [back.get(n, 0) for n in [first] + ligature.Component]
				if len(codes) == 2 and all(0x1f1e6 <= c <= 0x1f1ff for c in codes):
					signs["".join(map(chr, codes))] = ligature.LigGlyph


def shape(names, width):
	pen = TTGlyphPen(None)
	for name in names:
		record = DecomposingRecordingPen(shapes)
		shapes[name].draw(record)
		record.replay(TransformPen(pen, (size, 0, 0, size, 0, COLOR_DROP)))
	glyph = pen.glyph()
	glyph.recalcBounds(text["glyf"])
	return glyph, width


def area(names):
	glyph = shape(names, 0)[0]
	return (glyph.xMax - glyph.xMin) * (glyph.yMax - glyph.yMin) if glyph.numberOfContours else 0


code, seen, lines = 0xf0000, {}, []
for sign, base in sorted(signs.items()):
	stack = []
	for layer in layers.get(base, []):
		c = palette[layer.colorID]
		value = "%02x%02x%02x" % (c.red, c.green, c.blue)
		if stack and stack[-1][1] == value:
			stack[-1][0].append(layer.name)
		else:
			stack.append(([layer.name], value))
	stack = [entry for entry in stack if area(entry[0])]
	largest = sorted(stack, key=lambda entry: -area(entry[0]))[:MOST]  # The rest cannot be seen at this size.
	stack = [entry for entry in stack if entry in largest]
	if not stack:
		continue
	line = ""
	for number, (names, value) in enumerate(stack):
		width = int(color["hmtx"][base][0] * size) if number == len(stack) - 1 else 0
		key = (tuple(names), width)
		if key not in seen:
			seen[key] = code
			add("c.%x" % code, *shape(names, width))
			cmap[code] = "c.%x" % code
			code += 1
		line += "%05x%s" % (seen[key], value)
	lines.append("%s\t%s\n" % (sign, line))

tables = []
for platform, encoding, kind in ((0, 3, 4), (3, 1, 4), (0, 4, 12), (3, 10, 12)):
	table = CmapSubtable.newSubtable(kind)
	table.platformID, table.platEncID, table.language = platform, encoding, 0
	table.cmap = {c: n for c, n in cmap.items() if kind == 12 or c < 0x10000}
	tables.append(table)
text["cmap"].tables = tables
text["post"].formatType = 3.0  # Without glyph names.
names = text["name"]
names.names = []
for number, value in ((0, "Digitized data copyright Google Corporation and Red Hat, Inc. (Liberation). Copyright 2013 Google LLC (Noto Emoji). Twemoji graphics copyright Twitter, Inc and other contributors, CC BY 4.0."),
		(1, "CocoStremio Sans"), (2, "Regular"), (3, "CocoStremio Sans Regular"), (4, "CocoStremio Sans"), (5, "Version 1.0"), (6, "CocoStremioSans"),
		(13, "Licensed under the SIL Open Font License, Version 1.1"), (14, "https://openfontlicense.org")):
	names.setName(value, number, 3, 1, 0x409)
folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "CocoStremio", "fonts")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, "cocostremio.ttf")
text.save(path)
with open(os.path.join(folder, "colors.txt"), "w", encoding="utf-8") as f:
	f.writelines(lines)
print("%d colour emoji of %d shapes" % (len(lines), len(seen)))
print("%d characters, %d KB" % (len(cmap), os.path.getsize(path) // 1024))
