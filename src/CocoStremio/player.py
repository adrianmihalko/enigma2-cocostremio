from enigma import ePoint, eServiceReference, eTimer, iPlayableService, iServiceInformation

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.ProgressBar import ProgressBar
from Components.ServiceEventTracker import InfoBarBase, ServiceEventTracker
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.InfoBarGenerics import InfoBarAudioSelection, InfoBarSubtitleSupport
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from . import core, debug, images, settings, skin, tasks
from .lang import _

PTS = 90000
BAR = ("bar", "facts", "title", "time", "state", "progress", "hint", "icon_yellow", "hint_audio", "icon_blue", "hint_subtitles")
SEGMENTS = {"intro": "Skip the intro", "recap": "Skip the recap", "outro": "Skip the credits"}


class CocoStremioPlayer(Screen, HelpableScreen, InfoBarBase, InfoBarAudioSelection, InfoBarSubtitleSupport):
	"""Plays one stream. Closes with "finished", "stopped" or "failed" and a reason."""

	# The audio and subtitle menus of the image use these.
	SEEK_STATE_PLAY, SEEK_STATE_PAUSE = "play", "pause"

	def setSeekState(self, state):
		if self.paused != (state == self.SEEK_STATE_PAUSE):
			self.toggle_pause()

	def runPlugin(self, plugin):
		plugin(session=self.session, servicelist=None)

	def __init__(self, session, url, title, meta, video_id, stream, start=0, share=0):
		size = int(settings.options.sub_size.value)
		self.subtitle_height = size * 6  # Room for five lines.
		self.skin = skin.screen("CocoStremioPlayer", "".join((
			skin.label("subtitle", 160, 860 - self.subtitle_height, 1600, self.subtitle_height, size, settings.options.sub_color.value, "#ff000000",
				'transparent="1" halign="center" valign="bottom" borderWidth="3" borderColor="#00000000"'),
			skin.label("bar", 0, 880, 1920, 200, 20, skin.PAPER, skin.INK).replace('zPosition="2"', 'zPosition="5"'),
			skin.label("title", 60, 900, 1300, 46, 34).replace('zPosition="2"', 'zPosition="6"'),
			skin.label("time", 1360, 900, 500, 46, 30, skin.PAPER, skin.INK, 'halign="right"').replace('zPosition="2"', 'zPosition="6"'),
			'<widget name="progress" position="60,962" size="1800,10" foregroundColor="%s" backgroundColor="%s" zPosition="6" />' % (skin.AMBER, skin.PANEL),
			skin.label("state", 60, 992, 300, 40, 26, skin.AMBER).replace('zPosition="2"', 'zPosition="6"'),
			skin.label("hint", 380, 992, 1050, 40, 24, skin.MUTED, skin.INK, 'halign="right" valign="center"').replace('zPosition="2"', 'zPosition="6"'),
			skin.label("facts", 60, 1036, 1800, 34, 24, skin.PAPER).replace('zPosition="2"', 'zPosition="6"'),
			skin.label("corner", 1200, 40, 660, 44, 26, skin.PAPER, skin.INK, 'halign="center" valign="center"').replace('zPosition="2"', 'zPosition="6"'),
			skin.button("icon_green", "green", 1424, 813), skin.label("skip", 1410, 800, 450, 50, 28, skin.PAPER, skin.INK, 'halign="center" valign="center"').replace('zPosition="2"', 'zPosition="5"'),
			skin.button("icon_yellow", "yellow", 1480, 1000), skin.label("hint_audio", 1526, 992, 90, 40, 24, skin.MUTED, skin.INK, 'valign="center"').replace('zPosition="2"', 'zPosition="6"'),
			skin.button("icon_blue", "blue", 1670, 1000), skin.label("hint_subtitles", 1716, 992, 144, 40, 24, skin.MUTED, skin.INK, 'valign="center"').replace('zPosition="2"', 'zPosition="6"'),
		)), "#ff000000")
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self["subtitle"] = Label("")
		self["bar"] = Label("")
		self["facts"], self["corner"] = Label(""), Label("")  # Resolution, frame rate and bitrate.
		self["title"] = Label(title)
		self["time"] = Label("")
		self["state"] = Label(_("Loading"))
		sides, updown = int(settings.options.skip_sides.value), int(settings.options.skip_updown.value)
		self["hint"] = Label(_("OK pause    ") + "    ".join("%s/%s  %s" % (keys[0], keys[1], settings.spoken(settings.number_step(keys)))
			for keys in ("13", "46", "79")) + _("    Left/Right  ") + settings.spoken(sides))
		self["icon_yellow"], self["hint_audio"] = Pixmap(), Label(_("Audio"))
		self["icon_blue"], self["hint_subtitles"] = Pixmap(), Label(_("Subtitles"))
		self["progress"] = ProgressBar()
		self["icon_green"], self["skip"] = Pixmap(), Label("")
		# Keeps events of this stream away from the live TV screen below.
		InfoBarBase.__init__(self)
		InfoBarAudioSelection.__init__(self)
		InfoBarSubtitleSupport.__init__(self)
		self.url, self.name = url, title
		self.meta, self.video_id, self.stream = meta, video_id, stream
		self.start_at = start
		self.share = share  # Where to start as a part of the length, if only that is known.
		self.resuming, self.tries = 0, 0  # Where to continue, until the player got there.
		self.position = start
		self.duration = 0
		self.paused = False
		self.closing = False
		self.started = False
		self.ticks = 0  # Quarters of a second.
		self.step = 1
		self.saved_tick = 0
		self.bar_shown = True
		self.pending_seek = None
		self.target = start
		self.target_tick = 0
		self.false_position = False
		self.reported = None  # Last position from the player, believed or not.
		self.asked_tick = -100
		self.tracks = None
		self.cues, self.starts = [], []
		self.shown_text = ""
		self.delay = 0.0
		self.segments, self.segment, self.segment_tick = [], None, 0  # Intro, recap and credits.
		self.passed = set()  # Those that were skipped by themselves. Whoever goes back wants to see them.
		self.offering = False
		self.audio_left = 40 if settings.options.audio.value else 0  # Quarters of a second to wait for the list of audio tracks.

		self["actions"] = ActionMap(
			["OkCancelActions", "DirectionActions", "ColorActions", "MediaPlayerActions"], {
				"ok": self.toggle_pause,
				"cancel": self.stop,
				"stop": self.stop,
				"left": lambda: self.jump(-sides),
				"right": lambda: self.jump(sides),
				"up": lambda: self.jump(updown),
				"down": lambda: self.jump(-updown),
				"blue": self.choose_subtitles,
				"green": self.skip_segment,
			}, -3)  # Before seek_actions: on OpenPLi that context binds the arrows too.
		# Separate map: InfobarSeekActions also binds left and right, which would skip twice.
		numbers = {}
		for keys in ("13", "46", "79"):  # As everywhere in Enigma2: the first skips back, the second forward.
			numbers["seekdef:" + keys[0]] = lambda k=keys: self.jump(-settings.number_step(k))
			numbers["seekdef:" + keys[1]] = lambda k=keys: self.jump(settings.number_step(k))
		self["seek_actions"] = ActionMap(["InfobarSeekActions"], dict(numbers, **{
			"seekBack": lambda: self.jump(-120),
			"seekFwd": lambda: self.jump(120),
			"playpauseService": self.toggle_pause,
			"unPauseService": self.resume,
			"pauseService": self.toggle_pause,
		}), -2)
		self.events = ServiceEventTracker(screen=self, eventmap={
			iPlayableService.evEOF: self.ended,
			iPlayableService.evTuneFailed: lambda: self.failed(_("the player could not open the stream")),
			iPlayableService.evStart: lambda: debug.log("event: start"),
			iPlayableService.evEnd: lambda: debug.log("event: end"),
			iPlayableService.evUpdatedInfo: self.describe_video,
			# These can be harmless, for example one track that has no decoder. Playback decides.
			iPlayableService.evUser + 10: lambda: self.warn(_("no decoder for the sound"), 10),
			iPlayableService.evUser + 11: lambda: self.warn(_("no decoder for the picture"), 11),
			iPlayableService.evUser + 12: lambda: self.warn(_("player error"), 12),
		})
		self.problem = ""
		self.video = None
		self.rate = 0
		self.size = 0
		self.cornered = False
		self["info_actions"] = ActionMap(["EPGSelectActions"], {"info": self.toggle_corner}, -4)  # The keys Info and EPG.
		self.tick_timer = eTimer()
		self.tick_timer.callback.append(self.tick)
		self.seek_timer = eTimer()
		self.seek_timer.callback.append(self.apply_seek)
		self.hide_timer = eTimer()
		self.hide_timer.callback.append(self.hide_bar)
		self.previous = session.nav.getCurrentlyPlayingServiceReference()
		self.onLayoutFinish.append(self.begin)
		self.onClose.append(self.cleanup)

	def begin(self):
		self["corner"].hide()
		self["icon_green"].hide()
		self["skip"].hide()
		reference = eServiceReference(int(settings.options.player.value), 0, self.url)
		reference.setName(self.name)
		debug.log("play with %s from %s: %s, start at %d s" % (
			settings.options.player.value, self.stream.addon_name, self.url.partition("#")[0], self.start_at))
		images.free_posters()  # Not needed during the film.
		self.session.nav.stopService()
		self.session.nav.playService(reference)
		self.tick_timer.start(250)
		self.fetch_subtitles()
		self.fetch_segments()

	def cleanup(self):
		self.closing = True
		debug.state.clear()
		for timer in (self.tick_timer, self.seek_timer, self.hide_timer):
			timer.stop()
		self.session.nav.stopService()
		if self.previous:
			self.session.nav.playService(self.previous)

	# --- position ---

	def seekable(self):
		service = self.session.nav.getCurrentService()
		return service and service.seek()

	def tick(self):
		if self.closing:
			return
		self.ticks += self.step
		seek = self.seekable()
		if seek:
			length, position = seek.getLength(), seek.getPlayPosition()
			if not length[0] and length[1] > 0:
				if not self.duration:
					self.duration = length[1] // PTS
					self.find_size()
				self.duration = length[1] // PTS
			if not position[0] and position[1] >= 0 and self.pending_seek is None:
				now = position[1] / float(PTS)
				self.watch_position(now)
				if not self.started and (now > 0 or self.duration):
					self.started = True
					debug.log("playing after %.1f s, length %s" % (self.ticks / 4.0, core.clock(self.duration)))
					self["state"].setText("")
					self.hide_timer.start(4000, True)
					self.set_pace()
				if self.started and self.share and self.duration:
					self.start_at, self.share = int(self.share * self.duration), 0
				if self.started and self.start_at and self.duration:  # exteplayer3 tells the length a little later.
					self.target, self.target_tick = self.start_at, self.ticks
					self.seek_to(seek, self.start_at, "resume")
					now, self.resuming, self.start_at = self.start_at, self.start_at, 0
				elif self.resuming and not self.paused and self.ticks - self.asked_tick >= 12:
					# Three seconds later. A player that was not ready may have ignored it.
					if now >= self.resuming - 30 or self.tries == 2:
						debug.log("continued at %s" % core.clock(now))
						self.resuming = 0
					else:
						self.tries += 1
						self.target, self.target_tick = self.resuming, self.ticks
						self.seek_to(seek, self.resuming, "resume again")
				if self.started and not self.implausible(now):
					self.position = now
					if not (self.start_at or self.share or self.resuming):
						self.watch_segments()
						if self.audio_left > 0:
							self.choose_audio()
		if not self.started and self.ticks > 240:
			return self.failed(_("nothing arrived within a minute"))
		self.draw_subtitle()
		if self.step == 4 or self.ticks % 4 == 0:
			debug.state.update({"player": settings.options.player.value, "started": self.started, "paused": self.paused,
				"position": core.clock(self.position), "reported by player": core.clock(self.reported or 0), "length": core.clock(self.duration), "waited": _("%d s") % (self.ticks // 4)})
			if self.bar_shown:
				self.draw_bar()
		# Goes to flash, so only every five minutes and when playback ends.
		if self.started and not self.paused and self.ticks - self.saved_tick >= 1200:
			self.saved_tick = self.ticks
			self.save(False)

	def set_pace(self):
		"""Only subtitles need four checks a second."""
		step = 1 if self.cues or not self.started else 4
		if step != self.step and not self.closing:
			self.step = step
			self.tick_timer.start(250 * step)

	def seek_to(self, seek, seconds, why):
		debug.log("CocoStremio seeks to %s (%s), player was at %s" % (core.clock(seconds), why, core.clock(self.reported or 0)))
		self.asked_tick = self.ticks
		seek.seekTo(int(seconds * PTS))

	def watch_position(self, now):
		before, self.reported = self.reported, now
		if before is None:
			debug.log("first position from the player: %s" % core.clock(now))
		elif abs(now - before) > 10:
			# A seek needs a moment to take effect, allow five seconds.
			asked = self.ticks - self.asked_tick <= 20
			debug.log("position moved from %s to %s, %s" % (core.clock(before), core.clock(now),
				"after a CocoStremio seek" if asked else "NOT requested by CocoStremio"))

	def implausible(self, now):
		"""Some streams report a position near the end right away, or when the connection is lost.

		The film cannot be further than the last seek plus the time played since then.
		"""
		ahead = now > self.target + (self.ticks - self.target_tick) / 4.0 + 60
		if ahead and not self.false_position:
			self.false_position = True
			debug.log("player reports %s after %d s of playing, ignored" % (core.clock(now), (self.ticks - self.target_tick) // 4))
		return ahead

	def draw_bar(self):
		self["time"].setText("%s / %s" % (core.clock(self.position), core.clock(self.duration)) if self.duration else core.clock(self.position))
		self["progress"].setValue(min(100, int(self.position * 100 / self.duration)) if self.duration else 0)

	def show_bar(self):
		self.bar_shown = True
		for name in BAR:
			self[name].show()
		self.place_subtitle(860)
		self.draw_bar()
		if not self.paused:
			self.hide_timer.start(4000, True)

	def hide_bar(self):
		if not self.paused and not self.closing:
			self.bar_shown = False
			for name in BAR:
				self[name].hide()
			self.place_subtitle(int(settings.options.sub_place.value))

	def place_subtitle(self, bottom):
		"""Subtitles move up while the bar is visible."""
		self["subtitle"].instance.move(ePoint(skin.px(160), skin.px(bottom - self.subtitle_height)))

	def jump(self, seconds):
		if not self.started:
			return
		if not self.duration:
			self["state"].setText(_("Cannot skip here"))
			return self.show_bar()
		base = self.position if self.pending_seek is None else self.pending_seek
		self.pending_seek = self.position = max(0, min(self.duration - 5, base + seconds))
		self.show_bar()
		# Several quick presses become one seek.
		self.seek_timer.start(500, True)

	def apply_seek(self):
		seek = self.seekable()
		if seek and self.pending_seek is not None:
			self.target, self.target_tick, self.resuming = self.pending_seek, self.ticks, 0
			self.seek_to(seek, self.pending_seek, "key")
		self.pending_seek = None

	def resume(self):
		if self.paused:
			self.toggle_pause()

	def toggle_pause(self):
		service = self.session.nav.getCurrentService()
		pause = service and service.pause()
		if not pause or not self.started:
			return
		self.paused = not self.paused
		if self.paused:
			pause.pause()
		else:
			pause.unpause()
		self["state"].setText(_("Paused") if self.paused else "")
		self.show_bar()

	# --- intro, recap and credits ---

	def fetch_segments(self):
		if settings.options.skip_intro.value == "off" or core.is_live(self.meta):
			return

		def done(found, error):
			self.segments = found or []
			debug.log("intro and credits: %s" % (", ".join("%s %s-%s" % (k, core.clock(a), core.clock(b)) for k, a, b in self.segments)
				or (tasks.explain(error) if error else "not known")))
		tasks.api.run(lambda: core.load_segments(self.meta, self.video_id), done, lambda: not self.closing)

	def watch_segments(self):
		if self.pending_seek is not None or not self.duration:
			return
		now = next((s for s in self.segments if s[1] <= self.position < s[2] - 2 and s[1] < self.duration), None)
		if now != self.segment:
			self.segment, self.segment_tick = now, self.ticks
			if now and settings.options.skip_intro.value == "auto" and now[0] != "outro" and now[0] not in self.passed:
				self.passed.add(now[0])
				return self.skip_segment()
		# Not in the picture all the time: for 20 seconds, then only together with the bar.
		offer = bool(now) and (self.bar_shown or self.ticks - self.segment_tick < 80)
		if offer != self.offering or offer:
			self.offer(offer)

	def offer(self, wanted):
		self.offering = wanted
		if wanted:
			self["skip"].setText("     " + _(SEGMENTS[self.segment[0]]))
		for name in ("icon_green", "skip"):
			getattr(self[name], "show" if wanted else "hide")()

	def skip_segment(self):
		if not self.segment or not self.started or not self.duration:
			return
		kind, _start, end = self.segment
		self.segment = None
		self.offer(False)
		if kind == "outro" and end > self.duration - 60:
			debug.log("credits skipped at %s" % core.clock(self.position))
			self.position = self.duration
			return self.finish("finished")
		self.pending_seek = self.position = max(0, min(self.duration - 5, end))
		self.apply_seek()
		self.show_bar()

	# --- audio ---

	def choose_audio(self):
		"""Once per film: take the first track in the language from the settings."""
		service = self.session.nav.getCurrentService()
		tracks = service and service.audioTracks()
		count = tracks.getNumberOfTracks() if tracks else 0
		if count <= 0:
			self.audio_left -= self.step
			return
		self.audio_left = 0
		wanted, found = settings.options.audio.value, []
		for index in range(count):
			info = tracks.getTrackInfo(index)
			if any(settings.language_matches(part.strip(), wanted) for part in core.text(info.getLanguage()).split("/")):
				found.append(("comment" in core.text(info.getDescription()).lower(), index))
		if found and tracks.getCurrentTrack() != min(found)[1]:
			debug.log("audio track %d of %d chosen for the language %s" % (min(found)[1] + 1, count, wanted))
			tracks.selectTrack(min(found)[1])

	# --- ending ---

	def save(self, final=True):
		if self.started and self.position > 30 and not core.is_live(self.meta):
			settings.store.set_progress(self.meta, self.video_id, self.position, self.duration, final)

	def warn(self, what, number):
		service = self.session.nav.getCurrentService()
		info = service and service.info()
		detail = info and info.getInfoString(iServiceInformation.sUser + number)
		self.problem = "%s (%s)" % (what, detail) if detail else what
		debug.log("event: " + self.problem)
		if not self.started:
			self["state"].setText(_("Problem: ") + what)

	def describe_video(self):
		service = self.session.nav.getCurrentService()
		info = service and service.info()
		if info:
			size = (info.getInfo(iServiceInformation.sVideoWidth), info.getInfo(iServiceInformation.sVideoHeight))
			rate = self.frame_rate(info)
			if size[0] > 0 and (size, rate) != (self.video, self.rate):
				self.video, self.rate = size, rate
				debug.log("picture %dx%d, %s fps" % (size + (rate or "unknown",)))
				self.draw_facts()

	@staticmethod
	def frame_rate(info):
		rate = info.getInfo(iServiceInformation.sFrameRate)
		if rate <= 0:
			try:
				with open("/proc/stb/vmpeg/0/framerate") as f:
					rate = int(f.read())
			except (OSError, ValueError):
				return ""
		return ("%.3f" % (rate / 1000.0)).rstrip("0").rstrip(".") if rate > 0 else ""

	def find_size(self):
		"""The add-on often tells the size of the file. Otherwise the server is asked once, for one byte."""
		def done(size, error):
			self.size = size or 0
			self.draw_facts()
		if core.is_live(self.meta):
			return
		try:
			told = int(self.stream.hints.get("videoSize") or 0)
		except (TypeError, ValueError):
			told = 0
		if told > 0:
			return done(told, None)
		tasks.api.run(lambda: debug.size_of(self.url), done, lambda: not self.closing)

	def draw_facts(self):
		facts = []
		if self.video:
			facts.append("%dx%d" % self.video)
		if self.rate:
			facts.append("%s fps" % self.rate)
		average = self.size * 8 / 1e6 / self.duration if self.duration else 0
		if average >= .1:
			facts.append(_("%.1f Mbit/s average") % average)
		text = "    ".join(facts)
		self["facts"].setText(text)
		self["corner"].setText(text)

	def toggle_corner(self):
		"""The info key keeps the details on the picture while the film plays."""
		self.cornered = not self.cornered
		getattr(self["corner"], "show" if self.cornered else "hide")()

	def finish(self, result, reason=""):
		if not self.closing:
			self.closing = True
			debug.log("%s at %s of %s%s" % (result, core.clock(self.position), core.clock(self.duration), ": " + reason if reason else ""))
			self.save()
			self.close(result, reason)

	def stop(self):
		self.finish("stopped")

	def ended(self):
		debug.log("event: end of file")
		if not self.started:
			return self.failed(_("the stream ended before it started"))
		# A dropped connection also reports the end of the file.
		complete = not core.is_live(self.meta) and (
			self.position >= self.duration * 0.9 if self.duration else self.position > 300)
		if complete and self.duration:
			self.position = self.duration
		if complete:
			self.finish("finished")
		else:
			self.failed(_("the stream ended early, at %s") % core.clock(self.position))

	def failed(self, reason):
		if not self.closing:
			# Only now: some servers allow one connection at a time.
			tasks.api.run(lambda: debug.probe(self.url), lambda answer, error: debug.log(answer or error))
		self.finish("failed", "%s. %s" % (reason, self.problem) if self.problem else reason)

	# --- subtitles from add-ons ---

	def fetch_subtitles(self):
		addons = settings.store.supporting("subtitles", self.meta["type"], self.video_id)

		def done(tracks, error):
			self.tracks = tracks or []
			wanted = settings.options.subtitles.value
			for track in self.tracks:
				if settings.language_matches(track.get("lang"), wanted):
					self.load_track(track)
					break
		tasks.api.run(
			lambda: core.load_subtitle_list(addons, self.meta["type"], self.video_id, self.stream),
			done, lambda: not self.closing)

	def load_track(self, track):
		def done(cues, error):
			self.cues = cues or []
			self.starts = [c[0] for c in self.cues]
			self.set_pace()
			if not self.cues:
				self["state"].setText(_("Subtitle could not be loaded"))
				self.show_bar()
		tasks.api.run(lambda: core.parse_subtitles(core.fetch(track["url"], 20)), done, lambda: not self.closing)

	def draw_subtitle(self):
		line = core.subtitle_at(self.cues, self.starts, self.position - self.delay) if self.cues else ""
		if line != self.shown_text:
			self.shown_text = line
			self["subtitle"].setText(line)

	def choose_subtitles(self):
		if self.tracks is None:
			self["state"].setText(_("Looking for subtitles"))
			return self.show_bar()
		choices = [(_("Off"), "off")]
		if self.cues:
			choices += [(_("Show 0.5 s later (now %+.1f s)") % self.delay, 0.5), (_("Show 0.5 s earlier"), -0.5)]
		wanted = settings.options.subtitles.value
		ordered = sorted(self.tracks, key=lambda t: (
			not settings.language_matches(t.get("lang"), wanted), settings.language_name(t.get("lang"))))
		choices += [("%s   %s" % (settings.language_name(t.get("lang")),
			core.text(t.get("movieReleaseName") or t.get("subtitleFileName") or t.get("id"))[:70]), t) for t in ordered]
		title = _("Subtitles") if self.tracks else _("No subtitles found by your add-ons")
		self.session.openWithCallback(self.subtitles_chosen, ChoiceBox, title=title, list=choices)

	def subtitles_chosen(self, choice):
		if not choice:
			return
		value = choice[1]
		if value == "off":
			self.cues, self.starts = [], []
			self.set_pace()
			self.draw_subtitle()
		elif isinstance(value, float):
			self.delay += value
		else:
			self.delay = 0.0
			self.load_track(value)


def play(session, stream, meta, video_id, title, callback):
	"""Resolve a stream, offer to resume, then open the player."""
	url = stream.address()
	if not url:
		return
	state = settings.store.progress(meta, video_id) if not core.is_live(meta) else {}
	position = state.get("pos", 0)
	share = state.get("share", 0) if not position else 0

	def start(resume):
		if resume is None:
			return
		session.openWithCallback(callback, CocoStremioPlayer, url, title, meta, video_id, stream, position if resume else 0, share if resume else 0)
	if position > 60:
		session.openWithCallback(start, MessageBox, _("Continue from %s?") % core.clock(position), MessageBox.TYPE_YESNO)
	elif share > .02:
		session.openWithCallback(start, MessageBox, _("Continue at about %d%%?") % (share * 100), MessageBox.TYPE_YESNO)
	else:
		start(False)
