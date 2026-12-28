from Plugins.Plugin import PluginDescriptor

from . import lang
from .lang import _
from .options import options


def main(session, **kwargs):
	from . import settings
	from .ui import Home
	settings.apply()  # The language of the receiver may have changed.
	# Home closes with "again" when another language was chosen.
	session.openWithCallback(lambda again=None: main(session) if again == "again" else None, Home)


def menu(menuid, **kwargs):
	"""Asked each time a menu opens, so a changed setting works at once."""
	if menuid == "mainmenu" and options.mainmenu.value:
		return [("CocoStremio", main, "cocostremio", 45)]
	return []


def Plugins(**kwargs):
	lang.load()
	description = _("Browse and play from your Stremio-compatible add-ons")
	return [
		PluginDescriptor(name="CocoStremio", description=description, icon="plugin.png",
			where=PluginDescriptor.WHERE_PLUGINMENU, fnc=main),
		PluginDescriptor(name="CocoStremio", description=description,
			where=PluginDescriptor.WHERE_EXTENSIONSMENU, fnc=main),
		PluginDescriptor(name="CocoStremio", description=description,
			where=PluginDescriptor.WHERE_MENU, fnc=menu)]
