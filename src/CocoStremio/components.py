"""Parts from the package feed of the image that CocoStremio can use, and their installation with opkg."""
import ctypes
import os
import subprocess

from .lang import _

SERVICEAPP = "/usr/lib/enigma2/python/Plugins/SystemPlugins/ServiceApp"


def _library(name):
	def check():
		try:
			ctypes.CDLL(name)
			return True
		except OSError:
			return False
	return check


def _file(path):
	return lambda: os.path.exists(path)


class Part:
	def __init__(self, title, package, purpose, present, restart=False):
		self._title, self.package, self._purpose = title, package, purpose
		self.present, self.restart = present, restart  # Restart: the GUI only finds it when it starts.

	title = property(lambda self: _(self._title))
	purpose = property(lambda self: _(self._purpose))


PARTS = (
	Part("ServiceApp", "enigma2-plugin-systemplugins-serviceapp", "Lets CocoStremio use the player exteplayer3.", _file(SERVICEAPP), True),
	Part("exteplayer3", "exteplayer3", "Plays videos that the built-in player cannot, such as some large MKV files.", _file("/usr/bin/exteplayer3"), True),
	Part("libwebp", "libwebp", "Shows WebP pictures. Without it many posters stay empty.", _library("libwebp.so.7")),
	Part("libjpeg", "libjpeg62", "Makes large covers small. Without it they load slowly.", _library("libjpeg.so.62")),
	Part("Certificates", "ca-certificates", "Needed for secure connections to add-ons and Nuvio.", _file("/etc/ssl/certs/ca-certificates.crt")))


def missing():
	return [part for part in PARTS if not part.present()]


def opkg(*arguments):
	"""Run in a background thread. Returns "" if it worked, or the line that explains the failure."""
	try:
		result = subprocess.run(("opkg",) + arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT, timeout=300)
	except FileNotFoundError:
		return _("This image has no opkg")
	except subprocess.TimeoutExpired:
		return _("It took longer than five minutes")
	if result.returncode == 0:
		return ""
	lines = [line.strip(" *") for line in result.stdout.decode("utf-8", "replace").splitlines()]
	lines = [line for line in lines if line and line != "Collected errors:"]
	errors = [line for line in lines if "rror" in line or "annot" in line or "ouldn't" in line]
	return (errors or lines or [_("opkg ended with code %d") % result.returncode])[0][:200]
