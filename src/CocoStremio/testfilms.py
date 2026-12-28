"""Temporary playback test: freely licensed Blender films as a built-in add-on.

To remove it, delete this file. Nothing else needs to change.
"""
from .core import Addon

_MANIFEST = {
	"id": "cocostremio.testfilms", "name": "Playback test", "version": "1",
	"description": "Freely licensed films for checking playback. Temporary.",
	"types": ["movie"], "idPrefixes": ["cocostremiotest:"], "resources": ["catalog", "meta", "stream"],
	"catalogs": [{"type": "movie", "id": "test", "name": "Playback test"}]}

_FILMS = (
	("bunny", "Big Buck Bunny", "2008", "MP4, 480p", "https://media.w3.org/2010/05/bunny/movie.mp4"),
	("hls", "Big Buck Bunny (HLS)", "2008", "HLS, up to 1080p", "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8"),
	("tears", "Tears of Steel", "2012", "MOV, 720p, MP3 sound", "https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov"),
	("sintel", "Sintel", "2010", "MP4, low resolution", "https://archive.org/download/Sintel/sintel-2048-stereo_512kb.mp4"),
	("elephants", "Elephants Dream", "2006", "MP4, low resolution", "https://archive.org/download/ElephantsDream/ed_1024_512kb.mp4"))


class TestFilms(Addon):
	builtin = True

	def __init__(self):
		Addon.__init__(self, "https://testfilms.invalid/manifest.json", _MANIFEST)

	def request(self, resource, kind, ident, extra=""):
		metas = [{"id": "cocostremiotest:" + key, "type": "movie", "name": name, "releaseInfo": year,
			"description": "Playback test: " + form} for key, name, year, form, _ in _FILMS]
		if resource == "catalog":
			return {"metas": metas}
		if resource == "meta":
			return {"meta": next((m for m in metas if m["id"] == ident), None)}
		return {"streams": [{"name": name, "description": form, "url": url}
			for key, name, _, form, url in _FILMS if "cocostremiotest:" + key == ident]}
