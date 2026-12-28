"""A minimal stand-in for Enigma2: enough to run the screens and draw them with Pillow."""
import os, queue, re, sys, types
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

WIDTH = int(os.environ.get("FAKE_WIDTH", 1920)); HEIGHT = WIDTH * 9 // 16
calls = queue.Queue()
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

def module(name, **items):
	parts = name.split(".")
	for i in range(1, len(parts) + 1):
		n = ".".join(parts[:i])
		if n not in sys.modules:
			sys.modules[n] = types.ModuleType(n); sys.modules[n].__path__ = []
			if i > 1: setattr(sys.modules[".".join(parts[:i-1])], parts[i-1], sys.modules[n])
	for k, v in items.items(): setattr(sys.modules[name], k, v)

FONTS = {}
class Signal(list):
	def get(self): return self
class ePoint:
	def __init__(self, x, y): self.x, self.y = x, y
class eTimer:
	all = []
	def __init__(self): self.callback = []; self.active = False; eTimer.all.append(self)
	def start(self, ms, once=False): self.active, self.once = True, once
	def stop(self): self.active = False
	def fire(self):
		if self.active:
			if self.once: self.active = False
			for c in list(self.callback): c()
class ePicLoad:
	def __init__(self): self.PictureData = Signal(); self.busy = False
	def setPara(self, p): self.p = p
	def startDecode(self, path):
		assert not self.busy; self.busy = True; self.path = path
		def ready():
			self.busy = False
			for c in list(self.PictureData): c("")
		calls.put((ready, ())); return 0
	def getData(self):
		try:
			im = Image.open(self.path)
			if im.format == "WEBP": return None  # Like OpenPLi.
			im = im.convert("RGB")
		except Exception: return None
		im.thumbnail((self.p[0], self.p[1])); return im
class Ref:
	def __init__(self, kind, flags, path): self.kind, self.path = kind, path
	def setName(self, n): self.name = n
class Desk:
	def size(self): return self
	def width(self): return WIDTH
class Events:
	evStart, evEnd, evEOF, evTuneFailed, evUpdatedInfo, evUser = 0, 1, 2, 3, 4, 100
class Info:
	sUser, sVideoWidth, sVideoHeight, sFrameRate = 100, 1, 2, 3
module("enigma", addFont=lambda path, name, scale, replacement: FONTS.__setitem__(name, path), ePoint=ePoint, eSize=ePoint, eTimer=eTimer, ePicLoad=ePicLoad, eServiceReference=Ref, iPlayableService=Events, iServiceInformation=Info, getDesktop=lambda n: Desk())

class Instance:
	def __init__(self, w): self.w = w
	def move(self, p): self.w.pos = (p.x, p.y)
	def resize(self, p): self.w.size = (p.x, p.y)
	def setPixmap(self, p): self.w.pixmap = p
class Widget:
	def __init__(self): self.visible = True; self.instance = None; self.pixmap = None; self.pos = self.size = None; self.attrs = {}
	def show(self): self.visible = True
	def hide(self): self.visible = False
class Label(Widget):
	def __init__(self, t=""): Widget.__init__(self); self.text = t
	def setText(self, t): assert isinstance(t, str), t; self.text = t
class Pixmap(Widget): pass
class ProgressBar(Widget):
	value = 0
	def setValue(self, v): assert isinstance(v, int); self.value = v
class MenuList(Widget):
	def __init__(self, l): Widget.__init__(self); self.list = l; self.i = 0; self.onSelectionChanged = []
	def setList(self, l): self.list = l; self.i = min(self.i, max(0, len(l) - 1)); self._c()
	def _c(self):
		for c in self.onSelectionChanged: c()
	def getCurrent(self): return self.list[self.i] if self.list else None
	def getSelectionIndex(self): return self.i
	def invalidateCurrent(self): pass
	def moveToIndex(self, i): self.i = i; self._c()
	def up(self): self.i = max(0, self.i - 1); self._c()
	def down(self): self.i = min(len(self.list) - 1, self.i + 1); self._c()
	pageUp, pageDown = up, down
class ActionMap(Widget):
	def __init__(self, contexts, actions, prio=0): Widget.__init__(self); self.actions = actions

class Screen(dict):
	def __init__(self, session): self.session = session; self.onLayoutFinish, self.onClose, self.onExecBegin = [], [], []
	def __hash__(self): return id(self)
	def __eq__(self, o): return self is o
	def close(self, *r): self.session._close(self, r)
class MessageBox(Screen):
	TYPE_INFO, TYPE_YESNO, TYPE_ERROR = 1, 0, 3
	skin = "<screen/>"
	def __init__(self, session, text, type=0, timeout=-1): Screen.__init__(self, session); self.text, self.timeout = text, timeout; print("   [message]", text)
class ChoiceBox(Screen):
	skin = "<screen/>"
	def __init__(self, session, title="", list=None, selection=0): Screen.__init__(self, session); self.title, self.list = title, list
class VirtualKeyBoard(Screen):
	skin = "<screen/>"
	def __init__(self, session, title="", text=""): Screen.__init__(self, session)
class Folders:
	"""As in Enigma2: the parent directory comes first, and the cursor is there after a folder was entered."""
	def __init__(self, folder): self.changeDir(folder)
	def changeDir(self, folder):
		self.current_directory, self.at = folder, 0
		self.list = [os.path.dirname(folder.rstrip("/")).rstrip("/") + "/"] + [os.path.join(folder, n) + "/" for n in sorted(os.listdir(folder)) if os.path.isdir(os.path.join(folder, n))]
	def getSelection(self): return (self.list[self.at], True)
class LocationBox(Screen):
	skin = "<screen/>"
	def __init__(self, session, text="", filename="", currDir=None, bookmarks=None, userMode=False, windowTitle="", minFree=None, autoAdd=False, editDir=False, inhibitDirs=[], inhibitMounts=[]):
		Screen.__init__(self, session); self.currDir, self.currList = currDir, "filelist"
		self["filelist"], self["target"] = Folders(currDir if os.path.isdir(currDir) else "/"), Label("")
		self["actions"] = ActionMap([], {"ok": self.ok, "green": self.select, "red": lambda: self.close(None), "cancel": lambda: self.close(None), "down": self.down})
		self.onLayoutFinish.append(self.updateTarget)
	def down(self): self["filelist"].at = min(self["filelist"].at + 1, len(self["filelist"].list) - 1); self.updateTarget()
	def ok(self): self["filelist"].changeDir(self["filelist"].getSelection()[0]); self.updateTarget()
	def getPreferredFolder(self): return self["filelist"].getSelection()[0]
	def updateTarget(self): self["target"].setText(self.getPreferredFolder())
	def select(self): self.close(self.getPreferredFolder())
class Mixin:
	def __init__(self, *a, **k): pass
class AudioMixin:
	def __init__(self): self["AudioSelectionAction"] = ActionMap([], {"audioSelection": self.audioSelection})
	def audioSelection(self): AudioMixin.opened = True
class Tracker:
	def __init__(self, screen, eventmap): screen.eventmap = eventmap
class ConfigListScreen:
	def __init__(self, l, session=None): self["config"] = MenuList(l)

class Seek:
	pos, dur, seeks = 0, 0, []
	def getLength(self): return [0, Seek.dur * 90000]
	def getPlayPosition(self): return [0, int(Seek.pos * 90000)]
	def seekTo(self, p): Seek.pos = p / 90000; Seek.seeks.append(Seek.pos)
class Pausable:
	def pause(self): Service.paused = True
	def unpause(self): Service.paused = False
class Service:
	def info(self): return self
	def getInfo(self, n): return {1: 3840, 2: 2160, 3: 23976}.get(n, 640)
	def getInfoString(self, n): return "missing plugin https://h/SECRETKEY/x.mkv"
	def seek(self): return Seek()
	paused = False
	audio, chosen = ["eng"], 0  # Languages, the second of a pair is the description.
	def audioTracks(self): return self
	def getNumberOfTracks(self): return len(Service.audio)
	def getCurrentTrack(self): return Service.chosen
	def selectTrack(self, i): Service.chosen = i
	def getTrackInfo(self, i):
		name, _bar, about = Service.audio[i].partition("|"); return type("T", (), {"getLanguage": lambda s: name, "getDescription": lambda s: about})()
	def pause(self): return Pausable()
class Nav:
	played = []
	class Channel(str):
		def getPath(self): return self if self.startswith("/") else ""
	current = Channel("TV")
	def getCurrentlyPlayingServiceReference(self): return Nav.current
	def getCurrentService(self): return Service() if Nav.current else None
	def stopService(self): Nav.current = None
	def playService(self, r): Nav.played.append(r); Nav.current = r

class Session:
	def __init__(self): self.stack = []; self.nav = Nav()
	def open(self, cls, *a, **k): return self.openWithCallback(None, cls, *a, **k)
	def openWithCallback(self, cb, cls, *a, **k):
		s = cls(self, *a, **k); s.cb = cb; root = ET.fromstring(s.skin)
		if root.get("name"):
			s.root = root
			used = {w.get("name") for w in root.findall("widget")}
			assert used <= set(s), used - set(s)
			missing = {n for n, w in s.items() if not isinstance(w, ActionMap)} - used
			assert not missing, ("no skin entry", missing)
			for w in root.findall("widget"): s[w.get("name")].attrs = w.attrib
		for w in s.values(): w.instance = Instance(w)
		self.stack.append(s)
		for f in s.onLayoutFinish + s.onExecBegin: f()
		return s
	def _close(self, s, r):
		assert self.stack[-1] is s, "closed while not on top"
		self.stack.pop()
		for f in s.onClose: f()
		for f in self.stack[-1].onExecBegin if self.stack else (): f()
		if s.cb: s.cb(*r)
	@property
	def top(self): return self.stack[-1]
	def press(self, key):
		for w in list(self.top.values()):
			if isinstance(w, ActionMap) and key in w.actions: return w.actions[key]()
		raise AssertionError("no action " + key)

def pump(seconds=1.0):
	"""Deliver results until nothing is running any more, or the time is up."""
	import time
	end = time.time() + seconds; quiet = time.time()
	while time.time() < end and time.time() - quiet < 0.4:
		try: f, a = calls.get(timeout=0.05)
		except queue.Empty:
			if busy(): quiet = time.time()
			continue
		f(*a); quiet = time.time()

running = []
def busy():
	return bool(running) or any(p.queue.qsize() for p in pools)
pools = []
def watch(*found):
	for pool in found:
		pools.append(pool)
		def run(work, done, wanted=None, order=0, original=pool.run):
			def counted():
				running.append(1)
				try: return work()
				finally: running.pop()
			original(counted, done, wanted, order)
		pool.run = run

def color(c): return tuple(int(c[i:i+2], 16) for i in (3, 5, 7))
def pair(v): return [int(n) for n in v.split(",")]
CODE = re.compile(r"\\c([0-9a-fA-F]{8})")
def plain(t): return CODE.sub("", t)
def enigma_text(im, px, py, t, f, col, back):
	"""Like eTextPara: 16 steps, always blended with the background colour, also where a shape lies on another."""
	parts = CODE.split(t); px = int(px); pix = im.load()
	for k in range(0, len(parts), 2):
		if k and parts[k]: col = color("#" + parts[k-1])
		for ch in parts[k]:
			mask, (ox, oy) = f.getmask2(ch, "L", anchor="la"); w, h = mask.size
			for j in range(h):
				for i in range(w):
					b = mask.getpixel((i, j)) >> 4; a, c = px + ox + i, int(py) + oy + j
					if b and 0 <= a < im.width and 0 <= c < im.height: pix[a, c] = tuple(q + ((p - q) * b * 16 >> 8) for p, q in zip(col, back))
			px += round(f.getlength(ch))
def render(screen, path):
	im = Image.new("RGB", (WIDTH, HEIGHT), color(screen.root.get("backgroundColor"))); d = ImageDraw.Draw(im)
	for e in sorted(screen.root, key=lambda e: int(e.get("zPosition", 0))):
		w = screen.get(e.get("name")); (x, y), (cw, ch) = pair(e.get("position")), pair(e.get("size"))
		if w is None: d.rectangle((x, y, x+cw, y+ch), fill=color(e.get("backgroundColor"))); continue
		if not w.visible: continue
		if w.pos: x, y = w.pos
		if w.size: cw, ch = w.size
		if isinstance(w, Pixmap):
			if not w.pixmap and e.get("pixmap"): w.pixmap = Image.open(e.get("pixmap")); assert w.pixmap.size == (cw, ch) or "edge_" in e.get("pixmap"), (w.pixmap.size, cw, ch)
			if w.pixmap and e.get("alphatest") == "blend": part = w.pixmap.crop((0, 0, min(cw, w.pixmap.width), min(ch, w.pixmap.height))); im.paste(part, (x, y), part)
			elif w.pixmap: im.paste(w.pixmap, (x, y), w.pixmap if e.get("alphatest") == "blend" else None)
			continue
		if e.get("transparent") != "1": d.rectangle((x, y, x+cw-1, y+ch-1), fill=color(e.get("backgroundColor")))
		if isinstance(w, ProgressBar): d.rectangle((x, y, x+cw*w.value//100, y+ch), fill=color(e.get("foregroundColor"))); continue
		size = int(e.get("font").split(";")[1]); f = ImageFont.truetype(FONTS[e.get("font").split(";")[0]], int(size * .9), layout_engine=ImageFont.Layout.BASIC)
		def line(t, px, py, width, col):
			if "\\c" in t: assert d.textlength(plain(t), f) <= width; return enigma_text(im, px, py, t, f, col, im.getpixel((int(px), int(py))))
			while t and d.textlength(t, f) > width: t = t[:-1]
			d.text((px, py), t, font=f, fill=col)
		if isinstance(w, MenuList):
			h = int(e.get("itemHeight")); first = max(0, w.i - ch // h + 1)
			for n, row in enumerate(w.list[first:first + ch // h]):
				on = first + n == w.i
				if on: d.rectangle((x, y+n*h, x+cw, y+n*h+h), fill=color(e.get("backgroundColorSelected")))
				if len(row) > 1 and isinstance(row[1], Value): d.text((x + cw // 2, y+n*h+(h-size)//2), row[1].shown(), font=f, fill=color(e.get("foregroundColorSelected" if on else "foregroundColor")))
				line(row[0], x+8, y+n*h+(h-size)//2, cw-16, color(e.get("foregroundColorSelected" if on else "foregroundColor")))
			continue
		lines = []
		for part in w.text.split("\n"):
			cur = ""
			for word in part.split(" "):
				if cur and d.textlength(plain(cur + " " + word), f) > cw: lines.append(cur); cur = word
				else: cur = (cur + " " + word) if cur else word
			lines.append(cur)
		lh = int(size * 1.2); lines = lines[:max(1, ch // lh)]; total = lh * len(lines)
		oy = {"center": (ch - total) // 2, "bottom": ch - total}.get(e.get("valign"), 0)
		for n, t in enumerate(lines):
			ox = {"center": (cw - d.textlength(t, f)) / 2, "right": cw - d.textlength(t, f)}.get(e.get("halign"), 0)
			if "\\c" in t: enigma_text(im, x + ox, y + oy + n * lh, t, f, color(e.get("foregroundColor")), color(e.get("backgroundColor"))); continue
			d.text((x + ox, y + oy + n * lh), t, font=f, fill=color(e.get("foregroundColor")))
	im.save(path)

class Value:
	def __init__(self, default=None, choices=None, fixed_size=None): self.value, self.choices = default, choices
	def __setattr__(self, k, v):
		if k == "value" and "default" not in self.__dict__: self.__dict__["default"] = v
		self.__dict__[k] = v
	def setChoices(self, choices, default=None): self.choices = choices
	def shown(self): return str(dict(self.choices).get(self.value) if self.choices else {True: "yes", False: "no"}.get(self.value, self.value))
	def save(self): self.saved = self.value
	def cancel(self): self.value = self.__dict__.get("saved", self.__dict__.get("default"))
class Sub: pass
config = Sub(); config.plugins = Sub()
module("Components.config", config=config, configfile=Value(), ConfigSelection=Value, ConfigText=Value, ConfigYesNo=Value, ConfigSubsection=Sub, getConfigListEntry=lambda *a: a)
module("Components.ActionMap", ActionMap=ActionMap); module("Components.Label", Label=Label); module("Components.Pixmap", Pixmap=Pixmap)
module("Components.MenuList", MenuList=MenuList); module("Components.ProgressBar", ProgressBar=ProgressBar); module("Components.ConfigList", ConfigListScreen=ConfigListScreen)
module("Components.ServiceEventTracker", ServiceEventTracker=Tracker, InfoBarBase=type("InfoBarBase", (Mixin,), {}))
class TryQuitMainloop(Screen):
	skin = "<screen/>"
	def __init__(self, session, code): Screen.__init__(self, session); self.code = code
module("Tools"); module("Tools.LoadPixmap", LoadPixmap=lambda path: Image.open(path))
module("Screens.Standby", TryQuitMainloop=TryQuitMainloop)
module("Screens.Screen", Screen=Screen); module("Screens.MessageBox", MessageBox=MessageBox); module("Screens.ChoiceBox", ChoiceBox=ChoiceBox)
module("Screens.LocationBox", LocationBox=LocationBox); module("Screens.VirtualKeyBoard", VirtualKeyBoard=VirtualKeyBoard); module("Screens.HelpMenu", HelpableScreen=type("HelpableScreen", (Mixin,), {}))
module("Screens.InfoBarGenerics", InfoBarAudioSelection=AudioMixin, InfoBarSubtitleSupport=type("S", (Mixin,), {}))
module("twisted.internet.reactor", callFromThread=lambda f, *a: calls.put((f, a)))
