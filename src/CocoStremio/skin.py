"""Skins are written for 1920x1080 and scaled to the current GUI size."""
import os
import re

from enigma import addFont, getDesktop

from . import theme

PAPER = "#00eef2ea"
current = None  # (background, accent)


def use(background, accent):
	"""Sets the colours for all screens made from now on. INK is the background and AMBER the highlight, whatever the theme."""
	global current, INK, PANEL, MUTED, GONE, AMBER, BROWN
	current = (background, accent)
	INK, PANEL, _circle, _off, GONE, MUTED = ("#00" + color for color in theme.shades(background))
	AMBER, BROWN = ("#00" + color for color in theme.ACCENTS[accent])


use(*theme.NORMAL)


def _own_font():
	"""Letters and one-colour emoji in one font, only for CocoStremio. Other fonts of the receiver stay as they are."""
	path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "cocostremio.ttf")
	if os.path.exists(path):
		for more in ((), (0,)):  # Some images want one more argument.
			try:
				addFont(path, "CocoStremioSans", 100, 0, *more)
				return "CocoStremioSans"
			except TypeError:
				continue
	return "Regular"


FONT = _own_font()


def factor():
	return getDesktop(0).size().width() / 1920.0


def px(value):
	return int(round(value * factor()))


def label(name, x, y, w, h, size=28, color=PAPER, back=None, extra=""):
	return ('<widget name="%s" position="%d,%d" size="%d,%d" font="%s;%d" foregroundColor="%s" '
		'backgroundColor="%s" zPosition="2" %s />') % (name, x, y, w, h, FONT, size, color, back or INK, extra)


def box(x, y, w, h, color, z=2):
	return '<eLabel position="%d,%d" size="%d,%d" backgroundColor="%s" zPosition="%d" />' % (x, y, w, h, color, z)


def picture(name, x, y, w, h, z=4):
	return '<widget name="%s" position="%d,%d" size="%d,%d" zPosition="%d" />' % (name, x, y, w, h, z)


def fade(name, x, y):
	"""Lets a picture of 1060x596 run into the background at the left and at the bottom."""
	return '<widget name="%s" position="%d,%d" size="1060,596" pixmap="%s" alphatest="blend" zPosition="2" />' % (name, x, y, icon("fade", 1060, 707))


def edge(name, side, x, y, height):
	"""Lets the poster at the left or right edge of the screen run into the background."""
	return '<widget name="%s" position="%d,%d" size="52,%d" pixmap="%s" alphatest="blend" zPosition="5" />' % (name, x, y, height, icon("edge_" + side, 52, 35))


def menu(name, x, y, w, h, row=52, size=28, chosen=None):
	# The offset puts the text in the middle of the row. OpenPLi 9 ignores valign here; where it works, both agree.
	return ('<widget name="%s" position="%d,%d" size="%d,%d" font="%s;%d" itemHeight="%d" textOffset="8,%d" '
		'foregroundColor="%s" backgroundColor="%s" foregroundColorSelected="%s" backgroundColorSelected="%s" '
		'valign="center" scrollbarMode="showOnDemand" zPosition="2" />') % ((name, x, y, w, h, FONT, size, row, row / 2 - size * .65, PAPER, INK) + (chosen or (INK, AMBER)))


KEYS = ("red", "green", "yellow", "blue")


def icon(name, large, small):
	return theme.picture("%s_%d" % (name, large if factor() > .9 else small), *current)


def button(name, color, x, y):
	"""Picture of a remote-control button. Belongs to a Pixmap() of the screen."""
	path = icon(color, 36, 24)
	return '<widget name="%s" position="%d,%d" size="36,24" pixmap="%s" zPosition="6" />' % (name, x, y, path)


def keys(y=1030, count=4):
	out = []
	for index, color in enumerate(KEYS[:count]):
		x = 60 + index * 340
		out.append(button("icon_" + color, color, x, y + 4))
		out.append(label("key_" + color, x + 50, y - 2, 280, 36, 26, MUTED, INK, 'valign="center"'))
	return "".join(out)


def screen(name, body, back=None):
	xml = '<screen name="%s" position="0,0" size="1920,1080" flags="wfNoBorder" backgroundColor="%s">%s</screen>' % (name, back or INK, body)
	scale = factor()

	def numbers(match):
		return re.sub(r"\d+", lambda n: str(max(1, int(round(int(n.group()) * scale))) if n.group() != "0" else 0), match.group())
	return re.sub(r'(?:position|size|itemHeight|textOffset|borderWidth)="[^"]*"|;\d+"', numbers, xml)
