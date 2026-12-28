"""Translations. English texts are the keys; locale/<code>.json has the others, and only the one in use is loaded."""
import json
import os

_table = {}
current = "en"


def _(text):
	return _table.get(text, text)


def load():
	"""Use the language from the settings, or that of the receiver. Returns whether it changed."""
	global current
	from .options import options  # Here, so that the tools can use the core without Enigma2.
	code = options.language.value
	if not code:
		try:
			from Components.Language import language
			code = language.getLanguage()[:2]
		except Exception:  # Differs between images.
			code = "en"
	if code == current:
		return False
	try:
		with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale", os.path.basename(code) + ".json"), encoding="utf-8") as f:
			table = json.load(f)
	except (OSError, ValueError):
		table = {}
	_table.clear()
	_table.update(table)
	current = code
	return True
