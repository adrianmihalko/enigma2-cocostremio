"""Makes the logo files from dog.png, the dog of the Coconut logo at one picture point per drawn pixel. Run: python3 -I make.py"""
import os
from PIL import Image, ImageDraw
os.chdir(os.path.dirname(os.path.abspath(__file__)))
DARK, WOOD, LIGHT, SHADE = "#222024", "#a0673c", "#c98d56", "#7d4a2c"
SKY, SUN, TEAL, CREAM = "#ffd45e", "#ffe28c", "#5fc0c0", "#fff6e0"


def rounded(d, x0, y0, x1, y1, fill, cut=2):
	"""A rectangle with stepped corners, as in pixel art."""
	for step in range(cut + 1):
		d.rectangle((x0 + cut - step, y0 + step * (step + 1) // 2 if step < cut else y0 + cut, x1 - cut + step, y1 - (step * (step + 1) // 2 if step < cut else cut)), fill=fill)


def tv():
	im = Image.new("RGBA", (96, 94), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
	for x0, x1 in ((42, 24), (47, 68)):  # Antennas.
		for wide, color in ((3, DARK), (1, "#b9bcc4")):
			steps = 16
			for n in range(steps + 1):
				x, y = round(x0 + (x1 - x0) * n / steps), 17 - n
				d.rectangle((x - wide // 2, y - wide // 2, x + wide // 2, y + wide // 2), fill=color)
		rounded(d, x1 - 2, 0, x1 + 2, 4, DARK, 1); d.rectangle((x1 - 1, 1, x1 + 1, 3), fill="#e23e42"); d.point((x1 - 1, 1), "#ff9a8a")
	rounded(d, 36, 13, 54, 20, DARK); d.rectangle((38, 15, 52, 20), fill=SHADE)
	for x in (14, 73):  # Legs.
		d.rectangle((x, 84, x + 8, 93), fill=DARK); d.rectangle((x + 2, 84, x + 6, 91), fill=SHADE); d.rectangle((x + 2, 84, x + 3, 91), fill=WOOD)
	rounded(d, 0, 17, 95, 87, DARK, 3)
	rounded(d, 2, 19, 93, 85, WOOD, 2)
	d.rectangle((4, 19, 91, 20), fill=LIGHT); d.rectangle((2, 21, 3, 82), fill=LIGHT)
	d.rectangle((4, 83, 91, 85), fill=SHADE); d.rectangle((92, 22, 93, 83), fill=SHADE)
	for x, y, w in ((8, 22, 14), (40, 22, 9), (60, 82, 12), (20, 82, 18)): d.rectangle((x, y, x + w, y), fill=SHADE)
	rounded(d, 5, 23, 76, 81, DARK, 3)
	screen = Image.new("RGBA", (68, 55), SKY); s = ImageDraw.Draw(screen)
	for y in range(55):  # Light behind the dog.
		for x in range(68):
			if ((x - 40) ** 2 + (y - 22) ** 2) ** .5 < 31: s.point((x, y), SUN)
	screen.alpha_composite(Image.open("dog.png").convert("RGBA").crop((13, 0, 80, 53)), (0, 3))
	for x, y in [(x, y) for x in (0, 67) for y in range(2)] + [(1, 0), (66, 0)] + [(x, 54 - y) for x in (0, 67) for y in range(2)] + [(1, 54), (66, 54)]: s.point((x, y), DARK)
	for x, y in ((3, 6), (3, 7), (3, 8), (3, 9), (4, 4), (4, 5), (5, 3), (6, 3)): s.point((x, y), "#ffffff")  # Glass.
	im.alpha_composite(screen, (7, 25))
	for y, turn in ((25, 0), (40, 1)):  # Knobs.
		rounded(d, 79, y, 90, y + 11, DARK, 2); rounded(d, 81, y + 2, 88, y + 9, CREAM, 1); d.rectangle((82, y + 9, 87, y + 9), fill="#d9c9a8")
		d.rectangle((84, y + 3, 85, y + 6) if not turn else (85, y + 5, 87, y + 6), fill="#e23e42")
	for y in range(57, 77, 4): d.rectangle((80, y, 89, y + 1), fill=DARK)
	return im


LETTERS = {
	"C": "..#####..|.#######.|####.####|###...###|###......|###......|###......|###...###|####.####|.#######.|..#####..",
	"O": None,
	"S": "..#####..|.#######.|###...###|###......|######...|.#######.|...######|......###|###...###|.#######.|..#####..",
	"T": "#########|#########|#########|...###...|...###...|...###...|...###...|...###...|...###...|...###...|...###...",
	"R": "#######..|########.|###..####|###...###|###..####|########.|#######..|###.###..|###..###.|###..####|###...###",
	"E": "########|########|########|###.....|#######.|#######.|###.....|###.....|########|########|########",
	"M": "##.....##|###...###|####.####|#########|#########|#########|###.#.###|###...###|###...###|###...###|###...###",
	"I": "|".join(["###"] * 11)}
COCONUT = ("..bbbb..|.bbbbbb.|bbccccbb|bccccccd|bcceeccd|bceeeecd|bceeeecd|bcceeccd|bccccccd|ddccccdd|.dddddd.").split("|")


def word(text):
	colors = {"b": "#a0673c", "c": "#fffaf0", "d": "#7d4a2c", "e": "#bdeef0"}
	width = sum(len((LETTERS[c] or COCONUT[0]).split("|")[0] if LETTERS[c] else COCONUT[0]) + 2 for c in text) + 2
	fill = Image.new("RGBA", (width, 16), (0, 0, 0, 0)); x = 2
	for c in text:
		rows = LETTERS[c].split("|") if LETTERS[c] else COCONUT
		for y, row in enumerate(rows):
			for i, v in enumerate(row):
				if v != ".": fill.putpixel((x + i, y + 2), tuple(bytes.fromhex(colors[v][1:])) + (255,) if v in colors else ((255, 212, 77, 255) if y < 4 else (249, 165, 58, 255) if y < 8 else (242, 122, 44, 255)))
		x += len(rows[0]) + 2
	out = Image.new("RGBA", fill.size, (0, 0, 0, 0)); a = fill.getchannel("A").load()
	for y in range(16):
		for i in range(width):
			if any(a[i + dx, y + dy] for dx in (-1, 0, 1) for dy in (-2, -1, 0, 1) if 0 <= i + dx < width and 0 <= y + dy < 16): out.putpixel((i, y), (58, 26, 31, 255))
	out.alpha_composite(fill); return out


def big(im, n): return im.resize((im.width * n, im.height * n), Image.NEAREST)


art = tv(); name = word("COCOSTREMIO")
big(art, 10).save("tv.png", optimize=True)
icon = Image.new("RGBA", (112, 112), TEAL); icon.alpha_composite(art, (8, 9))
for size in (1024, 512, 256, 64):
	icon.convert("RGB").resize((112 * 10, 112 * 10), Image.NEAREST).resize((size, size), Image.LANCZOS).save("icon-%d.png" % size, optimize=True)
big(name, 8).save("wordmark.png", optimize=True)
banner = Image.new("RGBA", (96 * 6 + 60 + name.width * 9, 94 * 6), (0, 0, 0, 0))
banner.alpha_composite(big(art, 6), (0, 0)); banner.alpha_composite(big(name, 9), (96 * 6 + 60, (banner.height - 16 * 9) // 2)); banner.save("banner.png", optimize=True)
# The header of the README, on yellow.
header = Image.new("RGBA", (1600, 480), (255, 205, 64, 255))
header.alpha_composite(big(art, 4), (120, (480 - 94 * 4) // 2)); header.alpha_composite(big(name, 8), (120 + 96 * 4 + 72, (480 - 16 * 8) // 2)); header.convert("RGB").save("header.png", optimize=True)
# The plugin list of Enigma2 wants 100x40. Without the antennas the TV fits at exactly half size.
plugin = Image.new("RGBA", (100, 40), (0, 0, 0, 0)); plugin.alpha_composite(art.crop((0, 14, 96, 94)).resize((48, 40), Image.BOX), (26, 0)); plugin.save("plugin.png", optimize=True)
