"""Download, cache and decode artwork."""
import hashlib
import json
import os
import re
import select
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict

from enigma import ePicLoad, eTimer

from . import core, debug, settings, skin, tasks, webp
from .lang import _

MB = 1024 * 1024


def _spare(lines):
	"""Bytes for decoded pictures: an eighth of what a receiver has above 256 MB, from the text of /proc/meminfo."""
	total = 0
	for line in lines:
		if line.startswith("MemTotal:"):
			total = int(line.split()[1]) * 1024
	return int(max(5.5 * MB, min(64 * MB, (total - 256 * MB) / 8)))


def _measured():
	try:
		with open("/proc/meminfo") as handle:
			return _spare(handle)
	except (OSError, ValueError, IndexError):
		return _spare(())


# A poster takes 0.2 MB on a screen of 1920x1080. All is freed when a film starts and half an hour after CocoStremio was closed.
MAX_DECODED = _measured()
MAX_FILES = max(4 * MB, MAX_DECODED // 2)  # In /tmp, which is memory on a receiver.
SPARE = 200 * MB  # Always left free on flash, a disk or a share.
MEMORY, FLASH, MOUNTS = "/tmp", "/home/root", "/proc/mounts"
NAME = "cocostremio-cache"
OURS = re.compile(r"[0-9a-f]{40}")  # Names of our pictures. Nothing else is ever removed.
ROOMY = 16 * MB  # From this on there is memory for posters that are not visible yet.
MAX_KEPT = MB  # A backdrop is larger than this and is not kept.
_decoded = OrderedDict()
_stale = set()  # Decoded on another background colour, which shows beside a picture of another shape.
_written = [0]


IDLE = 30 * 60 * 1000  # Milliseconds.
_idle = eTimer()


def opened():
	_idle.stop()


def release():
	"""CocoStremio is closing. The pictures stay for a while, so that opening it again shows them at once."""
	_idle.start(IDLE, True)
	_asked.clear()
	_usable.clear()  # A disk may be back the next time.


def free_posters():
	_decoded.clear()
	_stale.clear()


def new_background():
	"""All stay on the screen, and each is decoded again quietly when it is shown the next time."""
	_stale.update(_decoded)


_idle.callback.append(free_posters)


def _keep(key, pixmap):
	size = key[1] * key[2] * 4
	if size > MAX_KEPT:
		return
	_decoded[key] = pixmap
	_stale.discard(key)
	while sum(k[1] * k[2] * 4 for k in _decoded) > MAX_DECODED:
		_decoded.popitem(last=False)


def mounted():
	"""Disks and shares that can be written. Only reads a list, so a share that is gone cannot block here."""
	found = []
	try:
		with open(MOUNTS, encoding="utf-8", errors="replace") as handle:
			for line in handle:
				device, folder, kind, flags = line.split()[:4]
				if folder.startswith("/media/") and "rw" in flags.split(",") and kind not in ("tmpfs", "autofs", "devtmpfs"):
					found.append(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), folder))
	except (OSError, ValueError):
		pass
	return found


def inside(folder):
	"""The folder of its own that the pictures get in a folder, so that they never lie between other files."""
	folder = folder.rstrip("/")
	return folder if os.path.basename(folder) == NAME else folder + "/" + NAME


def places(chosen):
	"""Where pictures can be kept, as (value, title). Any other folder can be chosen too."""
	found = [("memory", _("Memory, until the restart")), ("flash", _("Internal flash"))] + [(folder, inside(folder)) for folder in mounted()]
	if chosen not in dict(found):
		found.append((chosen, inside(chosen) if _folder(chosen) else _("%s (not connected)") % chosen))
	return found


def try_folder(folder):
	"""The real path of a folder that somebody chose, or None if nothing can be written there."""
	folder = os.path.realpath(folder)
	if os.path.basename(folder) == NAME:  # Somebody chose the folder of the posters itself.
		folder = os.path.dirname(folder)
	try:
		with tempfile.TemporaryFile(dir=folder) as handle:
			handle.write(b"test")
	except OSError:
		return None
	return folder if _folder(folder) else None


_usable = {}  # Whether a place could be written, so that it is tried only once.


def _folder(place):
	"""The folder at a place, or None. A disk that is missing must not fill the flash under its mount point."""
	base = {"memory": MEMORY, "flash": FLASH}.get(place)
	if not base and place.startswith("/media/"):
		base = place if any(place == m or place.startswith(m + "/") for m in mounted()) else None
	elif not base:
		base = place if os.path.isdir(place) else None
	return base and inside(base)


def _cache_folder():
	place = settings.options.cache_place.value
	folder = _folder(place)
	if folder and place != "memory":
		if place not in _usable:
			try:
				os.makedirs(folder, exist_ok=True)
				with tempfile.TemporaryFile(dir=folder) as handle:
					handle.write(b"test")
				_usable[place] = True
			except OSError as err:
				_usable[place] = False
				debug.log("pictures are kept in memory, %s cannot be written: %s" % (place, err.strerror))
		if _usable[place]:
			return folder
	folder = _folder("memory")
	os.makedirs(folder, exist_ok=True)
	return folder


def _limit(folder):
	memory = tuple(p + "/" for p in (MEMORY, os.path.realpath(MEMORY), "/dev", "/run", "/var/volatile"))
	return MAX_FILES if folder.startswith(memory) else int(settings.options.cache_size.value) * MB


def _empty(folder):
	"""Remove the pictures, and the folder if nothing else is in it."""
	try:
		names = os.listdir(folder)
	except OSError:
		return
	for name in names:
		if OURS.match(name):
			_discard(os.path.join(folder, name), True)  # A share can still list a file that is gone.
	try:
		os.rmdir(folder)
	except OSError:
		pass


def changed(place):
	"""The settings of the cache changed. What was kept at the place before is not needed any more. For a background thread."""
	_usable.clear()
	_asked.clear()
	if not settings.options.cache.value or place != settings.options.cache_place.value:
		folder = _folder(place)
		if folder:
			_empty(folder)


_batch = [0]
_opened = {"time": 0, "left": 0}


def measure():
	"""Log once how long the first screen takes."""
	_opened.update(time=time.monotonic(), left=0)


def _count(change):
	if _opened["time"]:
		_opened["left"] += change
		if change < 0 and _opened["left"] == 0:
			debug.log("first screen complete after %.1f s" % (time.monotonic() - _opened["time"]))
			_opened["time"] = 0


def new_batch():
	"""The screen changed: what it shows now comes before everything asked for earlier."""
	_batch[0] -= 1


LARGE = 60 * 1024  # Bytes. Larger covers are made small once, and only the small one is kept.
_helper = [None]
_helper_lock = threading.Lock()


def _shrink(source, target, width, height):
	"""Let the helper process make a small copy. Returns False if the original has to do."""
	job = (json.dumps([source, target, width, height]) + "\n").encode("utf-8")
	with _helper_lock:
		for _attempt in range(2):
			helper = _helper[0]
			fresh = not helper or helper.poll() is not None
			if fresh:
				if helper:
					helper.stdin.close()
					helper.stdout.close()
				try:
					# Not sys.executable: inside the receiver GUI that can be the GUI itself.
					helper = _helper[0] = subprocess.Popen(["python3", "-S", "-E", "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "shrink.py")],
						stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
				except OSError:
					_helper[0] = None
					return False
			try:
				helper.stdin.write(job)
				ready = select.select([helper.stdout], [], [], 10)[0]
				answer = helper.stdout.readline() if ready else b""
			except OSError:
				answer = b""
			if answer:
				return answer == b"ok\n"
			# It broke on this picture, or it had just ended because it was idle.
			helper.kill()
			helper.wait()
			if fresh:
				return False
	return False


def _ready(url, width, height):
	"""Return the path of the picture in the cache, small if that saves something."""
	path = _path(url)
	small = "%s-%dx%d" % (path, width, height)
	if os.path.exists(small):
		return small
	_download(url)
	# The backdrop of a title is shown large and only once.
	if width < 600 and os.path.getsize(path) > LARGE:
		if _shrink(path, small, width, height):
			try:
				os.remove(path)
			except OSError:
				pass
			return small
	return path


def _once(url, width, height):
	"""Without the cache: a file that is removed as soon as the picture is decoded."""
	data = core.fetch_kept(url, limit=3 * MB)
	handle, path = tempfile.mkstemp("", "cocostremio-", MEMORY)
	with os.fdopen(handle, "wb") as out:
		out.write(data)
	if width < 600 and len(data) > LARGE:
		small = path + "-small"
		if _shrink(path, small, width, height):
			_discard(path, True)
			return small
	return path


def _readable(url, width, height):
	"""Return (path, temporary) of a file the picture decoder can read."""
	keep = settings.options.cache.value
	path = _ready(url, width, height) if keep else _once(url, width, height)
	with open(path, "rb") as handle:
		data = handle.read(12)
		if not webp.is_webp(data):
			# A large backdrop would push many posters out of the cache.
			return path, not keep or (width >= 600 and os.path.getsize(path) > 5 * LARGE)
		data += handle.read()
	if not keep:
		_discard(path, True)
	bitmap = webp.to_bmp(data, width, height)
	if not bitmap:
		raise ValueError("WebP picture, " + ("broken" if webp.available() else "the libwebp package is not installed"))
	# Always in memory, also if the pictures are kept elsewhere.
	handle, temporary = tempfile.mkstemp(".bmp", "cocostremio-", MEMORY)
	with os.fdopen(handle, "wb") as out:
		out.write(bitmap)
	return temporary, True


def _discard(path, temporary):
	if temporary:
		try:
			os.remove(path)
		except OSError:
			pass


def _path(url):
	return os.path.join(_cache_folder(), hashlib.sha1(url.encode("utf-8")).hexdigest())


def _download(url):
	path = _path(url)
	if not os.path.exists(path):
		data = core.fetch_kept(url, limit=3 * MB)
		# Writing to a temporary name keeps half-written files out of the decoder.
		temporary = "%s.%d" % (path, id(data))
		with open(temporary, "wb") as handle:
			handle.write(data)
		os.replace(temporary, path)
		_written[0] += len(data)
		if _written[0] > _limit(os.path.dirname(path)) // 6:
			_written[0] = 0
			tasks.chores.run(prune, lambda *_: None)
	return path


_asked = OrderedDict()


def prefetch(metas, width, height):
	"""Put posters that are about to be needed into the disk cache."""
	if not settings.options.cache.value:
		return
	for meta in metas:
		url = core.image_url(meta.get("poster"), width)
		if (url, width, height) in _asked or not url.startswith(("http://", "https://")):
			continue
		_asked[(url, width, height)] = True
		while len(_asked) > 500:
			_asked.popitem(last=False)
		# Order 1 is after everything that is visible.
		tasks.pictures.run(lambda url=url: _ready(url, width, height), lambda *_: None, order=1)


_tidy = [False]


def tidy():
	"""Once is enough while the receiver runs, after that the downloads are counted."""
	if not _tidy[0]:
		_tidy[0] = True
		prune()


def prune():
	"""Remove the oldest pictures if there are too many. For a background thread."""
	if not settings.options.cache.value:
		return
	folder = _cache_folder()
	files, limit = [], _limit(folder)
	for name in os.listdir(folder):
		if not OURS.match(name):
			continue
		try:
			info = os.stat(os.path.join(folder, name))
			files.append((info.st_mtime, info.st_size, os.path.join(folder, name)))
		except OSError:
			continue
	total = sum(f[1] for f in files)
	if limit != MAX_FILES:
		try:
			disk = os.statvfs(folder)
			limit = min(limit, max(0, total + disk.f_bavail * disk.f_frsize - SPARE))
		except OSError:
			pass
	for _, size, path in sorted(files):
		if total <= limit * 5 // 6:
			break
		try:
			os.remove(path)
			total -= size
		except OSError:
			pass


class Images:
	"""One decoder for a screen. Pictures are decoded one at a time."""

	def __init__(self):
		self.loader = ePicLoad()
		self.loader.PictureData.get().append(self._decoded)
		self.waiting = []
		self.current = None
		self.closed = False
		self.soon = set()  # Pictures that may be needed next, and those of them that are on their way.
		self.coming = set()

	def close(self):
		self.closed = True
		for job in self.waiting:
			_discard(*job[1])
		self.waiting = []
		try:
			self.loader.PictureData.get().remove(self._decoded)
		except ValueError:
			pass

	def ahead(self, groups):
		"""Get posters ready that are not visible yet, the most likely first. groups: [(metas, (width, height))].

		With little memory they would push out the visible ones, then they are only downloaded."""
		if MAX_DECODED < ROOMY:
			for metas, size in groups:
				prefetch(metas, *size)
			return
		keys = [(core.image_url(meta.get("poster"), size[0]),) + tuple(size) for metas, size in groups for meta in metas]
		self.soon = set(keys)  # What was asked for earlier and is not in it any more is skipped.
		for key in dict.fromkeys(keys):
			if key not in _decoded and key not in self.coming and key[0].startswith(("http://", "https://")):
				self.coming.add(key)
				self._prepare(key)

	def _prepare(self, key):
		def wanted():
			return not self.closed and key in self.soon and key not in _decoded

		def downloaded(found, error):
			if error or not found[0] or not wanted():
				self.coming.discard(key)
				if not error:
					_discard(*found)
				return
			self.waiting.append((key, found, wanted, None))
			self._next()
		# Order 1 is after everything that is visible.
		tasks.pictures.run(lambda: _readable(*key) if wanted() else (None, False), downloaded, order=1)

	def request(self, url, width, height, wanted, show):
		url = core.image_url(url, width)
		if not url.startswith(("http://", "https://")):
			return
		key = (url, width, height)
		if key in _decoded:
			_decoded.move_to_end(key)
			show(_decoded[key])
			if key not in _stale:
				return True
		there = key in _decoded

		def still_wanted():
			return not self.closed and wanted()

		_count(1)

		def downloaded(found, error):
			if error:
				debug.log("picture failed: %s (%s)" % (error, url))
				_count(-1)
			elif still_wanted():
				self.waiting.append((key, found, still_wanted, show))
				self._next()
			else:
				_discard(*found)
				_count(-1)
		# No "wanted" for the delivery, a temporary file has to be removed in any case.
		tasks.pictures.run(lambda: _readable(url, width, height) if still_wanted() else (None, False), downloaded, order=_batch[0])
		return there

	def _next(self):
		while self.current is None and self.waiting and not self.closed:
			# Visible ones first. Those that are only prepared have nothing to show them.
			job = self.waiting.pop(next((n for n, j in enumerate(self.waiting) if j[3]), 0))
			(_, width, height), found, wanted, show = job
			if not wanted():
				_discard(*found)
				self._finished(job)
				continue
			if job[0] in _decoded and job[0] not in _stale:  # It was prepared in the meantime.
				_discard(*found)
				show(_decoded[job[0]])
				self._finished(job)
				continue
			self.current = job
			self.loader.setPara((width, height, 1, 1, 0, 1, skin.INK))
			if self.loader.startDecode(found[0]) != 0:
				debug.log("picture failed: the decoder refused it (%s)" % job[0][0])
				_discard(*found)
				self.current = None
				self._finished(job)

	def _finished(self, job):
		if job[3]:
			_count(-1)
		else:
			self.coming.discard(job[0])

	def _decoded(self, info=None):
		job, self.current = self.current, None
		if not job:
			return
		pixmap = None if self.closed else self.loader.getData()
		_discard(*job[1])
		if self.closed:
			return
		key, _found, wanted, show = job
		if not pixmap:
			debug.log("picture failed: could not be decoded (%s)" % key[0])
		if pixmap:
			_keep(key, pixmap)
			if show and wanted():
				show(pixmap)
		self._finished(job)
		self._next()
