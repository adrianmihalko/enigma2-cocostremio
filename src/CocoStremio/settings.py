import os

from Components.config import ConfigSelection, ConfigYesNo, config, ConfigText

from . import core, debug, lang, nuvio, simkl, skin, tasks, tracking, theme
from .components import SERVICEAPP
from .lang import _
from .options import LANGUAGES as UI_LANGUAGES, options

FOLDER = "/etc/enigma2/cocostremio"

_players = [("4097", "Built-in (GStreamer)")]
if os.path.isdir(SERVICEAPP):
	_players += [("5002", "ServiceApp (exteplayer3)"), ("5001", "ServiceApp (gstplayer)")]

LANGUAGES = [
	("", "Off"), ("eng", "English"), ("hun", "Hungarian"), ("ger", "German"), ("fre", "French"),
	("spa", "Spanish"), ("ita", "Italian"), ("dut", "Dutch"), ("pol", "Polish"), ("cze", "Czech"),
	("slo", "Slovak"), ("rum", "Romanian"), ("scc", "Serbian"), ("hrv", "Croatian"), ("slv", "Slovenian"),
	("por", "Portuguese"), ("tur", "Turkish"), ("gre", "Greek"), ("ara", "Arabic"), ("rus", "Russian"),
	("swe", "Swedish"), ("dan", "Danish"), ("nor", "Norwegian"), ("fin", "Finnish")]
# Add-ons mix two- and three-letter codes.
ALIASES = {
	"eng": ("en",), "hun": ("hu",), "ger": ("de", "deu"), "fre": ("fr", "fra"), "spa": ("es",),
	"ita": ("it",), "dut": ("nl", "nld"), "pol": ("pl",), "cze": ("cs", "ces"), "slo": ("sk", "slk"),
	"rum": ("ro", "ron"), "scc": ("sr", "srp"), "hrv": ("hr",), "slv": ("sl",), "por": ("pt", "pob"),
	"tur": ("tr",), "gre": ("el", "ell"), "ara": ("ar",), "rus": ("ru",), "swe": ("sv",),
	"dan": ("da",), "nor": ("no", "nob"), "fin": ("fi",)}

# The built-in player jumped to the end of a large MKV file that exteplayer3 played well.
_best = "5002" if len(_players) > 1 and os.path.exists("/usr/bin/exteplayer3") else "4097"
options.player = ConfigSelection(default=_best, choices=_players)
options.subtitles = ConfigSelection(default="", choices=LANGUAGES)
options.verify = ConfigYesNo(default=True)
FINISHED = [(n, n + " %") for n in ("70", "75", "80", "85", "90", "95", "98")]
options.finished = ConfigSelection(default="90", choices=FINISHED)
options.nuvio_progress = ConfigYesNo(default=True)
AUDIO = [("", "As the player chooses")] + LANGUAGES[1:]
options.audio = ConfigSelection(default="", choices=AUDIO)
SIZES = [("36", "Small"), ("46", "Normal"), ("58", "Large"), ("72", "Very large")]
options.sub_size = ConfigSelection(default="46", choices=SIZES)
COLOURS = [("#00ffffff", "White"), ("#00ffe14d", "Yellow"), ("#00b8b8b8", "Grey")]
options.sub_color = ConfigSelection(default="#00ffffff", choices=COLOURS)
PLACES = [("1064", "Low"), ("1030", "Normal"), ("930", "High")]  # The lower edge.
options.sub_place = ConfigSelection(default="1030", choices=PLACES)
SKIPPING = [("button", "Show a button"), ("auto", "By itself"), ("off", "Off")]
options.skip_intro = ConfigSelection(default="button", choices=SKIPPING)
ORDERS = [("", "As the add-ons send them"), ("quality", "Best picture first"), ("large", "Largest first"), ("small", "Smallest first"), ("language", "My audio language first")]
options.stream_order = ConfigSelection(default="", choices=ORDERS)
LIMITS = [("0", "All"), ("1080", "Up to 1080p"), ("720", "Up to 720p")]
options.cache = ConfigYesNo(default=True)
# "memory", "flash" or a folder where something is mounted. As text, because a disk may be missing for a while.
options.cache_place = ConfigText(default="memory", fixed_size=False)
CACHE_SIZES = [("50", "50 MB"), ("100", "100 MB"), ("250", "250 MB"), ("500", "500 MB"), ("1000", "1 GB"), ("2000", "2 GB")]
options.cache_size = ConfigSelection(default="50", choices=CACHE_SIZES)  # Not for the memory, which has its own limit.
options.glide = ConfigYesNo(default=True)
BACKGROUNDS = [("green", "Dark green"), ("black", "Black (OLED)"), ("grey", "Dark grey"), ("blue", "Dark blue"), ("purple", "Dark purple"), ("red", "Dark red"), ("brown", "Dark brown"), ("own", "Own colour")]
options.background = ConfigSelection(default="green", choices=BACKGROUNDS)
options.own_background = ConfigText(default="0c1c22", fixed_size=False)
ACCENTS = [("amber", "Amber"), ("white", "White"), ("red", "Red"), ("blue", "Blue"), ("violet", "Violet"), ("green", "Green"), ("rose", "Rose")]
options.accent = ConfigSelection(default="amber", choices=ACCENTS)
POSTER_SIZES = [("xs", "Extra small"), ("s", "Small"), ("m", "Medium"), ("l", "Large")]
options.poster_size = ConfigSelection(default="l", choices=POSTER_SIZES)
options.stream_limit = ConfigSelection(default="0", choices=LIMITS)


def spoken(seconds):
	return _("%d min") % (seconds // 60) if seconds >= 60 and seconds % 60 == 0 else _("%d s") % seconds


def following():
	"""What happens when an episode ends."""
	return [("0", _("Starts at once"))] + [(str(n), _("Starts after %d s") % n) for n in (5, 10, 15, 30)] + [("ask", _("Asks and waits")), ("off", _("Is not offered"))]


options.next_episode = ConfigSelection(default="15", choices=following())
_seconds = [(str(n), spoken(n)) for n in (5, 10, 15, 20, 30, 45, 60, 120, 180, 300, 600, 900, 1200, 1800)]
_shared = [("", "Same as in Enigma2")] + _seconds
options.skip_13 = ConfigSelection(default="", choices=_shared)
options.skip_46 = ConfigSelection(default="", choices=_shared)
options.skip_79 = ConfigSelection(default="", choices=_shared)
options.skip_sides = ConfigSelection(default="30", choices=_seconds)
options.skip_updown = ConfigSelection(default="300", choices=_seconds)
_labels = [None]  # Language of the choices.
_titles = {}  # The choices of each option as they are shown, because Enigma2 images keep them in different ways.
SKIPS = (
	("Skip with 1 and 3", options.skip_13), ("Skip with 4 and 6", options.skip_46), ("Skip with 7 and 9", options.skip_79),
	("Skip with Left and Right", options.skip_sides), ("Skip with Up and Down", options.skip_updown))


def number_step(keys):
	"""Seconds for the number keys "13", "46" or "79". Enigma2 has its own setting for them, used unless one is chosen here."""
	chosen = getattr(options, "skip_" + keys).value
	if chosen:
		return int(chosen)
	default = {"13": 15, "46": 60, "79": 300}[keys]
	try:
		return int(getattr(config.seek, "selfdefined_" + keys).value) or default
	except (AttributeError, TypeError, ValueError):
		return default
options.debug = ConfigYesNo(default=True)


def translate_choices():
	seconds = [(value, spoken(int(value))) for value, _name in _seconds]
	shared = [("", _("Same as in Enigma2"))] + seconds
	for option, choices in ((options.finished, FINISHED), (options.cache_size, CACHE_SIZES), (options.poster_size, POSTER_SIZES), (options.background, BACKGROUNDS), (options.accent, ACCENTS), (options.player, _players), (options.subtitles, LANGUAGES), (options.language, UI_LANGUAGES),
			(options.audio, AUDIO), (options.sub_size, SIZES), (options.sub_color, COLOURS), (options.sub_place, PLACES), (options.skip_intro, SKIPPING),
			(options.stream_order, ORDERS), (options.stream_limit, LIMITS), (options.next_episode, following()), (options.skip_13, shared), (options.skip_46, shared), (options.skip_79, shared), (options.skip_sides, seconds), (options.skip_updown, seconds)):
		_titles[id(option)] = [(value, name if option is options.language and value else _(name)) for value, name in choices]
		option.setChoices(_titles[id(option)], option.default)


def choices_of(option):
	"""(value, title) of all choices."""
	return _titles.get(id(option)) or [(True, _("On")), (False, _("Off"))]


def use_theme():
	background = options.background.value
	if background == "own":
		background = theme.background_of(options.own_background.value) or options.background.default
	skin.use(background, options.accent.value)


def apply():
	"""Returns whether the language changed."""
	core.verify_tls = options.verify.value
	use_theme()
	core.finished_at = int(options.finished.value) / 100.0
	changed = lang.load()
	if changed or lang.current != _labels[0]:
		_labels[0] = lang.current
		translate_choices()
	return changed


def language_matches(code, wanted):
	code = core.text(code).lower().split("-")[0]
	return bool(wanted) and (code == wanted or code in ALIASES.get(wanted, ()) or code == dict(LANGUAGES).get(wanted, "").lower())


def language_name(code):
	for wanted, name in LANGUAGES:
		if language_matches(code, wanted):
			return _(name)
	return core.text(code) or _("Unknown")


apply()
store = core.Store(FOLDER)
account = nuvio.Account(store)
simkl_account = simkl.Account(store)
tracker = tracking.Tracker(store, account, simkl_account, lambda: options.nuvio_progress.value, debug.log)


def send_changes():
	def done(problem, error):
		if problem or error:
			debug.log("progress not sent, it is kept for later: %s" % tasks.explain(problem or error))
	tasks.tracking.run(tracker.flush, done)


tracker.wake = send_changes
try:
	from .testfilms import TestFilms
	store.addons.insert(0, TestFilms())
except ImportError:
	pass
