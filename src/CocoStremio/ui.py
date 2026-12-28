import os
import tempfile
import time

from enigma import ePoint, eSize, eTimer

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Screens.ChoiceBox import ChoiceBox
from Screens.LocationBox import LocationBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.LoadPixmap import LoadPixmap

from . import VERSION, components, core, debug, emoji, images, lang, nuvio, qr, settings, simkl, skin, tasks, theme, webp
from .lang import _
from .player import play



class Size:
	"""Measures of the cards. The wide ones are folders of a collection."""

	def __init__(self, poster, wide, font, tops):
		self.columns, self.width, self.height, self.step = poster
		self.wide_columns, self.wide_width, self.wide_height, self.wide_step = wide
		self.font = font  # Of a title without a picture.
		self.tops = tops  # Where the rows of the home page begin.

	def card(self, wide=False):
		return (self.wide_width, self.wide_height, self.wide_step) if wide else (self.width, self.height, self.step)

	def across(self, wide=False):
		return self.wide_columns if wide else self.columns

	def pixels(self, wide=False):
		width, height, _step = self.card(wide)
		return skin.px(width), skin.px(height)


SIZES = {
	"xs": Size((16, 95, 142, 113), (9, 182, 102, 201), 15, (455, 655, 855)),
	"s": Size((13, 120, 180, 140), (7, 240, 135, 260), 18, (378, 618, 858)),
	"m": Size((11, 145, 217, 165), (6, 281, 158, 303), 21, (500, 805)),
	"l": Size((9, 180, 270, 201), (5, 341, 192, 362), 24, (455, 790))}
LARGE = SIZES["l"]  # Everywhere but on pages with rows.
LEFT = 60
SYNC_PAUSE = 300  # Reopening CocoStremio within this time does not ask Nuvio again.
NEWS_PAUSE = 12 * 3600  # New episodes of a series are looked for this often.
NEWS_COUNT = 8  # And for this many series at a time.
LOOK_PAUSES = {"nuvio": SYNC_PAUSE, "simkl": 900}  # Simkl asks for at least 15 minutes.
ACTIONS = ["OkCancelActions", "DirectionActions", "ColorActions", "MenuActions"]


def repeating(actions):
	"""OpenPLi reports a held arrow key under its own action name, OpenATV does not."""
	for name in ("left", "right", "up", "down"):
		if name in actions:
			actions[name + "Repeated"] = actions[name]
	return actions


class BaseScreen(Screen):
	def __init__(self, session):
		Screen.__init__(self, session)
		# A prefix keeps screens of the installed skin from replacing ours.
		self.skinName = "CocoStremio" + self.__class__.__name__
		self.alive = True
		self.images = images.Images()
		self.onClose.append(self._closed)

	def _closed(self):
		self.alive = False
		self.images.close()

	def background(self, work, done, wanted=None):
		tasks.api.run(work, done, lambda: self.alive and (wanted is None or wanted()))

	def add_keys(self, red="", green="", yellow="", blue=""):
		for name, value in (("key_red", red), ("key_green", green), ("key_yellow", yellow), ("key_blue", blue)):
			self[name] = Label(value)
			self[name.replace("key", "icon")] = Pixmap()

	def message(self, value):
		self.session.open(MessageBox, value, MessageBox.TYPE_INFO)


def home_size():
	"""The size that was chosen for the home page, folders and search results."""
	return SIZES.get(settings.options.poster_size.value, LARGE)


BADGE = 40
_check = []


class PosterRow:
	"""A fixed strip of poster widgets that shows a window of a list."""

	def __init__(self, screen, name, y, left=LEFT, columns=None, size=LARGE, edges=False):
		"""edges: show a slice of the titles before and after, as a sign that the row goes on."""
		self.screen, self.name, self.y, self.left, self.size = screen, name, y, left, size
		self.columns = columns = columns or size.columns
		self.shown = [0] * columns  # Not None, so the first draw hides empty slots.
		self.wide = False
		self.badged = [False] * columns
		self.edges = ("left", "right") if edges else ()
		self.beyond = dict.fromkeys(self.edges, 0)
		for side in self.edges:
			screen["%s_%s" % (name, side)], screen["%s_%s_fade" % (name, side)] = Pixmap(), Pixmap()
		for column in range(columns):
			screen["%s_t%d" % (name, column)] = Label("")
			screen["%s_p%d" % (name, column)] = Pixmap()
			screen["%s_w%d" % (name, column)] = Pixmap()

	def skin(self):
		out = []
		width, height, step = self.size.card()
		for column in range(self.columns):
			x = self.left + column * step
			out.append(skin.label("%s_t%d" % (self.name, column), x, self.y, width, height, self.size.font,
				skin.PAPER, skin.PANEL, 'halign="center" valign="center"').replace('zPosition="2"', 'zPosition="3"'))
			out.append(skin.picture("%s_p%d" % (self.name, column), x, self.y, width, height))
			out.append(skin.picture("%s_w%d" % (self.name, column), x + width - BADGE, self.y, BADGE, BADGE, 5))
		for side in self.edges:
			out.append(skin.picture("%s_%s" % (self.name, side), self._outside(side, step, self.columns), self.y, width, height))
			out.append(skin.edge("%s_%s_fade" % (self.name, side), side, 0 if side == "left" else self._outside(side, step, self.columns), self.y, height))
		return "".join(out)

	def _outside(self, side, step, columns):
		return self.left - step if side == "left" else self.left + columns * step

	def shape(self, wide):
		"""Give the same widgets the other card shape, a second set would cost memory."""
		self.wide = wide
		width, height, step = self.size.card(wide)
		for column in range(min(self.columns, self.size.across(wide))):
			for kind in "tp":
				instance = self.screen["%s_%s%d" % (self.name, kind, column)].instance
				instance.move(ePoint(skin.px(self.left + column * step), skin.px(self.y)))
				instance.resize(eSize(skin.px(width), skin.px(height)))
		for side in self.edges:
			x = self._outside(side, step, self.size.across(wide))
			picture, fade = self.screen["%s_%s" % (self.name, side)].instance, self.screen["%s_%s_fade" % (self.name, side)].instance
			picture.move(ePoint(skin.px(x), skin.px(self.y)))
			picture.resize(eSize(skin.px(width), skin.px(height)))
			fade.move(ePoint(0 if side == "left" else skin.px(x), skin.px(self.y)))
			fade.resize(eSize(skin.px(52), skin.px(height)))

	def change(self, size, y):
		"""Another size for the same widgets. They need enough columns."""
		self.size, self.y = size, y
		self.clear()
		self.shape(self.wide)
		for column in range(min(self.columns, size.columns)):
			x = self.left + column * size.step + size.width - BADGE
			self.screen["%s_w%d" % (self.name, column)].instance.move(ePoint(skin.px(x), skin.px(y)))

	def clear(self):
		for column in range(self.columns):
			self.screen["%s_t%d" % (self.name, column)].hide()
			self.screen["%s_p%d" % (self.name, column)].hide()
		self.shown = [None] * self.columns
		for side in self.edges:
			self._edge(side, None)

	def _edge(self, side, meta):
		if meta is self.beyond[side]:
			return
		self.beyond[side] = meta
		picture, fade = self.screen["%s_%s" % (self.name, side)], self.screen["%s_%s_fade" % (self.name, side)]

		def show(pixmap):
			picture.instance.setPixmap(pixmap)
			picture.show()
			fade.show()
		if not meta or not self.screen.images.request(meta.get("poster"), *self.size.pixels(self.wide), lambda: self.beyond[side] is meta, show):
			picture.hide()
			fade.hide()

	def draw(self, metas, wide=False, before=None, after=None):
		if wide != self.wide:
			self.clear()
			self.shape(wide)
		for column in range(self.columns):
			meta = metas[column] if column < len(metas) else None
			self._badge(column, bool(meta) and not wide and settings.store.watched(meta))
			if meta is self.shown[column]:
				continue
			self.shown[column] = meta
			title, picture = self.screen["%s_t%d" % (self.name, column)], self.screen["%s_p%d" % (self.name, column)]
			if meta is None:
				picture.hide()
				title.hide()
				continue
			# A picture that is at hand replaces the old one directly, without flicker.
			if not self._poster(column, meta, picture):
				picture.hide()
			title.setText(core.text(meta.get("name")))
			title.show()
		for side in self.edges:
			self._edge(side, before if side == "left" else after)

	def _badge(self, column, watched):
		"""All badges share one small picture, which is loaded when the first one is needed."""
		badge = self.screen["%s_w%d" % (self.name, column)]
		if watched and not self.badged[column]:
			if not _check:
				_check.append(LoadPixmap(skin.icon("watched", 40, 27)))
			badge.instance.setPixmap(_check[0])
		self.badged[column] = watched
		getattr(badge, "show" if watched else "hide")()

	def _poster(self, column, meta, picture):
		def show(pixmap):
			picture.instance.setPixmap(pixmap)
			picture.show()
		return self.screen.images.request(meta.get("poster"), *self.size.pixels(self.wide),
			lambda: self.shown[column] is meta, show)


def frame():
	return skin.label("cursor", 0, 0, LARGE.width + 12, LARGE.height + 12, 20, skin.AMBER, skin.AMBER)


class Glide:
	"""Moves the frame to the next poster in small steps. The selection itself never waits for it."""

	TIME, PAUSE = .12, 15  # Seconds for one way, milliseconds between two steps.
	HELD = .22  # A key that comes again within this time is held down, then the frame jumps.
	measured = 0

	def __init__(self, screen):
		self.cursor = screen["cursor"]
		self.spot = self.origin = self.goal = None
		self.started = self.asked = 0
		self.steps = 0
		self.timer = eTimer()
		self.timer.callback.append(self.advance)
		screen.onClose.append(self.timer.stop)

	def to(self, goal, direct):
		now = time.monotonic()
		held, self.asked = now - self.asked < self.HELD, now
		if goal == self.goal and not direct:
			return
		self.goal = goal
		if direct or held or self.spot is None:
			self.timer.stop()
			return self.place(goal)
		self.origin, self.started, self.steps = self.spot, now, 0
		self.timer.start(self.PAUSE)

	def advance(self):
		"""By the clock, so that a slow receiver makes fewer steps and not a longer way."""
		passed = time.monotonic() - self.started
		part = min(1, passed / self.TIME)
		self.steps += 1
		if part == 1:
			self.timer.stop()
			if Glide.measured < 5:
				Glide.measured += 1
				debug.log("frame moved in %d steps, %d ms" % (self.steps, passed * 1000))
		done = 1 - (1 - part) ** 3
		self.place(tuple(int(round(a + (b - a) * done)) for a, b in zip(self.origin, self.goal)))

	def place(self, spot):
		self.spot = spot
		self.cursor.instance.move(ePoint(*spot))


def move_cursor(screen, column, y, wide=False, left=LEFT, size=LARGE):
	width, height, step = size.card(wide)
	cursor = screen["cursor"]
	direct = not cursor.visible or not settings.options.glide.value
	if not hasattr(screen, "cursor_glide"):
		screen.cursor_glide, direct = Glide(screen), True
	if (width, height) != getattr(screen, "cursor_shape", LARGE.card()[:2]):
		screen.cursor_shape, direct = (width, height), True
		cursor.instance.resize(eSize(skin.px(width + 12), skin.px(height + 12)))
	screen.cursor_glide.to((skin.px(left + column * step - 6), skin.px(y - 6)), direct)
	cursor.show()


class Shelf:
	"""One horizontal row on the home screen."""

	def __init__(self, title, catalog=None, metas=None, genre=None):
		self.title, self.catalog = title, catalog
		if catalog and not genre and "genre" in catalog.required:
			genre = catalog.extras["genre"][0]
		self.genre = genre
		self.metas = metas or []
		self.index = self.first = 0
		self.state = "ready" if metas is not None else "new"
		self.complete = catalog is None
		self.wide = bool(self.metas and self.metas[0].get("folder"))
		self.columns = home_size().across(self.wide)
		self.local = False  # Continue watching and My list, they change with use.
		self.progress = False  # Continue watching.
		self.key = ""  # Tells the rows apart when they are arranged.
		self.query = None  # The words of a search, for a row with its results.


def with_keys(shelves):
	"""Give each row a name of its own, by which its place is remembered."""
	used = set()
	for shelf in shelves:
		if shelf.catalog:
			name = "%s|%s|%s" % (shelf.catalog.addon.manifest["id"], shelf.catalog.type, shelf.catalog.id)
		else:
			name = core.text(shelf.metas[0].get("collection"))
		shelf.key, number = name, 1
		while shelf.key in used:  # The same add-on can be installed twice.
			number += 1
			shelf.key = "%s|#%d" % (name, number)
		used.add(shelf.key)
	return shelves


def search_shelves(query=None, everything=False):
	"""A row for each catalog that can search, in the chosen order and without those that are off."""
	shelves = []
	for addon in settings.store.addons:
		found = [c for c in addon.catalogs if "search" in c.extras and c.required <= {"search"}]
		for c in found:
			# "Popular" says nothing about a search, so the name of the catalog is only there to tell two of a kind apart.
			alone = [other.type for other in found].count(c.type) == 1
			shelves.append(Shelf("%s: %s" % (addon.name, c.title[len(c.name) + 3:] if alone else c.title), c))
	shelves = with_keys(shelves)
	for shelf in shelves:
		shelf.query = query
	if everything:
		return shelves
	by_key = {s.key: s for s in shelves}
	return [by_key[k] for k in settings.store.visible_rows(list(by_key), "search")]


def open_meta(screen, meta, closed=None):
	if meta.get("folder"):
		screen.session.openWithCallback(closed, Folder, meta)
	else:
		screen.session.openWithCallback(closed, Details, meta)


class Home(BaseScreen):
	AHEAD = 2  # Rows below the screen that are made ready.
	LOCAL = (("local|watching", "Continue watching", True), ("local|list", "My list", False))

	MENU = (("red", "Search", 100), ("green", "See all", 100), ("yellow", "Add-ons", 115), ("blue", "My list", 95), ("menu", "Settings", 110))

	def menu_skin(self):
		# The widths fit the English texts, a longer translation gets more.
		menu = [(color, _(text), width if _(text) == text else max(width, len(_(text)) * 12 + 10)) for color, text, width in self.MENU]
		out, x = [], 1870 - sum(width + 68 for _color, _text, width in menu)
		for color, text, width in menu:
			self["icon_" + color], self["menu_" + color] = Pixmap(), Label(text)
			out.append(skin.button("icon_" + color, color, x, 47))
			out.append(skin.label("menu_" + color, x + 46, 41, width, 36, 24, skin.MUTED, skin.INK, 'valign="center"'))
			x += width + 46 + 22
		return "".join(out)

	def __init__(self, session):
		BaseScreen.__init__(self, session)
		self.size = home_size()
		self.strips = [PosterRow(self, name, y, size=self.size, edges=True) for name, y in zip("abc", self.size.tops)]
		top = self.size.tops[0]
		self.skin = skin.screen("CocoStremioHome", "".join((
			skin.label("brand", 60, 40, 400, 40, 28, skin.AMBER),
			self.menu_skin(),
			skin.label("title", 60, 105, 1500, 74, 58),
			skin.label("info", 60, 190, 1500, 40, 28, skin.MUTED),
			skin.label("plot", 60, 240, 1300, 66 if top < 455 else 132, 28),
			skin.label("row_a", 60, top - 53, 1400, 42, 30),
			"".join(skin.label("row_" + s.name, 60, s.y - 48, 1400, 42, 30, skin.MUTED) for s in self.strips[1:]),
			frame(), "".join(s.skin() for s in self.strips))))
		self["brand"] = Label("CocoStremio")
		for name in ["title", "info", "plot", "cursor"] + ["row_" + s.name for s in self.strips]:
			self[name] = Label("")
		self.colours = skin.current
		self.shelves = []
		self.row = 0
		self.view = None
		self.syncing = False
		self.looking = False
		self["actions"] = ActionMap(ACTIONS, repeating({
			"ok": self.open_title, "cancel": self.close,
			"left": lambda: self.move(-1), "right": lambda: self.move(1),
			"chminus": lambda: self.page(-1), "chplus": lambda: self.page(1),
			"up": lambda: self.change_row(-1), "down": lambda: self.change_row(1),
			"red": self.search, "green": self.see_all, "yellow": self.open_addons,
			"blue": self.toggle_saved, "menu": self.open_settings}), -1)
		self.onLayoutFinish.append(self.begin)

	def stop_tv(self):
		"""Nothing plays behind CocoStremio: this frees the tuner and the decoder. It comes back at the end."""
		nav = self.session.nav
		# The "OrGroup" variant keeps channels with alternatives intact.
		reference = getattr(nav, "getCurrentlyPlayingServiceOrGroup", nav.getCurrentlyPlayingServiceReference)()
		if not reference:
			return
		if reference.getPath().startswith("/"):
			# A recording would lose its position, so it only pauses.
			service = nav.getCurrentService()
			pausable = service and service.pause()
			if pausable:
				pausable.pause()
				self.onClose.append(self.continue_recording)
			return
		nav.stopService()
		self.onClose.append(lambda: nav.playService(reference))

	def continue_recording(self):
		service = self.session.nav.getCurrentService()
		pausable = service and service.pause()
		if pausable:
			pausable.unpause()

	def start_web(self):
		self.web = None
		try:
			from .remoteadd import RemoteAdd
			self.web = RemoteAdd(lambda: settings.options.debug.value)
			self.onClose.append(self.web.close)
		except ImportError as err:
			debug.log("web page unavailable: %s" % err)
		except OSError as err:
			# Right after closing, the page of the last time needs a few seconds to end.
			self.web_tries += 1
			if self.web_tries < 5:
				self.web_timer.start(1500, True)
			else:
				debug.log("web page unavailable: %s" % err)

	def begin(self):
		debug.log("CocoStremio %s opened" % VERSION)
		self.stop_tv()
		images.opened()
		self.onClose.append(images.release)
		images.measure()
		self.web_tries, self.web_timer = 0, eTimer()
		self.web_timer.callback.append(self.start_web)
		self.onClose.append(self.web_timer.stop)
		self.start_web()
		tasks.chores.run(images.tidy, lambda *_: None)
		if settings.store.first_run:
			self["title"].setText(_("Setting up"))
			self["cursor"].hide()
			for strip in self.strips:
				strip.draw([])

			def install():
				found, problem = [], None
				for url in core.default_addons():
					try:
						found.append(core.Addon.install(url))
					except Exception as err:
						problem = err
				if not found and problem:
					raise problem
				return found

			def done(addons, error):
				for addon in addons or []:
					settings.store.add(addon)
				self.build(tasks.explain(error) if error else "")
			self.background(install, done)
		else:
			self.build()
			self.sync()
			self.track()
			self.look_for_episodes()

	def build(self, problem=""):
		self.problem = problem
		self.row = 0
		self.shelves = self.arrange(self.local_shelves() + self.other_shelves())
		self.draw()

	def other_shelves(self):
		"""The rows of the add-ons or of the account, also those that are hidden here."""
		if settings.account.ready:
			shelves = [Shelf(title, catalog, folders, genre) for title, catalog, genre, folders in settings.account.layout()]
		else:
			shelves = [Shelf(c.title, c) for addon in settings.store.addons for c in addon.catalogs if c.browsable]
		return with_keys(shelves)

	def arrange(self, shelves):
		"""The order that was chosen on this receiver, without the hidden rows."""
		by_key = {s.key: s for s in shelves}
		return [by_key[k] for k in settings.store.visible_rows(list(by_key))]

	def open_rows(self):
		rows = [(key, _(title)) for key, title, _progress in self.LOCAL] + [(s.key, s.title) for s in self.other_shelves()]
		self.session.openWithCallback(lambda changed=None: changed and self.build(), HomeRows, rows)

	def rebuild(self):
		"""Build again after a change, but stay on the same row if it still exists."""
		current = self.shelf()
		self.build()
		for position, shelf in enumerate(self.shelves):
			if current and position and (shelf.title, shelf.catalog is None) == (current.title, current.catalog is None):
				self.row = position
				self.draw()
				break

	# --- Nuvio account ---

	def sync(self, full=False, announce=False):
		account = settings.account
		if not account.ready or self.syncing:
			return
		if not full and account.synced and time.monotonic() - account.synced < SYNC_PAUSE:
			return
		self.syncing = True
		if announce:
			self["brand"].setText(_("CocoStremio    Reading your Nuvio account"))

		def done(result, error):
			self.syncing = False
			self["brand"].setText("CocoStremio")
			if error:
				debug.log("Nuvio sync failed: %s" % tasks.explain(error))
				if announce or isinstance(error, nuvio.SignedOut):
					self.message(tasks.explain(error))
				return
			if account.apply(result):
				self.rebuild()
			debug.log("Nuvio: %d add-ons, %d rows, %d collections%s" % (len(result["addons"]), len(result["rows"]),
				len(result["collections"]), ", failed: " + ", ".join(result["failed"]) if result["failed"] else ""))
			if announce:
				self.message(_("Nuvio is connected.\n\n%d add-ons, %d home page rows, %d collections\n\n"
					"They replace what was set up on this receiver. That is kept and returns when you sign out.%s") % (
					len(result["addons"]), len(result["rows"]), len(result["collections"]),
					_("\n\nCould not be reached: ") + ", ".join(result["failed"]) if result["failed"] else ""))
		self.background(lambda: account.sync(full), done)

	def track(self, announce=""):
		"""Exchange positions and watched marks. With the name of a service, that one is asked at once."""
		tracker = settings.tracker
		wanted = [announce] if announce in tracker.services() else [] if announce else tracker.due(LOOK_PAUSES)
		if not wanted:
			return

		def work():
			problem = tracker.flush()
			results, failed = tracker.pull(wanted)
			return results, problem or failed

		def done(result, error):
			results, problem = result or ([], None)
			if results and tracker.apply(results):
				self.refresh_local()
				self.look_for_episodes()
			problem = error or problem
			if problem:
				debug.log("progress sync failed: %s" % tasks.explain(problem))
			if announce == "simkl" or isinstance(problem, simkl.SignedOut):
				self.message(tasks.explain(problem) if problem else _("Simkl is connected. What you watch here is sent there, and what you watched elsewhere is marked here."))
		tasks.tracking.run(work, done, lambda: self.alive)

	def look_for_episodes(self):
		"""Find out what comes next in the series in progress, also if they had no new episode before."""
		store = settings.store
		metas = [] if self.looking else store.outdated(NEWS_PAUSE, NEWS_COUNT)
		if not metas:
			return
		self.looking = True
		places = [(meta, store.supporting("meta", meta["type"], meta["id"])) for meta in metas]

		def work():
			found = []
			for meta, addons in places:
				try:
					fresh = core.load_meta(addons, meta["type"], meta["id"])
				except Exception as err:
					debug.log("episodes not read: %s" % tasks.explain(err))
					fresh = None
				found.append(dict(fresh or {}, type=meta["type"], id=meta["id"]))
			return found

		def done(found, error):
			self.looking = False
			changed = [store.learn(meta) for meta in found or []]
			store.save_library()
			if any(changed):
				self.refresh_local()
		# After the pictures and rows that somebody is waiting for.
		tasks.api.run(work, done, lambda: self.alive, 5)

	def open_simkl(self):
		if not simkl.CLIENT_ID:
			return self.message(_("This version of CocoStremio has no app ID for Simkl yet, so it cannot sign in there. The README explains how to add one."))
		if not settings.simkl_account.ready:
			return self.session.openWithCallback(lambda done=None: done and self.track("simkl"), SimklSignIn)

		def chosen(choice):
			if choice:
				choice[1]()
		self.session.openWithCallback(chosen, ChoiceBox, title="Simkl", list=[
			(_("Sync now"), lambda: self.track("simkl")), (_("Sign out"), self.sign_out_simkl)])

	def sign_out_simkl(self):
		data = settings.simkl_account.sign_out()
		settings.tracker.forget("simkl")
		if data:
			tasks.api.run(lambda: settings.simkl_account.revoke(data), lambda *_: None)
		self.refresh_local()
		self.message(_("Signed out of Simkl."))

	def open_account(self):
		if not settings.account.signed_in:
			return self.sign_in()

		def chosen(choice):
			if choice:
				choice[1]()
		own = settings.store.own_saved() if settings.tracker.list_ready() else []
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Nuvio account"), list=[
			(_("Sync now"), self.sync_now), (_("Choose profile"), self.load_profiles)] + (
			[(_("Copy my list from this receiver to Nuvio (%d)") % len(own), self.copy_list)] if own else []) + [(_("Sign out"), self.sign_out)])

	def copy_list(self):
		with settings.tracker.together():
			settings.store.share_saved()
		self.refresh_local()

	def sync_now(self):
		self.sync(True, True)
		self.track("nuvio")

	def sign_in(self):
		def closed(result=None):
			if result == "type":
				self.type_sign_in()
			elif result:
				self.choose_profile(result, None)
		self.session.openWithCallback(closed, SignIn, self.web)

	def type_sign_in(self):
		def email_entered(email):
			if not email or not email.strip():
				return

			def password_entered(password):
				if password:
					self["brand"].setText(_("CocoStremio    Signing in to Nuvio"))
					self.background(lambda: settings.account.sign_in(email, password), self.choose_profile)
			self.session.openWithCallback(password_entered, VirtualKeyBoard, title=_("Nuvio password"), text="")
		self.session.openWithCallback(email_entered, VirtualKeyBoard, title=_("Nuvio email"), text="")

	def load_profiles(self):
		self.background(settings.account.profiles, self.choose_profile)

	def choose_profile(self, result, error):
		self["brand"].setText("CocoStremio")
		if error:
			return self.message(tasks.explain(error))
		profiles, locked = result
		if not profiles:
			if not settings.account.ready:
				self.sign_out(_("All profiles are locked with a PIN. CocoStremio can only use profiles without one."))
			return

		def chosen(choice):
			if choice:
				settings.account.choose(choice[1])
				self.sync_now()
			elif not settings.account.ready:
				self.sign_out(_("No profile was chosen, so you are not signed in."))
		if len(profiles) == 1:
			return chosen(("", profiles[0]))
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Choose a profile") + (_("    %d locked with a PIN") % locked if locked else ""),
			list=[(p["name"], p) for p in profiles])

	def sign_out(self, reason="Signed out of Nuvio. The add-ons and home page from before are back."):
		access = settings.account.sign_out()
		settings.tracker.forget("nuvio")
		if access:
			tasks.api.run(lambda: settings.account.forget_session(access), lambda *_: None)
		self.build()
		self.message(_(reason))

	def local_shelves(self):
		shelves = []
		for key, title, progress in self.LOCAL:
			metas = settings.store.watching() if progress else settings.store.saved()
			if metas:
				shelves.append(Shelf(_(title), metas=metas))
				shelves[-1].key, shelves[-1].local, shelves[-1].progress = key, True, progress
		return shelves

	def refresh_local(self, *result):
		"""Progress may have changed, keep the catalogs that are already loaded."""
		if result == ("again",):  # From a folder: another language was chosen.
			return self.close("again")
		if not self.alive:
			return
		self.view = None  # A film freed the pictures that were ready.
		current = self.shelf()
		old = {s.title: s for s in self.shelves if s.local}
		local = self.local_shelves()
		for shelf in local:
			if shelf.title in old:
				previous = old[shelf.title]
				shelf.index = min(previous.index, len(shelf.metas) - 1)
				shelf.first = min(previous.first, shelf.index)
				if previous is current:
					current = shelf
		self.shelves = self.arrange(local + [s for s in self.shelves if not s.local])
		self.row = self.shelves.index(current) if current in self.shelves else 0
		self.draw()

	def shelf(self):
		return self.shelves[self.row] if self.row < len(self.shelves) else None

	def selected(self):
		shelf = self.shelf()
		return shelf.metas[shelf.index] if shelf and shelf.metas else None

	def fill(self, shelf):
		"""Some add-ons send fewer titles at a time than fit side by side. The row that is used gets a second screen."""
		wanted = shelf.first + (shelf.columns * 2 if shelf is self.shelf() else shelf.columns + 1)
		while shelf.state == "new" or (shelf.state == "ready" and not shelf.complete and not shelf.query and len(shelf.metas) < wanted):
			self.load(shelf)

	def load(self, shelf):
		if shelf.state == "loading" or shelf.complete:
			return
		skip = len(shelf.metas)
		ready, new = shelf.catalog.cached(shelf.genre, skip) if not shelf.query else (None, False)
		if ready:
			known = {m["id"] for m in shelf.metas}
			fresh = [m for m in ready if m["id"] not in known]
			shelf.metas, shelf.state = shelf.metas + fresh, "ready"
			shelf.complete = not fresh or "skip" not in shelf.catalog.extras
			if not new:
				def renewed(metas, _error):
					same = [m["id"] for m in metas or []] == [m["id"] for m in shelf.metas[:len(metas or [])]]
					if not skip and not same and not shelf.index:  # Not while somebody is in this row.
						shelf.metas, shelf.complete = metas, "skip" not in shelf.catalog.extras
						self.draw()
				self.background(lambda: shelf.catalog.load(skip, shelf.genre), renewed)
			return
		shelf.state = "loading"

		def done(metas, error):
			known = {m["id"] for m in shelf.metas}
			fresh = [m for m in metas or [] if m["id"] not in known]
			shelf.metas += fresh
			shelf.state = "ready"
			# A search is asked once, it may cost the user something.
			shelf.complete = not fresh or "skip" not in shelf.catalog.extras or bool(shelf.query)
			if not shelf.metas and shelf in self.shelves:
				if error:
					self.problem = "%s: %s" % (shelf.catalog.addon.name, tasks.explain(error))
				position = self.shelves.index(shelf)
				self.shelves.remove(shelf)
				if position < self.row or self.row >= len(self.shelves):
					self.row = max(0, self.row - 1)
			self.draw()
		self.background(lambda: shelf.catalog.load(skip, shelf.genre, shelf.query), done)

	def draw(self):
		images.new_batch()
		below = self.row + len(self.strips)
		for shelf in self.shelves[self.row:below + self.AHEAD]:
			self.fill(shelf)
		for offset, strip in enumerate(self.strips):
			position = self.row + offset
			shelf = self.shelves[position] if position < len(self.shelves) else None
			title = ""
			if shelf:
				title = shelf.title + (_("    Loading") if shelf.state != "ready" and not shelf.metas else "")
			self["row_" + strip.name].setText(title)
			if shelf:
				end = shelf.first + shelf.columns
				strip.draw(shelf.metas[shelf.first:end], bool(shelf.wide), shelf.metas[shelf.first - 1] if shelf.first else None, shelf.metas[end] if end < len(shelf.metas) else None)
			else:
				strip.draw([])
		meta = self.selected()
		if meta:
			self["title"].setText(core.text(meta.get("name")))
			shelf = self.shelf()
			self["info"].setText(shelf.progress and settings.store.next_line(meta) or core.summary(meta))
			self["plot"].setText(core.text(meta.get("description")))
			move_cursor(self, shelf.index - shelf.first, self.strips[0].y, shelf.wide, size=self.size)
			view = (shelf, shelf.first, len(self.shelves), [len(x.metas) for x in self.shelves[self.row:below + self.AHEAD]])
			if view != self.view:
				self.view = view
				coming = [(x.metas[max(0, x.first - 1):x.first + x.columns + 1], self.size.pixels(x.wide)) for x in self.shelves[below:below + self.AHEAD]]
				coming += [(x.metas[x.first + x.columns:x.first + x.columns * 2], self.size.pixels(x.wide)) for x in self.shelves[self.row:below]]
				self.images.ahead(coming)
			return
		self["cursor"].hide()
		if self.shelves:
			self["title"].setText(_("Loading"))
			self["info"].setText("")
		else:
			self["title"].setText(_("Nothing to show yet"))
			self["info"].setText(self.problem or (_("All rows are hidden. Settings, Rows of the home page brings them back.") if settings.store.home["hidden"] or settings.store.home["removed"]
				else _("Press the yellow button to install an add-on with a catalog.")))
		self["plot"].setText("")

	def move(self, delta):
		shelf = self.shelf()
		if not shelf or not shelf.metas:
			return
		shelf.index = max(0, min(len(shelf.metas) - 1, shelf.index + delta))
		if shelf.index < shelf.first:
			shelf.first = shelf.index
		elif shelf.index >= shelf.first + shelf.columns:
			shelf.first = shelf.index - shelf.columns + 1
		if shelf.index > len(shelf.metas) - shelf.columns * 2:
			self.load(shelf)
		self.draw()

	def page(self, direction):
		if self.shelf():
			self.move(direction * self.shelf().columns)

	def change_row(self, delta):
		if self.shelves:
			self.row = max(0, min(len(self.shelves) - 1, self.row + delta))
			self.draw()

	def open_title(self):
		meta = self.selected()
		if meta:
			open_meta(self, meta, self.refresh_local)

	def see_all(self):
		shelf = self.shelf()
		if shelf:
			self.session.openWithCallback(self.refresh_local, Grid, shelf.title, None if shelf.query else shelf.catalog, metas=list(shelf.metas), genre=shelf.genre)

	def toggle_saved(self):
		meta = self.selected()
		if meta and not meta.get("folder"):
			settings.store.toggle_saved(meta)
			self.refresh_local()

	def search(self):
		self.session.openWithCallback(self.refresh_local, Search)

	def open_addons(self):
		before = [a.url for a in settings.store.addons]

		def closed(*_result):
			if before != [a.url for a in settings.store.addons]:
				self.build()
		self.session.openWithCallback(closed, Addons, self.web)

	def open_settings(self):
		self.session.openWithCallback(self.settings_closed, Settings, self)

	def settings_closed(self, wanted=None):
		if wanted == "look":  # The settings are made anew in the new colours.
			self.session.openWithCallback(self.settings_closed, Settings, self, at="look")
		elif wanted == "again" or self.colours != skin.current:
			self.close("again")


class Folder(Home):
	"""The catalogs of one folder of a collection."""

	MENU = (("green", "See all", 100), ("blue", "My list", 95))

	def __init__(self, session, meta):
		self.meta = meta
		Home.__init__(self, session)
		self["brand"].setText(core.text(meta.get("name")))

	def begin(self):
		self.build()

	def build(self, problem=""):
		self.problem = problem
		self.shelves = [Shelf(c.title + (" - " + genre if genre else ""), c, genre=genre) for c, genre in self.meta["folder"]]
		self.draw()

	def local_shelves(self):
		return []

	def arrange(self, shelves):
		return shelves

	def nothing(self):
		pass

	search = open_addons = open_settings = nothing


class Results(Folder):
	"""A finished search, with a row for each catalog of each add-on that can search. Rows load when they come near."""

	MENU = Folder.MENU + (("menu", "Search add-ons", 180),)
	AHEAD = 1  # A search may cost the user something.

	def __init__(self, session, query):
		self.query = query
		self.asked = {}  # Rows by their key, so that a new order does not ask the add-ons again.
		Folder.__init__(self, session, {"name": _("Search: ") + query})

	def build(self, problem=""):
		self.problem, self.row = problem, 0
		wanted = [self.asked.setdefault(s.key, s) for s in search_shelves(self.query)]
		self.shelves = [s for s in wanted if s.metas or s.state != "ready"]
		if not wanted:
			self.problem = _("All search add-ons are off. The Menu key turns them on.") if search_shelves(everything=True) else _("None of your add-ons can search.")
		self.draw()

	def open_settings(self):
		self.session.openWithCallback(lambda changed=None: changed and self.build(), SearchRows)

	def draw(self):
		Folder.draw(self)
		if not self.shelves:
			self["title"].setText(_("No titles found"))
			self["info"].setText(self.problem)


class Cards(BaseScreen):
	"""A list of cards with round buttons at the right. Subclasses give the lines and the signs on the buttons."""

	COUNT, TOP, STEP, HEIGHT = 8, 170, 102, 84
	BUTTONS = ()
	KEYS = 4  # Coloured keys at the bottom.
	TEXT, NOTE = (16, 52, 34), (20, 44, 26)  # Distance from the top of the card, height and size of the letters.
	PICTURE = "card"
	HEADS, heads = False, {}  # {key: text} of lines that are only a heading.
	notes = None  # {key: small text at the right}, for cards without buttons.

	def __init__(self, session, name, title):
		BaseScreen.__init__(self, session)
		out = [skin.label("heading", 60, 50, 1500, 60, 46), skin.label("how", 60, 115, 1500, 40, 26, skin.MUTED), skin.label("count", 1560, 115, 300, 40, 26, skin.MUTED, skin.INK, 'halign="right"')]
		for line in range(self.COUNT):
			y = self.TOP + line * self.STEP
			out.append(skin.picture("card%d" % line, 60, y, 1800, self.HEIGHT, 1))
			for label, color in (("name", skin.PAPER), ("gone", skin.GONE)):  # A label cannot change its colour everywhere, so there are two.
				self["%s%d" % (label, line)] = Label("")
				out.append(skin.label("%s%d" % (label, line), 100, y + self.TEXT[0], 1360 if self.notes is None else 1000, self.TEXT[1], self.TEXT[2], color, skin.PANEL, 'valign="center"'))
			if self.notes is not None:
				self["note%d" % line] = Label("")
				out.append(skin.label("note%d" % line, 1100, y + self.NOTE[0], 720, self.NOTE[1], self.NOTE[2], skin.MUTED, skin.PANEL, 'halign="right" valign="center"'))
			if self.HEADS:
				self["head%d" % line] = Label("")
				out.append(skin.label("head%d" % line, 60, y + self.TEXT[0], 1800, self.TEXT[1], self.TEXT[2], skin.AMBER, skin.INK, 'valign="center"'))
			self["card%d" % line] = Pixmap()
			for button, x in enumerate(self.BUTTONS):
				self["b%d_%d" % (line, button)] = Pixmap()
				out.append(skin.picture("b%d_%d" % (line, button), x, y + 10, 64, 64, 4))
		self.skin = skin.screen(name, "".join(out) + skin.keys(count=self.KEYS))
		self.at, self.first = 0, 0
		self.loaded, self.painted = {}, {}
		self["heading"], self["how"], self["count"] = Label(title), Label(""), Label("")
		self.onLayoutFinish.append(self.draw)

	def add_keys(self, *names):
		for color, name in zip(skin.KEYS[:self.KEYS], names):
			self["key_" + color] = Label(name)
			self["icon_" + color] = Pixmap()

	def moves(self):
		return {"up": lambda: self.go(-1), "down": lambda: self.go(1),
			"chplus": lambda: self.go(-self.COUNT), "chminus": lambda: self.go(self.COUNT)}

	def paint(self, widget, name, large, small):
		"""Rows share their pictures, and one that is there already is not set again."""
		if self.painted.get(widget) != name:
			self.painted[widget] = name
			if name not in self.loaded:
				self.loaded[name] = LoadPixmap(skin.icon(name, large, small))
			self[widget].instance.setPixmap(self.loaded[name])
		self[widget].show()

	def go(self, delta):
		last = len(self.order) - 1
		target = max(0, min(last, self.at + delta)) if self.order else 0
		while 0 < target < last and self.order[target] in self.heads:
			target += 1 if delta > 0 else -1
		if self.order and self.order[target] in self.heads:
			target += 1  # Only the first line, a heading is never the last.
		self.at = target
		self.draw()

	def draw_cards(self, keys):
		"""card(key, position) of the subclass returns (text, greyed, pictures of the buttons)."""
		top = self.at - 1 if self.at and keys[self.at - 1] in self.heads else self.at  # Its heading stays in view.
		self.first = max(0, min(max(self.at - self.COUNT + 1, min(self.first, top)), len(keys) - self.COUNT))
		for line in range(self.COUNT):
			position = self.first + line
			head = self.heads.get(keys[position]) if position < len(keys) else None
			if self.HEADS:
				self["head%d" % line].setText(head or "")
				self["head%d" % line].show() if head else self["head%d" % line].hide()
			if head or position >= len(keys):
				for name in ["card%d", "name%d", "gone%d"] + ["b%%d_%d" % b for b in range(len(self.BUTTONS))] + ["note%d"] * (self.notes is not None):
					self[name % line].hide()
				continue
			title, greyed, signs = self.card(keys[position], position)
			self.paint("card%d" % line, self.PICTURE + ("_on" if position == self.at else ""), 1800, 1200)
			for name, wanted in (("name", not greyed), ("gone", greyed)):
				self["%s%d" % (name, line)].setText(title)
				getattr(self["%s%d" % (name, line)], "show" if wanted else "hide")()
			if self.notes is not None:
				self["note%d" % line].setText(self.notes[keys[position]])
				self["note%d" % line].show()
			for button, sign in enumerate(signs):
				self.paint("b%d_%d" % (line, button), "row_" + sign, 64, 43)
		self["count"].setText("%d / %d" % (min(self.at + 1, len(keys)), len(keys)))


class HomeRows(Cards):
	"""Order and visibility of the rows on the home page. Every row has its own buttons. Closes with True after a change."""

	BUTTONS = (1500, 1590, 1680, 1770)  # Up, down, hide or show, remove.
	PAGE = "home"

	def words(self):
		"""Heading, help, mark of a hidden row, and what the yellow button says for a row that is there or hidden."""
		return (_("Rows of the home page"), _("Left and right choose a button, OK presses it. Nothing changes in Nuvio."),
			_("    (hidden)"), _("Hide"), _("Show"))

	def __init__(self, session, rows):
		heading, self.about, self.mark, self.hide_word, self.show_word = self.words()
		Cards.__init__(self, session, "CocoStremio" + self.__class__.__name__, heading)
		self.titles = dict(rows)
		self.natural = [key for key, _title in rows]
		saved = getattr(settings.store, self.PAGE)
		self.order = [k for k in core.merge(saved["order"], self.natural) if k in self.titles and k not in saved["removed"]]
		self.hidden = {k for k in saved["hidden"] if k in self.titles}
		self.before = (list(self.order), set(self.hidden))
		self.button = 0
		self.add_keys(_("Cancel"), _("Save"), self.hide_word, _("Restore"))
		self["actions"] = ActionMap(ACTIONS, repeating(dict(self.moves(), ok=self.press, cancel=self.save, red=self.close, green=self.save,
			yellow=self.toggle, blue=self.restore, left=lambda: self.choose(-1), right=lambda: self.choose(1))), -1)

	def card(self, key, position):
		hidden, signs = key in self.hidden, []
		for button, sign in enumerate(("up", "down", "unseen" if hidden else "seen", "remove")[:len(self.BUTTONS)]):
			useless = position == (0, len(self.order) - 1, -1, -1)[button]
			signs.append(sign + ("_on" if position == self.at and button == self.button else "_off" if useless else ""))
		return self.titles[key] + (self.mark if hidden else ""), hidden, signs

	def draw(self):
		self.draw_cards(self.order)
		gone = len(self.titles) - len(self.order)
		self["how"].setText(_("Removed: %d. The blue button brings rows back.") % gone if gone else self.about)
		self["key_yellow"].setText(self.show_word if self.order and self.order[self.at] in self.hidden else self.hide_word)

	def choose(self, delta):
		self.button = max(0, min(len(self.BUTTONS) - 1, self.button + delta))
		self.draw()

	def press(self):
		if self.button == 2:
			return self.toggle()
		if self.button == 3:
			return self.remove()
		target = self.at + (-1 if self.button == 0 else 1)
		if 0 <= target < len(self.order):
			self.order.insert(target, self.order.pop(self.at))
			self.at = target  # The marker goes along, so OK can be pressed again.
			self.draw()

	def toggle(self):
		if self.order:
			self.hidden ^= {self.order[self.at]}
			self.draw()

	def remove(self):
		if self.order:
			self.hidden.discard(self.order.pop(self.at))
			self.at = max(0, min(self.at, len(self.order) - 1))
			self.draw()

	def restore(self):
		"""Choose which rows come back."""
		lost = [(k, self.titles[k] + _("    (removed)")) for k in self.natural if k not in self.order]
		lost += [(k, self.titles[k] + self.mark) for k in self.order if k in self.hidden]
		if self.order != [k for k in self.natural if k in self.order]:
			lost.append((RestoreRows.ORDER, _("Original order of the rows")))
		if not lost:
			return self["how"].setText(_("There is nothing to restore."))
		self.session.openWithCallback(self.restored, RestoreRows, lost)

	def restored(self, chosen=None):
		if not chosen:
			return
		current = self.order[self.at] if self.order else None
		self.hidden -= chosen
		wanted = chosen | set(self.order)
		# A removed row comes back behind the row it follows by nature.
		order = self.natural if RestoreRows.ORDER in chosen else core.merge(self.order, self.natural)
		self.order = [k for k in order if k in wanted]
		self.at = self.order.index(current) if current in self.order else 0
		self.draw()

	def save(self):
		if (self.order, self.hidden) == self.before:
			return self.close()
		settings.store.save_rows(self.PAGE, self.order, [k for k in self.order if k in self.hidden], [k for k in self.natural if k not in self.order])
		self.close(True)


class SearchRows(HomeRows):
	"""The same for the rows of a search. One that is off is never asked."""

	BUTTONS = HomeRows.BUTTONS[1:]  # Turning off is enough, there is nothing to remove.
	PAGE = "search"

	def words(self):
		return (_("Search add-ons"), _("The green button of the search asks these, from top to bottom. One that is off is never asked."),
			_("    (off)"), _("Turn off"), _("Turn on"))

	def __init__(self, session):
		HomeRows.__init__(self, session, [(s.key, s.title) for s in search_shelves(everything=True)])


class RestoreRows(Cards):
	"""Tick what comes back to a page. Closes with the set of ticked keys."""

	BUTTONS, KEYS = (1770,), 3
	ORDER = "order"  # No row has this key.

	def __init__(self, session, items):
		Cards.__init__(self, session, "CocoStremioRestoreRows", _("What should come back?"))
		self.titles, self.order, self.chosen = dict(items), [key for key, _title in items], set()
		self["how"].setText(_("OK ticks a line, green restores the ticked ones."))
		self.add_keys(_("Cancel"), _("Restore"), _("Select all"))
		self["actions"] = ActionMap(ACTIONS, repeating(dict(self.moves(), ok=self.tick, cancel=self.close, red=self.close,
			green=lambda: self.close(self.chosen), yellow=self.tick_all)), -1)

	def card(self, key, position):
		return self.titles[key], False, ["picked_on" if key in self.chosen else "pick"]

	def draw(self):
		self.draw_cards(self.order)
		self["key_yellow"].setText(_("Select none") if len(self.chosen) == len(self.order) else _("Select all"))

	def tick(self):
		self.chosen ^= {self.order[self.at]}
		self.draw()

	def tick_all(self):
		self.chosen = set() if len(self.chosen) == len(self.order) else set(self.order)
		self.draw()


class PosterSize(BaseScreen):
	"""A slider with a preview. Closes with "again" after a change, because the home page has to be made anew."""

	STOPS = (240, 720, 1200, 1680)  # The middle of each stop.

	def __init__(self, session):
		BaseScreen.__init__(self, session)
		self.names = [key for key, _title in settings.POSTER_SIZES]
		most = max(size.columns for size in SIZES.values())
		self.strips = [PosterRow(self, name, 0, columns=most) for name in "pq"]
		out = [skin.label("heading", 60, 50, 1500, 60, 46), skin.label("how", 60, 115, 1800, 40, 26, skin.MUTED), skin.picture("card", 60, 170, 1800, 84, 1),
			skin.label("track", self.STOPS[0], 208, self.STOPS[-1] - self.STOPS[0], 8, 20, skin.MUTED, skin.MUTED), skin.label("fill", self.STOPS[0], 208, 8, 8, 20, skin.AMBER, skin.AMBER).replace('zPosition="2"', 'zPosition="3"')]
		for number, (x, (_name, title)) in enumerate(zip(self.STOPS, settings.POSTER_SIZES)):
			for name, color in (("name", skin.MUTED), ("picked", skin.AMBER)):
				self["%s%d" % (name, number)] = Label(_(title))
				out.append(skin.label("%s%d" % (name, number), x - 180, 266, 360, 40, 28, color, skin.INK, 'halign="center"'))
			self["stop%d" % number] = Pixmap()
			out.append(skin.picture("stop%d" % number, x - 32, 180, 64, 64, 4))
		self.skin = skin.screen("CocoStremioPosterSize", "".join(out) + "".join(s.skin() for s in self.strips) + skin.keys(count=2))
		self["card"], self["track"], self["fill"] = Pixmap(), Label(""), Label("")
		self["heading"], self["how"] = Label(_("Poster size")), Label("")
		for color, title in (("red", _("Cancel")), ("green", _("Save"))):
			self["key_" + color], self["icon_" + color] = Label(title), Pixmap()
		self.before = settings.options.poster_size.value
		self.at = self.names.index(self.before) if self.before in self.names else len(self.names) - 1
		self["actions"] = ActionMap(ACTIONS, repeating({"ok": self.save, "green": self.save, "cancel": self.close, "red": self.close,
			"left": lambda: self.slide(-1), "right": lambda: self.slide(1)}), -1)
		self.onLayoutFinish.append(self.begin)

	def begin(self):
		self["card"].instance.setPixmap(LoadPixmap(skin.icon("card", 1800, 1200)))
		self.pictures = [LoadPixmap(skin.icon(name, 64, 43)) for name in ("row_pick", "row_picked_on")]
		self.metas = self.sample(len(self.strips) * self.strips[0].columns)
		self.draw()

	@staticmethod
	def sample(count):
		"""Titles that are at hand already, and empty cards if there are too few."""
		found, seen = [], set()
		for catalog in (c for addon in settings.store.addons for c in addon.catalogs):
			for meta in catalog.cached()[0] or []:
				if meta["id"] not in seen and meta.get("poster"):
					seen.add(meta["id"])
					found.append(meta)
		return found[:count] + [{"id": "empty%d" % n, "type": "movie", "name": ""} for n in range(count - len(found))]

	def slide(self, delta):
		target = max(0, min(len(self.names) - 1, self.at + delta))
		if target != self.at:
			self.at = target
			self.draw()

	def draw(self):
		size = SIZES[self.names[self.at]]
		for number in range(len(self.names)):
			chosen = number == self.at
			self["stop%d" % number].instance.setPixmap(self.pictures[chosen])
			self["picked%d" % number].show() if chosen else self["picked%d" % number].hide()
			self["name%d" % number].hide() if chosen else self["name%d" % number].show()
		self["fill"].instance.resize(eSize(skin.px(self.STOPS[self.at] - self.STOPS[0]), skin.px(8)))
		self["fill"].show() if self.at else self["fill"].hide()
		self["how"].setText(_("%d posters side by side, %d rows. Left and right change the size.") % (size.columns, len(size.tops)))
		images.new_batch()
		for number, strip in enumerate(self.strips):
			strip.change(size, 350 + number * (size.height + 24))
			strip.draw(self.metas[number * size.columns:(number + 1) * size.columns])

	def save(self):
		value = self.names[self.at]
		if value == self.before:
			return self.close()
		settings.options.poster_size.value = value
		settings.options.poster_size.save()
		from Components.config import configfile
		configfile.save()
		self.close("again")


class Colours(BaseScreen):
	"""Dark colours to choose from. Closes with six hex digits."""

	LEFT, TOP, WIDTH, HEIGHT, ACROSS, DOWN = 70, 200, 160, 130, 180, 150

	def __init__(self, session, current):
		BaseScreen.__init__(self, session)
		self.palette, self.current = theme.palette(), current
		self.row, self.column = next(((r, row.index(current)) for r, row in enumerate(self.palette) if current in row), (0, 0))
		out = [skin.label("heading", 60, 50, 1200, 60, 46), skin.label("how", 60, 115, 1500, 40, 26, skin.MUTED), skin.label("code", 1560, 115, 300, 40, 26, skin.PAPER, extra='halign="right"'),
			skin.label("cursor", 0, 0, self.WIDTH + 16, self.HEIGHT + 16, 20, skin.AMBER, skin.AMBER).replace('zPosition="2"', 'zPosition="3"')]
		for number, row in enumerate(self.palette):
			for column, color in enumerate(row):
				x, y = self.spot(number, column)
				out.append(skin.box(x - 2, y - 2, self.WIDTH + 4, self.HEIGHT + 4, skin.GONE))  # A line around it, or the darkest would not be seen.
				out.append(skin.box(x, y, self.WIDTH, self.HEIGHT, "#00" + color, 4))
		self.skin = skin.screen("CocoStremioColours", "".join(out) + skin.keys(count=3))
		self["heading"], self["code"], self["cursor"] = Label(_("Own background colour")), Label(""), Label("")
		self["how"] = Label(_("A bright colour from a hex code is made darker, so that the letters stay readable."))
		for color, title in (("red", _("Cancel")), ("green", _("Choose")), ("yellow", _("Hex code"))):
			self["key_" + color], self["icon_" + color] = Label(title), Pixmap()
		self["actions"] = ActionMap(ACTIONS, repeating({"ok": self.choose, "green": self.choose, "cancel": self.close, "red": self.close, "yellow": self.enter,
			"left": lambda: self.go(0, -1), "right": lambda: self.go(0, 1), "up": lambda: self.go(-1, 0), "down": lambda: self.go(1, 0)}), -1)
		self.onLayoutFinish.append(self.draw)

	def spot(self, row, column):
		return self.LEFT + column * self.ACROSS, self.TOP + row * self.DOWN

	def go(self, down, right):
		self.row = max(0, min(len(self.palette) - 1, self.row + down))
		self.column = max(0, min(len(self.palette[0]) - 1, self.column + right))
		self.draw()

	def draw(self):
		x, y = self.spot(self.row, self.column)
		self["cursor"].instance.move(ePoint(skin.px(x - 8), skin.px(y - 8)))
		self["code"].setText("#" + self.palette[self.row][self.column])

	def choose(self):
		self.close(self.palette[self.row][self.column])

	def enter(self):
		def typed(text=None):
			if text is None:
				return
			color = theme.background_of(text)
			if color:
				self.close(color)
			else:
				self.session.open(MessageBox, _("That is not a colour. A hex code looks like #1a2b3c."), MessageBox.TYPE_ERROR)
		self.session.openWithCallback(typed, VirtualKeyBoard, title=_("Hex code of the colour, like #1a2b3c"), text="#" + self.current)


class SignIn(BaseScreen):
	"""Offers the phone and the remote. Closes with the profiles, or with "type" for the remote."""

	SIZE = 480

	def __init__(self, session, web):
		BaseScreen.__init__(self, session)
		self.web, self.picture = web, None
		address = None
		if web:
			from .remoteadd import local_address
			address = local_address()
		if address:
			link = "http://%s:%d%s" % (address, web.port, web.allow_sign_in(self.from_phone))
			try:
				data = qr.png(link, skin.px(self.SIZE))
				handle, self.picture = tempfile.mkstemp(".png", "cocostremio-")
				with os.fdopen(handle, "wb") as out:
					out.write(data)
			except (OSError, ValueError) as err:
				debug.log("no QR code: %s" % type(err).__name__)
		body = [
			skin.label("heading", 60, 50, 1800, 56, 42),
			skin.label("how", 620, 170, 1240, 300, 32), skin.label("notice", 620, 500, 1240, 220, 30, skin.AMBER),
			skin.keys(count=2)]
		if self.picture:
			body.append('<widget name="qr" position="60,170" size="%d,%d" pixmap="%s" zPosition="4" />' % (self.SIZE, self.SIZE, self.picture))
			self["qr"] = Pixmap()
		self.skin = skin.screen("CocoStremioSignIn", "".join(body))
		self["heading"] = Label(_("Sign in to Nuvio"))
		phone = _("Scan the code with your phone and sign in there.\nThe phone must be on your home network.\n\n") if self.picture else ""
		self["how"] = Label(phone + _("Or press the green button to type your email and password with the remote."))
		self["notice"] = Label(
			_("Signing in replaces the add-ons and the home page on this receiver with those from your Nuvio account.\n"
			"What you have now is kept and returns when you sign out. My list and Continue watching stay as they are."))
		for name, value in (("key_red", _("Cancel")), ("key_green", _("Type with the remote"))):
			self[name] = Label(value)
			self[name.replace("key", "icon")] = Pixmap()
		self["actions"] = ActionMap(ACTIONS, {"cancel": self.close, "red": self.close, "green": lambda: self.close("type")}, -1)
		self.onClose.append(self.clean)

	def clean(self):
		if self.web:
			self.web.disallow_sign_in()
		if self.picture:
			try:
				os.remove(self.picture)
			except OSError:
				pass

	def from_phone(self, token):
		"""Runs in the web server thread, so it must not touch any widget."""
		try:
			result = settings.account.adopt(token)
		except Exception as err:
			return tasks.explain(err) + ".", False
		self.web.disallow_sign_in()
		from twisted.internet import reactor
		reactor.callFromThread(self.finished, result)
		return _("Done. Continue on the TV."), True

	def finished(self, result):
		if self.alive:
			self.close(result)


class SimklSignIn(BaseScreen):
	"""Shows a code and waits until it is approved at simkl.com. Closes with True after that."""

	SIZE = 480

	def __init__(self, session):
		BaseScreen.__init__(self, session)
		handle, self.picture = tempfile.mkstemp(".png", "cocostremio-")
		os.close(handle)
		self.skin = skin.screen("CocoStremioSimklSignIn", "".join((
			skin.label("heading", 60, 50, 1800, 56, 42), skin.picture("qr", 60, 170, self.SIZE, self.SIZE, 4),
			skin.label("how", 620, 170, 1240, 200, 32), skin.label("code", 620, 390, 1240, 90, 64, skin.AMBER),
			skin.label("notice", 620, 500, 1240, 260, 30, skin.MUTED), skin.keys(count=1))))
		self["heading"] = Label(_("Sign in to Simkl"))
		self["qr"] = Pixmap()
		self["how"], self["code"] = Label(_("Loading")), Label("")
		self["notice"] = Label(_("CocoStremio sends to Simkl what you watch from now on, and reads what you watched elsewhere.\n"
			"What was watched here before is not sent."))
		self["key_red"], self["icon_red"] = Label(_("Cancel")), Pixmap()
		self["actions"] = ActionMap(ACTIONS, {"cancel": self.close, "red": self.close}, -1)
		self.timer = eTimer()
		self.timer.callback.append(self.ask)
		self.device, self.pause, self.until = None, 5, 0
		self.onLayoutFinish.append(self.begin)
		self.onClose.append(self.clean)

	def clean(self):
		self.timer.stop()
		try:
			os.remove(self.picture)
		except OSError:
			pass

	def begin(self):
		self["qr"].hide()
		self.background(settings.simkl_account.begin, self.show_code)

	def fail(self, reason):
		self["qr"].hide()
		self["code"].setText("")
		self["how"].setText(reason)

	def show_code(self, device, error):
		if error:
			return self.fail(tasks.explain(error))
		self.device = device
		self.pause = max(5, core.number(device.get("interval"), 5))
		self.until = time.monotonic() + core.number(device.get("expires_in"), 900)
		address = core.text(device.get("verification_uri")) or "https://simkl.com/pin"
		self["how"].setText(_("Scan the code with your phone and allow access,\nor open %s and enter:") % address.partition("://")[2])
		self["code"].setText(core.text(device.get("user_code")))
		try:
			with open(self.picture, "wb") as out:
				out.write(qr.png(core.text(device.get("verification_uri_complete")), skin.px(self.SIZE)))
			self["qr"].instance.setPixmap(LoadPixmap(self.picture))
			self["qr"].show()
		except (OSError, ValueError) as err:
			debug.log("no QR code: %s" % type(err).__name__)
		self.timer.start(self.pause * 1000, True)

	def ask(self):
		# Refusing at simkl.com is not reported, so only the time limit ends the waiting.
		if time.monotonic() >= self.until:
			return self.fail(_("The code has expired. Close this and try again."))
		self.background(lambda: settings.simkl_account.poll(self.device), self.answered)

	def answered(self, state, error):
		if state == "done":
			return self.close(True)
		if state == "expired":
			return self.fail(_("The code has expired. Close this and try again."))
		if error and not isinstance(error, OSError):
			return self.fail(tasks.explain(error))
		if state == "slower":
			self.pause += 5
		self.timer.start(self.pause * 1000, True)


class Grid(BaseScreen):
	ROWS = (("g0", 125), ("g1", 420), ("g2", 715))

	def __init__(self, session, title, catalog, metas=None, search=None, genre=None):
		BaseScreen.__init__(self, session)
		self.strips = [PosterRow(self, name, y) for name, y in self.ROWS]
		self.skin = skin.screen("CocoStremioGrid", "".join((
			skin.label("heading", 60, 40, 1200, 56, 40),
			skin.button("icon_yellow", "yellow", 1690, 57), skin.label("menu", 1740, 51, 120, 36, 24, skin.MUTED, skin.INK, 'valign="center"'),
			skin.label("name", 60, 1008, 1150, 44, 32),
			skin.label("info", 1220, 1010, 640, 40, 26, skin.MUTED, skin.INK, 'halign="right"'),
			frame(), "".join(s.skin() for s in self.strips))))
		self.heading, self.catalog, self.query = title, catalog, search
		self.metas = metas or []
		self.wide = bool(self.metas and self.metas[0].get("folder"))
		self.columns = LARGE.across(self.wide)
		self.genre = genre
		self.index = self.first = 0
		self.pending = 0
		self.view = None
		self.generation = 0
		self.complete = catalog is None
		self.problem = ""
		self["heading"] = Label(title)
		genres = catalog and catalog.extras.get("genre")
		self["menu"] = Label(_("Genre") if genres else "")
		self["icon_yellow"] = Pixmap()
		self.has_genres = bool(genres)
		for name in ("name", "info", "cursor"):
			self[name] = Label("")
		self["actions"] = ActionMap(ACTIONS, repeating({
			"ok": self.open_title, "cancel": self.close,
			"left": lambda: self.move(-1), "right": lambda: self.move(1),
			"up": lambda: self.move(-self.columns), "down": lambda: self.move(self.columns),
			"chplus": lambda: self.move(self.columns * 3), "chminus": lambda: self.move(-self.columns * 3),
			"yellow": self.choose_genre}), -1)
		self.onLayoutFinish.append(self.begin)

	def begin(self):
		if not self.has_genres:
			self["icon_yellow"].hide()
		if self.query:
			for shelf in search_shelves():
				self.fetch(lambda c=shelf.catalog: c.load(search=self.query))
		elif not self.metas:
			self.more()
		self.draw()

	def fetch(self, work, finished=None):
		self.pending += 1
		generation = self.generation

		def done(metas, error):
			self.pending -= 1
			known = {(m.get("type"), m["id"]) for m in self.metas}
			fresh = [m for m in metas or [] if (m.get("type"), m["id"]) not in known]
			self.metas += fresh
			if error:
				self.problem = tasks.explain(error)
			if finished:
				finished(fresh)
			self.draw()
		self.background(work, done, lambda: generation == self.generation)

	def more(self):
		if self.complete or self.pending or not self.catalog:
			return

		def finished(fresh):
			self.complete = not fresh or "skip" not in self.catalog.extras
		skip, genre = len(self.metas), self.genre
		self.fetch(lambda: self.catalog.load(skip, genre), finished)

	def draw(self):
		images.new_batch()
		if self.metas and len(self.metas) < self.first + self.columns * 5:
			self.more()  # Three lines are visible and two are made ready. Some add-ons send only a few titles at a time.
		for number, strip in enumerate(self.strips):
			start = self.first + number * self.columns
			strip.draw(self.metas[start:start + self.columns], self.wide)
		if self.metas:
			meta = self.metas[self.index]
			self["name"].setText(core.text(meta.get("name")))
			self["info"].setText(core.summary(meta))
			row, column = divmod(self.index - self.first, self.columns)
			move_cursor(self, column, self.ROWS[row][1], self.wide)
			if self.view != (self.first, len(self.metas)):
				self.view = (self.first, len(self.metas))
				after = self.first + self.columns * 3
				self.images.ahead([(self.metas[after:after + self.columns * 2], LARGE.pixels(self.wide))])
		else:
			self["cursor"].hide()
			self["info"].setText("")
			self["name"].setText(_("Loading") if self.pending else self.problem or _("No titles found"))

	def move(self, delta):
		if not self.metas:
			return
		target = self.index + delta
		if target < 0:
			target = self.index if abs(delta) > 1 else 0
		self.index = min(len(self.metas) - 1, target)
		top = self.index // self.columns * self.columns
		if top < self.first:
			self.first = top
		elif top >= self.first + self.columns * 3:
			self.first = top - self.columns * 2
		if self.index > len(self.metas) - self.columns * 4:
			self.more()
		self.draw()

	def open_title(self):
		if self.metas:
			open_meta(self, self.metas[self.index], lambda *_result: self.alive and self.draw())

	def choose_genre(self):
		genres = self.catalog and self.catalog.extras.get("genre")
		if not genres:
			return

		def chosen(choice):
			if not choice:
				return
			self.genre = choice[1]
			self["heading"].setText(self.heading + (" - " + self.genre if self.genre else ""))
			self.generation += 1
			self.metas, self.index, self.first = [], 0, 0
			self.pending, self.complete, self.problem = 0, False, ""
			self.more()
			self.draw()
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Genre"), list=[(_("All"), None)] + [(g, g) for g in genres])


class Search(BaseScreen):
	"""Letters at the left, and at the right what fits them so far."""

	LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"
	WIDE = (("space", "Space"), ("delete", "Delete"), ("clear", "Clear"))
	ACROSS, KEY_STEP, KEY, KEY_TOP = 6, 88, 78, 190
	LEFT, COLUMNS, ROWS = 660, 6, (("s0", 190), ("s1", 490))
	PHONE = {"0": " 0", "1": "1", "2": "abc2", "3": "def3", "4": "ghi4", "5": "jkl5", "6": "mno6", "7": "pqrs7", "8": "tuv8", "9": "wxyz9"}
	PAUSE = 300  # Milliseconds without a new letter before the network is asked.
	SHORTEST = 2
	PAST_TOP, PAST_STEP, PAST_HEIGHT = 190, 60, 52  # The list of previous searches.

	def __init__(self, session):
		BaseScreen.__init__(self, session)
		self.strips = [PosterRow(self, name, y, self.LEFT, self.COLUMNS) for name, y in self.ROWS]
		out = [skin.label("heading", 60, 40, 540, 60, 40), skin.label("query", 660, 40, 1186, 70, 48, skin.AMBER, skin.PANEL, 'valign="center"'),
			skin.label("key", 0, 0, self.KEY + 8, self.KEY + 8, 20, skin.AMBER, skin.AMBER).replace('zPosition="2"', 'zPosition="1"'),
			skin.label("name", 660, 800, 1186, 50, 36), skin.label("info", 660, 856, 1186, 80, 26, skin.MUTED)]
		self["key"] = Label("")
		out.append(skin.label("past", self.LEFT, 140, 1186, 40, 28, skin.MUTED))
		out.append(skin.label("line", 0, 0, 1194, self.PAST_HEIGHT + 8, 20, skin.AMBER, skin.AMBER).replace('zPosition="2"', 'zPosition="1"'))
		self["past"], self["line"] = Label(_("Previous searches")), Label("")
		for number in range(core.SEARCHES):
			self["h%d" % number] = Label("")
			out.append(skin.label("h%d" % number, self.LEFT, self.PAST_TOP + number * self.PAST_STEP, 1186, self.PAST_HEIGHT, 30, skin.PAPER, skin.PANEL, 'valign="center"'))
		for number, letter in enumerate(self.LETTERS):
			row, column = divmod(number, self.ACROSS)
			self["l%d" % number] = Label(letter.upper())
			out.append(skin.label("l%d" % number, *(self.place(row, column) + (self.KEY, self.KEY, 34, skin.PAPER, skin.PANEL, 'halign="center" valign="center"'))))
		for number, (name, title) in enumerate(self.WIDE):
			self[name] = Label(_(title))
			out.append(skin.label(name, *(self.place(self.ACROSS, number * 2) + (self.KEY_STEP + self.KEY, self.KEY, 26, skin.PAPER, skin.PANEL, 'halign="center" valign="center"'))))
		out.append(skin.label("everywhere", *(self.place(self.ACROSS + 1, 0) + (self.KEY_STEP * 5 + self.KEY, self.KEY, 28, skin.AMBER, skin.PANEL, 'halign="center" valign="center"'))))
		self.skin = skin.screen("CocoStremioSearch", "".join(out) + frame() + "".join(s.skin() for s in self.strips) + skin.keys())
		for name in ("name", "info", "cursor"):
			self[name] = Label("")
		self["everywhere"] = Label(_("Search"))
		self["heading"], self["query"] = Label(_("Search")), Label("")
		self.add_keys(_("Delete"), _("Search"), _("Space"), _("Other keyboard"))
		self.typed, self.metas, self.problem = "", [], ""
		self.answers = {}  # What was found for each text, so that deleting a letter is immediate.
		self.row = self.column = self.index = 0
		self.in_results = self.waiting = False  # The first also stands for the list of previous searches.
		self.tapped, self.tapped_at = "", 0
		self.timer = eTimer()
		self.timer.callback.append(self.ask)
		self.onClose.append(self.timer.stop)
		actions = dict(repeating({"ok": self.press, "cancel": self.back, "red": self.red, "green": self.search_all,
			"yellow": self.yellow, "blue": self.other_keyboard,
			"left": lambda: self.move(-1, 0), "right": lambda: self.move(1, 0), "up": lambda: self.move(0, -1), "down": lambda: self.move(0, 1)}))
		for digit in self.PHONE:
			actions[digit] = lambda digit=digit: self.tap(digit)
		self["actions"] = ActionMap(ACTIONS + ["NumberActions"], actions, -1)
		self.onLayoutFinish.append(self.draw)

	def place(self, row, column):
		return LEFT + column * self.KEY_STEP, self.KEY_TOP + row * self.KEY_STEP

	# --- previous searches ---

	def previous(self):
		"""Those that fit, while there are too few letters for titles."""
		start = core.fold(self.typed).strip()
		return [] if len(start) >= self.SHORTEST else [q for q in settings.store.searches if core.fold(q).startswith(start)]

	def red(self):
		if self.in_results and self.previous():
			self.forget(self.previous()[self.index])
		else:
			self.delete()

	def yellow(self):
		if self.in_results and self.previous():
			self.forget(None)
		else:
			self.write(" ")

	def forget(self, query):
		settings.store.forget_search(query)
		left = len(self.previous())
		self.in_results, self.index = left > 0, max(0, min(self.index, left - 1))
		self.draw()

	# --- typing ---

	def write(self, letters):
		self.change(self.typed + letters if self.typed or letters.strip() else "")

	def tap(self, digit):
		"""Like on an old phone: the same key again within a second gives its next letter."""
		letters, now = self.PHONE[digit], time.monotonic()
		if self.tapped == digit and now - self.tapped_at < 1 and self.typed and self.typed[-1] in letters:
			self.change(self.typed[:-1] + letters[(letters.index(self.typed[-1]) + 1) % len(letters)])
		else:
			self.write(letters[0])
		self.tapped, self.tapped_at = digit, now

	def delete(self):
		self.change(self.typed[:-1])

	def other_keyboard(self):
		"""For accents and other alphabets."""
		def entered(text):
			if text is not None:
				self.change(text.lstrip())
				if text.strip():
					self.search_all()  # Confirmed there, so it is complete.
		self.session.openWithCallback(entered, VirtualKeyBoard, title=_("Search movies and series"), text=self.typed)

	def change(self, text):
		self.typed, self.tapped = text, ""
		self.index, self.in_results, self.problem = 0, False, ""
		self.timer.stop()
		query = text.strip()
		self.waiting = len(query) >= self.SHORTEST and query not in self.answers
		if self.waiting:
			self.timer.start(self.PAUSE, True)
		if len(query) < self.SHORTEST:
			self.metas = []
		elif not self.waiting:
			self.show_found(query)
		self.draw()  # While it waits, the titles of the text before stay.

	def ask(self):
		query = self.typed.strip()

		def done(metas, error):
			self.waiting = False
			if error:
				self.metas, self.problem = [], tasks.explain(error)
			else:
				self.answers[query] = metas
				self.show_found(query)
			self.draw()
		self.background(lambda: core.suggest(query), done, lambda: query == self.typed.strip())

	def show_found(self, query):
		"""Titles of the user that fit go first among equals."""
		own = [m for m in settings.store.watching() + settings.store.saved() if any(w.startswith(core.fold(query)) for w in self.tails(m))]
		self.metas = core.best_first(own + self.answers[query], query)[:self.COLUMNS * len(self.ROWS)]

	@staticmethod
	def tails(meta):
		words = core.fold(meta.get("name")).split()
		return [" ".join(words[n:]) for n in range(len(words))]

	# --- moving and choosing ---

	def move(self, x, y):
		past = self.previous()
		if self.in_results and past:
			if x < 0:
				self.in_results, self.index = False, 0
			else:
				self.index = max(0, min(len(past) - 1, self.index + y))
		elif self.in_results:
			row, column = divmod(self.index, self.COLUMNS)
			if x < 0 and not column:
				self.in_results, self.index = False, 0
			else:
				target = self.index + x + y * self.COLUMNS
				if y > 0 and not row and target >= len(self.metas) > self.COLUMNS:
					target = len(self.metas) - 1
				if 0 <= target < len(self.metas) and (y or target // self.COLUMNS == row):
					self.index = target
		else:
			step = (1, 2, self.ACROSS)[max(0, self.row - self.ACROSS + 1)] if x else 1  # The keys of the last rows are wide.
			column = (self.column // step + x) * step
			if column >= self.ACROSS:
				self.in_results = bool(self.metas or past)
				self.index = min(len(past) - 1, self.row * self.KEY_STEP // self.PAST_STEP) if past else self.COLUMNS if self.row > 2 and len(self.metas) > self.COLUMNS else 0
			else:
				self.row, self.column = max(0, min(self.ACROSS + 1, self.row + y)), max(0, column)
		self.draw()

	def press(self):
		if self.in_results and self.previous():
			return self.search_all()
		if self.in_results:
			settings.store.remember_search(core.text(self.metas[self.index].get("name")))
			return open_meta(self, self.metas[self.index], lambda *_result: self.alive and self.draw())
		if self.row < self.ACROSS:
			return self.write(self.LETTERS[self.row * self.ACROSS + self.column])
		if self.row > self.ACROSS:
			return self.search_all()
		(lambda: self.write(" "), self.delete, lambda: self.change(""))[self.column // 2]()

	def back(self):
		if self.in_results:
			self.in_results, self.index = False, 0
			return self.draw()
		self.close()

	def search_all(self):
		query = self.previous()[self.index] if self.in_results and self.previous() else self.typed.strip()
		if query:
			settings.store.remember_search(query)
			if self.in_results and not self.metas:
				self.index = 0  # It is the first one now.
			self.session.openWithCallback(lambda *_result: self.alive and self.draw(), Results, query)

	def draw(self):
		images.new_batch()
		self["query"].setText(" " + self.typed.replace(" ", "\u00a0") + "_")
		for number, strip in enumerate(self.strips):
			strip.draw(self.metas[number * self.COLUMNS:(number + 1) * self.COLUMNS])
		wide = self.row == self.ACROSS
		full = self.row > self.ACROSS
		x, y = self.place(self.row, 0 if full else self.column // 2 * 2 if wide else self.column)
		key = self["key"].instance
		key.move(ePoint(skin.px(x - 4), skin.px(y - 4)))
		key.resize(eSize(skin.px((self.KEY_STEP * 5 if full else self.KEY_STEP if wide else 0) + self.KEY + 8), skin.px(self.KEY + 8)))
		self["key"].hide() if self.in_results else self["key"].show()
		meta = self.metas[self.index] if self.metas else None
		past = self.previous()
		self["past"].setText(_("Previous searches") if past else _("Suggestions"))
		self["past"].show() if past or self.metas else self["past"].hide()
		for number in range(core.SEARCHES):
			line = self["h%d" % number]
			line.setText("  " + past[number] if number < len(past) else "")
			line.show() if number < len(past) else line.hide()
		chosen = self.in_results and bool(past)
		if chosen:
			self["line"].instance.move(ePoint(skin.px(self.LEFT - 4), skin.px(self.PAST_TOP + self.index * self.PAST_STEP - 4)))
		self["line"].show() if chosen else self["line"].hide()
		self["key_red"].setText(_("Remove") if chosen else _("Delete"))
		self["key_yellow"].setText(_("Remove all") if chosen else _("Space"))
		if self.in_results and not past:
			row, column = divmod(self.index, self.COLUMNS)
			move_cursor(self, column, self.ROWS[row][1], left=self.LEFT)
		else:
			self["cursor"].hide()
		if meta:
			self["name"].setText(core.text(meta.get("name")))
			self["info"].setText(core.summary(meta))
		else:
			self["name"].setText("" if len(self.typed.strip()) < self.SHORTEST else _("Loading") if self.waiting else self.problem or _("No titles found"))
			self["info"].setText(_("Titles appear while you type. The number keys type letters too.") if len(self.typed.strip()) < self.SHORTEST
				else "" if self.waiting else _("The green button asks all your add-ons."))


class Lines:
	"""A list of slim cards with a small text at the right, for a part of a screen. Each row starts with (title, value, small text)."""

	STEP = 64

	def __init__(self, screen, x, y, count):
		self.screen, self.x, self.y, self.count = screen, x, y, count
		self.list, self.at, self.first = [], 0, 0
		self.loaded, self.painted = {}, {}
		self.onSelectionChanged = []
		for line in range(count):
			screen["line%d" % line], screen["row%d" % line], screen["note%d" % line] = Pixmap(), Label(""), Label("")

	def skin(self):
		out = []
		for line in range(self.count):
			y = self.y + line * self.STEP
			out += [skin.picture("line%d" % line, self.x, y, 1130, 56, 1), skin.label("row%d" % line, self.x + 30, y + 8, 800, 40, 28, skin.PAPER, skin.PANEL, 'valign="center"'),
				skin.label("note%d" % line, self.x + 840, y + 8, 260, 40, 24, skin.MUTED, skin.PANEL, 'halign="right" valign="center"')]
		return "".join(out)

	def draw(self):
		self.first = max(0, min(max(self.at - self.count + 1, min(self.first, self.at)), len(self.list) - self.count))
		for line in range(self.count):
			widgets = [self.screen["%s%d" % (name, line)] for name in ("line", "row", "note")]
			row = self.list[self.first + line] if self.first + line < len(self.list) else None
			for widget in widgets:
				widget.show() if row else widget.hide()
			if not row:
				continue
			picture = "line_on" if self.first + line == self.at else "line"
			if self.painted.get(line) != picture:
				self.painted[line] = picture
				if picture not in self.loaded:
					self.loaded[picture] = LoadPixmap(skin.icon(picture, 1130, 753))
				widgets[0].instance.setPixmap(self.loaded[picture])
			widgets[1].setText(row[0])
			widgets[2].setText(row[2])

	def setList(self, rows):
		self.list = rows
		self.moveToIndex(self.at)

	def moveToIndex(self, index):
		self.at = max(0, min(len(self.list) - 1, index))
		self.draw()
		for changed in self.onSelectionChanged:
			changed()

	def up(self):
		self.moveToIndex(self.at - 1)

	def down(self):
		self.moveToIndex(self.at + 1)

	def getSelectionIndex(self):
		return self.at

	def getCurrent(self):
		return self.list[self.at] if self.list else None


class Details(BaseScreen):
	def __init__(self, session, meta):
		BaseScreen.__init__(self, session)
		self.lines = Lines(self, 60, 618, 6)
		self.skin = skin.screen("CocoStremioDetails", "".join((
			skin.picture("backdrop", 860, 0, 1060, 596, 1), skin.fade("fade", 860, 0),
			skin.label("title", 60, 60, 1060, 140, 56, extra='valign="top" transparent="1"').replace('zPosition="2"', 'zPosition="3"'),
			skin.label("info", 60, 205, 1060, 40, 28, skin.MUTED, extra='transparent="1"').replace('zPosition="2"', 'zPosition="3"'),
			skin.label("plot", 60, 265, 1000, 270, 28, extra='transparent="1"').replace('zPosition="2"', 'zPosition="3"'),
			skin.label("season", 60, 562, 1060, 46, 32, skin.AMBER, extra='transparent="1"').replace('zPosition="2"', 'zPosition="3"'),
			skin.label("cast", 1240, 650, 620, 350, 26, skin.MUTED),
			skin.button("icon_menu", "menu", 1420, 1034), skin.label("key_menu", 1470, 1028, 280, 36, 26, skin.MUTED, skin.INK, 'valign="center"'),
			self.lines.skin(), skin.keys())))
		self["icon_menu"], self["key_menu"] = Pixmap(), Label(_("More"))
		self.meta = dict(meta)
		self.meta.setdefault("type", "movie")
		self["backdrop"], self["fade"] = Pixmap(), Pixmap()
		for name in ("title", "info", "plot", "season", "cast"):
			self[name] = Label("")
		self.add_keys(green=_("Play"), yellow=_("Mark as watched"))
		self.seasons = []
		self.season = 0
		self.backdrop = None
		self["actions"] = ActionMap(ACTIONS, repeating({
			"ok": self.open_streams, "green": self.open_streams, "cancel": self.close,
			"left": lambda: self.change_season(-1), "right": lambda: self.change_season(1),
			"up": self.lines.up, "down": self.lines.down,
			"red": self.forget, "yellow": self.toggle_watched, "blue": self.toggle_saved, "menu": self.more}), -1)
		self.lines.onSelectionChanged.append(self.describe)
		self.onLayoutFinish.append(self.begin)

	def begin(self):
		self["backdrop"].hide()
		self["fade"].hide()
		self.draw()
		self["season"].setText(_("Loading"))
		kind, ident = self.meta["type"], self.meta["id"]
		addons = settings.store.supporting("meta", kind, ident)

		def done(meta, error):
			if meta:
				self.meta.update(meta)
				self.meta["type"], self.meta["id"] = kind, ident
			self.seasons = core.episodes(self.meta)
			store = settings.store
			following = store.upcoming(self.meta) if self.seasons else None
			start = following["id"] if following and core.is_released(following) else store.last_video(self.meta)
			for index, (_season, videos) in enumerate(self.seasons):
				if any(v["id"] == start for v in videos):
					self.season = index
			self.draw()
			for index, video in enumerate(self.videos()):
				if video["id"] == start:
					self.lines.moveToIndex(index)
			if meta and self.seasons and store.entry(self.meta).get("watching") and store.learn(self.meta):
				store.save_library()
			if error and not meta:
				self["season"].setText(_("Details unavailable: ") + tasks.explain(error))
			if meta:
				self.background(lambda: core.directors(kind, ident), directed)

		def directed(found, _error):
			if found and found != core.names(self.meta.get("director")):
				self.meta["director"] = found
				self.draw(keep=True)
		self.background(lambda: core.load_meta(addons, kind, ident), done)

	def videos(self):
		if self.seasons:
			return self.seasons[self.season][1]
		hints = self.meta.get("behaviorHints")
		default = hints.get("defaultVideoId") if isinstance(hints, dict) else None
		return [{"id": default or self.meta["id"], "title": _("Choose a stream")}]

	def draw(self, keep=False):
		index = self.lines.getSelectionIndex() if keep else 0
		self["title"].setText(core.text(self.meta.get("name")))
		self["info"].setText(core.summary(self.meta))
		makers, cast = core.text(core.names(self.meta.get("director"))[:3]), core.text(core.names(self.meta.get("cast"))[:6])
		self["cast"].setText("\n\n".join(line for line in (_("Directed by ") + makers if makers else "", _("With ") + cast if cast else "") if line))
		rows = []
		for video in self.videos():
			state = settings.store.progress(self.meta, video["id"])
			line = core.video_title(video)
			if self.seasons:
				line = "%d. %s" % (core.number(video.get("episode") or video.get("number")), line)
			note = ""
			if state.get("done"):
				note = _("Watched")
			elif state.get("pos"):
				note = _("At %s") % core.clock(state["pos"])
			elif state.get("share"):
				note = _("At %s") % ("%d%%" % (state["share"] * 100))
			rows.append((line, video, note))
		self.lines.setList(rows)
		self.lines.moveToIndex(min(index, len(rows) - 1))
		title = ""
		if self.seasons:
			number = self.seasons[self.season][0]
			title = _("Season %d") % number if number else _("Specials")
			if len(self.seasons) > 1:
				title += _("    Left/Right to change")
		self["season"].setText(title)
		entry = settings.store.entry(self.meta)
		self["key_blue"].setText(_("Remove from my list") if settings.store.is_saved(self.meta) else _("Add to my list"))
		self["key_red"].setText(_("Stop continuing") if entry.get("watching") else "")
		getattr(self["icon_red"], "show" if entry.get("watching") else "hide")()
		self.describe()
		art = self.meta.get("background")
		if art and art != self.backdrop:
			self.backdrop = art
			self["backdrop"].hide()
			self["fade"].hide()
			self.images.request(art, skin.px(1060), skin.px(596), lambda: self.backdrop == art, self.show_backdrop)

	def show_backdrop(self, pixmap):
		self["backdrop"].instance.setPixmap(pixmap)
		self["backdrop"].show()
		self["fade"].show()

	def current(self):
		row = self.lines.getCurrent()
		return row[1] if row else None

	def describe(self):
		video = self.current()
		plot = core.text(video.get("overview") or video.get("description")) if video and self.seasons else ""
		self["plot"].setText(plot or core.text(self.meta.get("description")))
		can_mark = bool(video) and not core.is_live(self.meta)
		done = can_mark and settings.store.progress(self.meta, video["id"]).get("done")
		self["key_yellow"].setText("" if not can_mark else _("Mark as not watched") if done else _("Mark as watched"))
		self["icon_yellow"].show() if can_mark else self["icon_yellow"].hide()

	def select_next(self, last):
		"""After playing: go to the episode that follows."""
		for index, video in enumerate(self.videos()):
			if video["id"] == last:
				if settings.store.progress(self.meta, last).get("done"):
					if index + 1 < len(self.videos()):
						index += 1
					elif self.season + 1 < len(self.seasons) and self.seasons[self.season + 1][0]:
						self.season += 1
						self.draw()
						index = 0
				self.lines.moveToIndex(index)
				return

	def change_season(self, delta):
		target = self.season + delta
		if 0 <= target < len(self.seasons):
			self.season = target
			self.draw()

	def open_streams(self, like=None):
		video = self.current()
		if not video:
			return
		title = core.text(self.meta.get("name"))
		if self.seasons:
			title += " %dx%02d %s" % (core.number(video.get("season")),
				core.number(video.get("episode") or video.get("number")), core.video_title(video))

		def closed(result=None, played=None):
			self.draw(keep=True)
			way = settings.options.next_episode.value
			if way == "off" or result != "finished" or not self.seasons:
				return
			self.select_next(video["id"])
			following = self.current()
			if following and following["id"] != video["id"] and core.is_released(following):
				def answered(answer):
					if answer:
						self.open_streams(played)
				if way == "0":
					return answered(True)
				# When the time is up, the receiver takes the marked answer, which is yes.
				self.session.openWithCallback(answered, MessageBox, _("Play the next episode?\n%s") % core.video_title(following),
					MessageBox.TYPE_YESNO, timeout=-1 if way == "ask" else int(way))
		self.session.openWithCallback(closed, Streams, self.meta, video, title, like)

	# --- more ---

	def choose(self, title, choices):
		def chosen(choice):
			if choice:
				choice[1]()
		self.session.openWithCallback(chosen, ChoiceBox, title=title, list=choices)

	def more(self):
		choices, video = [], self.current()
		if self.seasons and video and not core.is_live(self.meta):
			number, videos = self.seasons[self.season]
			out = [v["id"] for v in videos if core.is_released(v)]
			done = [bool(settings.store.progress(self.meta, v).get("done")) for v in out]
			name = _("Season %d") % number if number else _("Specials")
			if not all(done):
				choices.append((_("%s: mark all as watched") % name, lambda: self.mark(out, True)))
			if any(done):
				choices.append((_("%s: mark all as not watched") % name, lambda: self.mark(out, False)))
			earlier = [v for season, found in self.seasons[:self.season + 1] if season for v in found]
			here = next((i for i, v in enumerate(earlier) if v["id"] == video["id"]), 0)
			earlier = [v["id"] for v in earlier[:here + 1] if core.is_released(v)]
			if here and number and not all(settings.store.progress(self.meta, v).get("done") for v in earlier):
				choices.append((_("Mark everything up to this episode as watched"), lambda: self.mark(earlier, True)))
		similar = self.similar()
		if similar:
			choices.append((_("More of the same genre"), lambda: similar[0][1]() if len(similar) == 1 else self.choose(_("More of the same genre"), similar)))
		people = [(name, lambda n=name: self.find(n)) for name in dict.fromkeys(core.names(self.meta.get("director")) + core.names(self.meta.get("cast")))]
		if people:
			choices.append((_("Titles with the same people"), lambda: self.choose(_("Titles with the same people"), people)))
		trailers = core.trailers(self.meta)
		if trailers:
			choices.append((_("Trailer on your phone"), lambda: self.session.open(PhoneLink, _("Trailer"), "https://youtu.be/" + trailers[0])))
		if choices:
			self.choose(core.text(self.meta.get("name")), choices)

	def mark(self, videos, done):
		settings.store.mark(self.meta, videos, done)
		self.draw(keep=True)

	def similar(self):
		"""The genres of this title that a catalog of an add-on can list."""
		found = []
		for genre in core.names(self.meta.get("genres") or self.meta.get("genre")):
			for catalog in (c for a in settings.store.addons for c in a.catalogs):
				if catalog.type == self.meta["type"] and genre in catalog.extras.get("genre", ()) and catalog.required <= {"genre"}:
					found.append((genre, lambda c=catalog, g=genre: self.session.openWithCallback(self.returned, Grid, "%s - %s" % (c.title, g), c, genre=g)))
					break
		return found

	def find(self, name):
		self.session.openWithCallback(self.returned, Results, name)

	def returned(self, *_result):
		if self.alive:
			self.draw(keep=True)

	def toggle_saved(self):
		settings.store.toggle_saved(self.meta)
		self.draw(keep=True)

	def toggle_watched(self):
		video = self.current()
		if video and not core.is_live(self.meta):
			done = settings.store.progress(self.meta, video["id"]).get("done")
			settings.store.set_progress(self.meta, video["id"], 0 if done else 1, 1)
			self.draw(keep=True)

	def forget(self):
		if settings.store.entry(self.meta).get("watching"):
			settings.store.forget_progress(self.meta)
			self.draw(keep=True)


class PhoneLink(BaseScreen):
	"""A QR code for something that the phone can show, but the receiver cannot."""

	SIZE = 480

	def __init__(self, session, title, link):
		BaseScreen.__init__(self, session)
		handle, self.picture = tempfile.mkstemp(".png", "cocostremio-")
		with os.fdopen(handle, "wb") as out:
			out.write(qr.png(link, skin.px(self.SIZE)))
		self.skin = skin.screen("CocoStremioPhoneLink", "".join((
			skin.label("heading", 60, 50, 1800, 56, 42), skin.picture("qr", 60, 170, self.SIZE, self.SIZE, 4),
			skin.label("how", 620, 170, 1240, 200, 32), skin.keys(count=1))))
		self["heading"], self["qr"] = Label(title), Pixmap()
		self["how"] = Label(_("Scan the code with your phone to watch it on YouTube.") + "\n\n" + link)
		self["key_red"], self["icon_red"] = Label(_("Close")), Pixmap()
		self["actions"] = ActionMap(ACTIONS, {"cancel": self.close, "red": self.close, "ok": self.close}, -1)
		self.onLayoutFinish.append(self.show_code)
		self.onClose.append(lambda: os.remove(self.picture))

	def show_code(self):
		self["qr"].instance.setPixmap(LoadPixmap(self.picture))


class Streams(BaseScreen):
	def __init__(self, session, meta, video, title, like=None):
		"""like: start the stream that fits this one from the episode before by itself."""
		BaseScreen.__init__(self, session)
		self.skin = skin.screen("CocoStremioStreams", "".join((
			skin.label("title", 60, 50, 1330, 56, 42),
			skin.button("icon_yellow", "yellow", 1430, 57), skin.label("key_yellow", 1480, 51, 160, 36, 24, skin.MUTED, skin.INK, 'valign="center"'),
			skin.button("icon_blue", "blue", 1650, 57), skin.label("key_blue", 1700, 51, 160, 36, 24, skin.MUTED, skin.INK, 'valign="center"'),
			skin.label("status", 60, 112, 1800, 40, 26, skin.MUTED),
			# The colours in a row stay when it is selected, so its text stays light and the bar is dark.
			skin.menu("list", 60, 175, 1800, 616, 56, 28, (skin.PAPER, skin.BROWN)),
			skin.label("detail", 60, 815, 1800, 230, 26, skin.MUTED))))
		self.meta, self.video, self.full_title = meta, video, title
		self["title"] = Label(title)
		self["status"] = Label("")
		self["detail"] = Label("")
		self["list"] = MenuList([])
		self["icon_yellow"], self["key_yellow"] = Pixmap(), Label(_("Filter"))
		self["icon_blue"], self["key_blue"] = Pixmap(), Label(_("Sort"))
		self.streams, self.shown = [], []  # All, and those in the list.
		self.like = like
		self.limit = int(settings.options.stream_limit.value)
		self.wanted, self.wanted_name = None, ""  # The filter.
		self.playing = None
		self.pending = 0
		self.problems = []
		self["actions"] = ActionMap(ACTIONS, repeating({
			"ok": self.play, "cancel": self.close,
			"up": lambda: self.browse("up"), "down": lambda: self.browse("down"),
			"left": lambda: self.browse("pageUp"), "right": lambda: self.browse("pageDown"),
			"yellow": self.choose_filter, "blue": self.choose_order}), -1)
		self["list"].onSelectionChanged.append(self.describe)
		self.onLayoutFinish.append(self.begin)

	def browse(self, step):
		self.like = None  # The viewer is choosing, do not start anything by itself.
		getattr(self["list"], step)()

	def begin(self):
		embedded = core.dicts(self.video.get("streams"))
		self.hidden = 0
		self.streams = []
		self.keep([core.Stream(_("Included"), s) for s in embedded], -1)
		kind, ident = self.meta["type"], self.video["id"]
		addons = settings.store.supporting("stream", kind, ident)
		self.pending = len(addons)
		self.have_addons = bool(addons)
		for order, addon in enumerate(addons):
			self.background(lambda a=addon: core.load_streams(a, kind, ident),
				lambda result, error, a=addon, o=order: self.arrived(a, o, result, error))
		self.draw()

	def keep(self, streams, order):
		"""Only plain video links can be played on a receiver, the rest is counted and dropped."""
		for stream in streams:
			if stream.address():
				stream.order = order
				self.streams.append(stream)
			else:
				self.hidden += 1

	def arrived(self, addon, order, result, error):
		self.pending -= 1
		if error:
			debug.log("streams from %s failed: %s" % (addon.name, tasks.explain(error)))
			self.problems.append("%s: %s" % (addon.name, tasks.explain(error)))
		self.keep(result or [], order)
		# Answers arrive in any order, the add-on order decides the list.
		self.streams.sort(key=lambda s: s.order)
		self.draw()
		found = core.alike(self.shown, self.like, not self.pending) if self.like else None
		if found:
			self["list"].moveToIndex(self.shown.index(found))
			self.play()

	def choose_filter(self):
		self.like = None
		lines = sorted({s.traits[0] for s in self.streams} - {0}, reverse=True)
		choices = [(_("All"), None)] + [("%dp" % n, lambda s, n=n: s.traits[0] == n) for n in lines]
		spoken = {settings.language_name(code): code for code in {c for s in self.streams for c in s.traits[2]}}
		choices += [(name, lambda s, c=spoken[name]: c in s.traits[2]) for name in sorted(spoken)]
		senders = list(dict.fromkeys(s.addon_name for s in self.streams))
		if len(senders) > 1:
			choices += [(name, lambda s, n=name: s.addon_name == n) for name in senders]

		def chosen(choice):
			if choice:
				self.wanted_name, self.wanted = choice if choice[1] else ("", None)
				self.limit = 0  # Whoever chooses here wants to see it.
				self.draw()
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Show only"), list=choices)

	def choose_order(self):
		self.like = None

		def chosen(choice):
			if choice:
				settings.options.stream_order.value = choice[1]
				settings.options.stream_order.save()
				self.draw()
				self["list"].moveToIndex(0)
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Sort"), list=[(_(name), order) for order, name in settings.ORDERS])

	def draw(self):
		selected = self.current()
		self.shown = core.arrange(self.streams, settings.options.stream_order.value, self.limit, settings.options.audio.value)
		if self.wanted:
			self.shown = [s for s in self.shown if self.wanted(s)]
		self["list"].setList([(emoji.paint(stream.label, skin.PAPER), stream) for stream in self.shown])
		if selected in self.shown:
			self["list"].moveToIndex(self.shown.index(selected))
		if self.streams:
			status = _("%d streams") % len(self.shown) if len(self.shown) != 1 else _("1 stream")
			if self.wanted_name:
				status += "    " + self.wanted_name
			if len(self.shown) < len(self.streams):
				status += _("    %d left out by the filter") % (len(self.streams) - len(self.shown))
		elif not self.have_addons:
			status = _("None of your add-ons provides streams for this title. Install one with the yellow button on the home screen.")
		else:
			status = "" if self.pending else _("No video found")
		if self.hidden:
			status += _("    %d hidden, not a video link") % self.hidden
		if self.pending:
			status = (status + "    " if status else "") + _("Waiting for %d more") % self.pending
		self["status"].setText("    ".join([status] + self.problems[:2]))
		self.describe()

	def current(self):
		row = self["list"].getCurrent()
		return row[1] if row else None

	def describe(self):
		stream = self.current()
		self["detail"].setText(emoji.paint("%s\n%s\n%s" % (stream.addon_name, stream.name, stream.description), skin.MUTED) if stream else "")

	def play(self):
		stream = self.current()
		if stream:
			self.like = None
			self.playing = stream
			play(self.session, stream, self.meta, self.video["id"], self.full_title, self.played)

	def played(self, result=None, reason=""):
		if result == "finished":
			self.close("finished", self.playing)
		elif result == "failed":
			self.message(_("Playback stopped: %s\n\nTry another stream, or change the player in Settings.") % (reason or _("unknown reason")))


class Addons(BaseScreen):
	def __init__(self, session, web):
		BaseScreen.__init__(self, session)
		self.skin = skin.screen("CocoStremioAddons", "".join((
			skin.label("heading", 60, 50, 1000, 56, 42),
			skin.menu("list", 60, 140, 1000, 840, 60, 32),
			skin.label("detail", 1120, 140, 740, 420, 28, skin.MUTED),
			skin.label("phone", 1120, 600, 740, 380, 30), skin.keys())))
		self["heading"] = Label(_("Add-ons"))
		self["list"] = MenuList([])
		self["detail"] = Label("")
		self["phone"] = Label("")
		self.add_keys(_("Remove"), _("Add address"), _("Move up"), _("Update all"))
		self["actions"] = ActionMap(ACTIONS, repeating({
			"cancel": self.close, "up": self["list"].up, "down": self["list"].down,
			"left": self["list"].pageUp, "right": self["list"].pageDown,
			"red": self.remove, "green": self.enter, "yellow": self.move_up, "blue": self.update}), -1)
		self["list"].onSelectionChanged.append(self.describe)
		self.remote = web
		self.onLayoutFinish.append(self.begin)
		self.onClose.append(self.stop_remote)

	def begin(self):
		self.draw()
		if settings.account.signed_in:
			for color in ("red", "green", "yellow"):
				self["icon_" + color].hide()
				self["key_" + color].hide()
			self["phone"].setText(_("These add-ons come from your Nuvio account.\n\nChange them in Nuvio, then use Settings, Nuvio account, Sync now."))
		elif self.remote:
			from .remoteadd import local_address
			address = local_address()
			if address:
				self.remote.allow(self.install_from_phone)
				self["phone"].setText(_("Add from your phone\n\nOpen  http://%s:%d\nPIN  %s\n\nThe page works while this screen is open.") % (
					address, self.remote.port, self.remote.pin))

	def stop_remote(self):
		if self.remote:
			self.remote.disallow()

	def install_from_phone(self, url):
		"""Runs in the web server thread, so it must not touch any widget."""
		try:
			addon = core.Addon.install(url)
		except Exception as err:
			return _("Not added. ") + tasks.explain(err)
		from twisted.internet import reactor
		reactor.callFromThread(self.added, addon, None)
		return _("%s was added.") % addon.name

	def draw(self, index=None):
		if index is None:
			index = self["list"].getSelectionIndex() or 0
		rows = [("%s   %s" % (a.name, core.text(a.manifest.get("version"))), a) for a in settings.store.addons]
		self["list"].setList(rows)
		if rows:
			self["list"].moveToIndex(max(0, min(index, len(rows) - 1)))
		self.describe()

	def current(self):
		row = self["list"].getCurrent()
		return row[1] if row else None

	def describe(self):
		addon = self.current()
		if not addon:
			self["detail"].setText(_("No add-ons installed."))
			return
		names = [r.get("name") if isinstance(r, dict) else r for r in addon.manifest.get("resources") or []]
		self["detail"].setText(_("%s\n\nProvides: %s\nServer: %s%s") % (
			core.text(addon.manifest.get("description")), core.text(names), core.urlsplit(addon.url).hostname,
			_("\nFrom your Nuvio account") if addon.source else ""))

	def managed(self):
		if settings.account.signed_in:
			self.message(_("Your add-ons come from Nuvio. Change them there, or sign out of Nuvio in the settings."))
			return True
		return False

	def enter(self):
		if self.managed():
			return

		def entered(url):
			if url and url.strip():
				self["heading"].setText(_("Add-ons    Connecting"))
				self.background(lambda: core.Addon.install(url), self.added)
		self.session.openWithCallback(entered, VirtualKeyBoard, title=_("Add-on address"), text="https://")

	def added(self, addon, error):
		if addon:
			settings.store.add(addon)
		if not self.alive:
			return
		self["heading"].setText(_("Add-ons"))
		if error:
			self.message(tasks.explain(error))
		else:
			self.draw(len(settings.store.addons) - 1)

	def remove(self):
		addon = self.current()
		if not addon:
			return
		if not addon.builtin and self.managed():
			return

		def confirmed(answer):
			if answer:
				settings.store.remove(addon)
				self.draw()
		self.session.openWithCallback(confirmed, MessageBox, _("Remove %s?") % addon.name, MessageBox.TYPE_YESNO)

	def move_up(self):
		if self.current() and not self.managed():
			self.draw(settings.store.move(self["list"].getSelectionIndex(), -1))

	def update(self):
		addons = [a for a in settings.store.addons if not a.builtin]
		if not addons:
			return
		self["heading"].setText(_("Add-ons    Updating"))

		def work():
			fresh, failed = [], []
			for addon in addons:
				try:
					fresh.append(core.Addon.install(addon.url))
				except Exception:
					failed.append(addon.name)
			return fresh, failed

		def done(result, error):
			fresh, failed = result
			installed = {a.url for a in settings.store.addons}
			for addon in fresh:
				if addon.url in installed:
					settings.store.add(addon)
			self["heading"].setText(_("Add-ons"))
			self.draw()
			if failed:
				self.message(_("Could not update: ") + ", ".join(failed))
		self.background(work, done)


class Components(BaseScreen):
	"""Shows which optional parts are installed, and installs the others from the feed."""

	def __init__(self, session):
		BaseScreen.__init__(self, session)
		self.skin = skin.screen("CocoStremioComponents", "".join((
			skin.label("heading", 60, 50, 1800, 56, 42),
			skin.menu("list", 60, 140, 1000, 420, 60, 32),
			skin.label("detail", 1120, 150, 740, 400, 30, skin.MUTED),
			skin.label("status", 60, 620, 1800, 360, 30, skin.AMBER), skin.keys(count=2))))
		self["heading"] = Label(_("Components"))
		self["list"] = MenuList([])
		self["detail"] = Label("")
		self["status"] = Label("")
		for name, value in (("key_red", _("Close")), ("key_green", _("Install missing"))):
			self[name] = Label(value)
			self[name.replace("key", "icon")] = Pixmap()
		self.busy = False
		self["actions"] = ActionMap(ACTIONS, repeating({
			"cancel": self.leave, "red": self.leave, "green": self.install, "ok": self.install,
			"up": self["list"].up, "down": self["list"].down}), -1)
		self["list"].onSelectionChanged.append(self.describe)
		self.onLayoutFinish.append(self.draw)

	def draw(self):
		index = self["list"].getSelectionIndex() or 0
		self.lacking = components.missing()
		self["list"].setList([("%s    %s" % (p.title, _("not installed") if p in self.lacking else _("installed")), p) for p in components.PARTS])
		self["list"].moveToIndex(index)
		for name in ("key_green", "icon_green"):
			getattr(self[name], "show" if self.lacking and not self.busy else "hide")()
		if not self.busy and not self.lacking:
			self["status"].setText(_("Everything is installed."))
		self.describe()

	def describe(self):
		row = self["list"].getCurrent()
		if row:
			self["detail"].setText(_("%s\n\nPackage: %s") % (row[1].purpose, row[1].package))

	def leave(self):
		if self.busy:
			self["status"].setText(_("Please wait, the installation is still running."))
		else:
			self.close()

	def install(self):
		if self.busy or not self.lacking:
			return

		def confirmed(answer):
			if answer:
				self.busy = True
				self.wanted, self.problems = list(self.lacking), []
				self.draw()
				self["status"].setText(_("Reading the package list"))
				self.background(lambda: components.opkg("update"), self.updated)
		self.session.openWithCallback(confirmed, MessageBox, _("Install these packages from the feed of your receiver?\n\n") +
			"\n".join(p.package for p in self.lacking), MessageBox.TYPE_YESNO)

	def updated(self, problem, error):
		# An old package list may still do, so this is only told if something stays missing.
		if problem or error:
			self.problems.append(_("Package list: ") + (problem or str(error)))
		self.install_next(0)

	def install_next(self, position):
		if position == len(self.wanted):
			return self.finished()
		part = self.wanted[position]
		if part.present():  # It came along with an earlier one.
			return self.install_next(position + 1)
		self["status"].setText(_("Installing %s, %d of %d") % (part.title, position + 1, len(self.wanted)))

		def done(problem, error):
			if problem or error:
				self.problems.append("%s: %s" % (part.title, problem or error))
			self.draw()
			self.install_next(position + 1)
		self.background(lambda: components.opkg("install", part.package), done)

	def finished(self):
		self.busy = False
		webp.look_again()
		self["status"].setText("")
		self.draw()
		added = [p for p in self.wanted if p not in self.lacking]
		debug.log("components installed: %s, still missing: %s%s" % (", ".join(p.title for p in added) or "none",
			", ".join(p.title for p in self.lacking) or "none", ". " + "; ".join(self.problems) if self.problems else ""))
		if self.lacking:
			self["status"].setText(_("Could not install: %s\n\n%s") % (", ".join(p.title for p in self.lacking), "\n".join(self.problems[:4])))
		if any(p.restart for p in added):
			def answered(answer):
				if answer:
					from Screens.Standby import TryQuitMainloop
					self.session.open(TryQuitMainloop, 3)  # Asks first if a recording is running.
			self.session.openWithCallback(answered, MessageBox,
				_("The new player can be used after a restart of the GUI. Restart now?"), MessageBox.TYPE_YESNO)


class PosterFolder(LocationBox):
	"""The folder chooser of Enigma2. There OK enters a folder and lands on "Parent directory", which would then be what green takes.
	Here green takes the folder that is open. The line at the bottom shows the folder of its own that the posters get inside it."""

	def __init__(self, session, folder):
		LocationBox.__init__(self, session, text=_("OK opens a folder, green chooses it. The posters get a folder of their own inside."), currDir=folder,
			inhibitDirs=["/bin", "/boot", "/dev", "/etc", "/lib", "/proc", "/sbin", "/sys", "/usr"])
		self.skinName = "LocationBox"

	def getPreferredFolder(self):
		chosen, inside = LocationBox.getPreferredFolder(self), self["filelist"].current_directory
		if inside and (not chosen or inside.startswith(chosen)):
			return inside
		return chosen

	def updateTarget(self):
		LocationBox.updateTarget(self)
		folder = self.getPreferredFolder()
		if folder:
			self["target"].setText(images.inside(folder))


class Entry:
	"""One line of the settings: a value to change, something to open, or both."""

	def __init__(self, title, about="", option=None, choices=(), action=None, state=""):
		self.title, self.about, self.option, self.choices, self.action = title, about, option, list(choices), action
		self.state = state if option is None else dict(self.choices).get(option.value, "")


class Settings(Cards):
	"""Headings with their settings below. Where there are several of a kind they are a page of their own, made by the same class.
	A change is saved at once, and everything opens on top, so that Exit always goes back by one level.
	Closes with "again" if the home page has to be made anew."""

	COUNT, STEP, HEIGHT = 13, 64, 56
	TEXT, NOTE, PICTURE = (6, 44, 30), (8, 40, 26), "slim"
	KEYS, HEADS, notes = 2, True, {}

	def __init__(self, session, home, page="main", title="", at=None):
		Cards.__init__(self, session, "CocoStremioSettings", title or _("CocoStremio settings    ") + VERSION)
		self.home, self.page, self.colours = home, page, skin.current
		self.place_before = settings.options.cache_place.value
		self.add_keys(_("Back") if title else _("Close"), _("Change"))
		self["actions"] = ActionMap(ACTIONS, repeating(dict(self.moves(), ok=self.press, green=self.press, cancel=self.leave, red=self.leave,
			menu=self.leave, left=lambda: self.turn(-1), right=lambda: self.turn(1))), -1)
		self.read()
		self.at = self.order.index(at) if at else next(n for n, key in enumerate(self.order) if key not in self.heads)
		self.onExecBegin.append(self.returned)  # Whatever was open on top may have changed something.

	def read(self):
		"""Take the values as they are now."""
		lines = getattr(self, "page_" + self.page)()
		self.entries = {key: entry for key, entry in lines if isinstance(entry, Entry)}
		self.heads = {key: entry for key, entry in lines if not isinstance(entry, Entry)}
		self.order = [key for key, _entry in lines]
		self.notes = {key: entry.state + ("   >" if entry.action and not entry.option else "") for key, entry in self.entries.items()}

	@staticmethod
	def setting(title, option, about=""):
		return Entry(title, about, option, settings.choices_of(option))

	def sub(self, page, title, state, about=""):
		return Entry(title, about, state=state, action=lambda: self.session.openWithCallback(self.returned, Settings, self.home, page, title))

	def open_look(self, at=None):
		def closed(wanted=None):
			if wanted:
				self.open_look(wanted)
			elif self.colours != skin.current:
				self.close("look")
		self.session.openWithCallback(closed, Settings, self.home, "look", _("Appearance"), at)

	# --- the pages: (key, entry), or (key, text) for a heading ---

	def page_main(self):
		options, setting = settings.options, self.setting
		lacking = len(components.missing())
		signed = lambda ready: _("Connected") if ready else _("Not connected")
		places = dict(images.places(options.cache_place.value))
		return [
			("#home", _("Home page")),
			("rows", Entry(_("Rows of the home page"), _("Changes only this receiver, nothing in Nuvio."), state=_("Order, hide, remove"), action=self.home.open_rows)),
			("size", Entry(_("Poster size"), state=dict(settings.choices_of(options.poster_size)).get(options.poster_size.value, ""),
				action=lambda: self.session.openWithCallback(self.returned, PosterSize))),
			("cache", self.sub("cache", _("Poster cache"), places[options.cache_place.value] if options.cache.value else _("Off"))),
			("look", Entry(_("Appearance"), _("Background, highlight colour, gliding frame"), state=dict(settings.choices_of(options.background)).get(options.background.value, ""), action=self.open_look)),
			("#search", _("Search and streams")),
			("search", Entry(_("Search add-ons"), _("What the green button of the search asks."), state=_("Order, on and off"), action=lambda: self.session.open(SearchRows))),
			("order", setting(_("Sort streams"), options.stream_order)),
			("limit", setting(_("Picture quality of streams"), options.stream_limit, _("\"All\" includes 4K. A limit hides the streams above it, for a slow connection."))),
			("#playback", _("Playback")),
			("player", setting(_("Player"), options.player, _("If a video does not start, or starts at the wrong place, try another player."))),
			("next", setting(_("The next episode"), options.next_episode)),
			("intro", setting(_("Skip intro, recap and credits"), options.skip_intro, _("The times come from introdb.app, which is told the IMDb number of what you play."))),
			("finished", setting(_("Counts as watched after"), options.finished)),
			("sound", self.sub("sound", _("Audio and subtitles"), _("Language, size, colour, position"))),
			("skip", self.sub("skip", _("Skip keys"), _("Steps of the number and arrow keys"))),
			("#accounts", _("Accounts and sync")),
			("nuvio", Entry(_("Nuvio account"), state=signed(settings.account.signed_in), action=self.home.open_account)),
			("simkl", Entry(_("Simkl account"), state=signed(settings.simkl_account.ready), action=self.home.open_simkl)),
			("share", setting(_("Share progress and my list with Nuvio"), options.nuvio_progress)),
			("#general", _("General")),
			("language", setting(_("Language") + ("" if lang.current == "en" else " / Language"), options.language, _("A new language is used as soon as you close the settings."))),
			("components", Entry(_("Components"), _("Packages of the receiver that CocoStremio can use."), state=_("%d not installed") % lacking if lacking else _("All installed"),
				action=lambda: self.session.open(Components))),
			("mainmenu", setting(_("Show in the main menu (key Menu)"), options.mainmenu)),
			("verify", setting(_("Check server certificates"), options.verify)),
			("debug", setting(_("Debug page (port 8097, /debug)"), options.debug, _("Shows recent events to anyone on your home network. It hides full addresses.")))]

	def page_look(self):
		options, setting = settings.options, self.setting
		return [
			("background", setting(_("Background"), options.background, _("Black switches the points of an OLED screen off completely."))),
			("own", Entry(_("Own background colour"), _("Choose from a palette or enter a hex code."), state="#" + options.own_background.value, action=self.pick_colour)),
			("accent", setting(_("Highlight colour"), options.accent, _("For the frame, the chosen line and headings."))),
			("glide", setting(_("Gliding frame"), options.glide, _("The frame moves smoothly to the next poster. While a key is held down it jumps.")))]

	def page_cache(self):
		options = settings.options
		return [
			("cache", self.setting(_("Keep downloaded posters"), options.cache, _("Without this each poster is downloaded every time."))),
			("place", Entry(_("Where posters are kept"), _("OK chooses any folder. Left and right go through the usual places."),
				options.cache_place, images.places(options.cache_place.value), self.browse)),
			("space", self.setting(_("Space for posters"), options.cache_size, _("The oldest are removed when it is full. 100 MB are about 3000 posters. At least 200 MB of the disk always stay free."))
				if options.cache_place.value != "memory" else Entry(_("Space for posters"), _("In memory the size depends on the receiver. Another place can have more."), state="%d MB" % (images.MAX_FILES // images.MB)))]

	def page_sound(self):
		options, setting = settings.options, self.setting
		about = _("Size, colour and position are for subtitles from add-ons.")
		return [
			("audio", setting(_("Audio language"), options.audio)), ("subtitles", setting(_("Subtitle language"), options.subtitles)),
			("sub_size", setting(_("Subtitle size"), options.sub_size, about)), ("sub_color", setting(_("Subtitle colour"), options.sub_color, about)),
			("sub_place", setting(_("Subtitle position"), options.sub_place, about))]

	def page_skip(self):
		about = _("\"Same as in Enigma2\" uses the skip times from the settings of your receiver.")
		return [(name, self.setting(_(name), option, about if number < 3 else "")) for number, (name, option) in enumerate(settings.SKIPS)]

	# --- drawing and changing ---

	def card(self, key, position):
		return self.entries[key].title, False, ()

	def draw(self):
		self.draw_cards(self.order)
		entry = self.entries[self.order[self.at]]
		self["count"].setText("")
		self["how"].setText(entry.about)
		self["key_green"].setText(_("Change") if entry.option else _("Open") if entry.action else "")

	def put(self, entry, value):
		entry.option.value = value
		entry.option.save()
		if self.page != "look" or not self.recolour():
			self.read()
			self.draw()

	def recolour(self):
		settings.use_theme()
		if self.colours == skin.current:
			return False
		images.new_background()
		_check.clear()
		self.close(self.order[self.at])  # This page is made anew, a screen cannot change its colours.
		return True

	def pick_colour(self):
		def chosen(color=None):
			if color:
				settings.options.own_background.value, settings.options.background.value = color, "own"
				settings.options.own_background.save()
				settings.options.background.save()
				if not self.recolour():
					self.returned()
		self.session.openWithCallback(chosen, Colours, skin.INK[3:])

	def turn(self, delta):
		"""Left and right go through the values."""
		entry = self.entries[self.order[self.at]]
		if entry.option:
			values = [value for value, _title in entry.choices]
			at = values.index(entry.option.value) if entry.option.value in values else 0
			self.put(entry, values[(at + delta) % len(values)])

	def press(self):
		entry = self.entries[self.order[self.at]]
		if entry.action:
			return entry.action()
		if not entry.option:
			return None
		if len(entry.choices) == 2:
			return self.turn(1)
		values = [value for value, _title in entry.choices]
		self.session.openWithCallback(lambda choice=None: choice and self.put(entry, choice[1]), ChoiceBox, title=entry.title,
			list=[(title, value) for value, title in entry.choices], selection=values.index(entry.option.value) if entry.option.value in values else 0)

	def browse(self):
		"""Choose any folder with the chooser of Enigma2."""
		def chosen(folder=None):
			if not folder:
				return
			real = images.try_folder(folder)
			if not real:
				return self.session.open(MessageBox, _("Nothing can be saved in %s.") % folder, MessageBox.TYPE_ERROR)
			self.put(self.entries["place"], real)
		place = settings.options.cache_place.value
		start = {"memory": "/media", "flash": images.FLASH}.get(place, place)
		if not os.path.isdir(start):
			start = "/media"
		self.session.openWithCallback(chosen, PosterFolder, start.rstrip("/") + "/")

	def returned(self, wanted=None):
		if wanted:
			return self.leave(wanted)
		self.read()
		self.draw()

	def leave(self, wanted=None):
		if self.page == "cache":
			before = self.place_before
			tasks.chores.run(lambda: images.changed(before), lambda *_: None)
			tasks.chores.run(images.prune, lambda *_: None)
		from Components.config import configfile
		configfile.save()
		self.close("again" if settings.apply() else wanted)
