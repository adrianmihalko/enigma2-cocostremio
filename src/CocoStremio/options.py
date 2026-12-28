"""The settings section. Small, because it is loaded when the receiver starts, even if CocoStremio is never opened."""
from Components.config import ConfigSelection, ConfigSubsection, ConfigYesNo, config

config.plugins.cocostremio = ConfigSubsection()
options = config.plugins.cocostremio
options.mainmenu = ConfigYesNo(default=True)
# A new language needs a line here and a file in locale. Everybody finds their own language by its own name.
LANGUAGES = [("", "Same as in Enigma2"), ("en", "English"), ("hu", "Magyar")]
options.language = ConfigSelection(default="", choices=LANGUAGES)
