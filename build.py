#!/usr/bin/env python3
"""Build dist/enigma2-plugin-extensions-cocostremio_<version>_all.ipk. Needs only Python."""
import io, os, re, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "src", "CocoStremio")
TARGET = "./usr/lib/enigma2/python/Plugins/Extensions/CocoStremio/"
VERSION = re.search(r'VERSION = "([^"]+)"', open(os.path.join(SOURCE, "__init__.py")).read()).group(1)
CONTROL = """Package: enigma2-plugin-extensions-cocostremio
Version: %s
Architecture: all
Section: extra
Priority: optional
Maintainer: CocoStremio
Depends: enigma2, python3-core, python3-compression, python3-crypt, python3-ctypes, python3-html, python3-io, python3-json, python3-math, python3-netclient, python3-netserver, python3-threading, python3-twisted-core
Provides: enigma2-plugin-extensions-lantern
Replaces: enigma2-plugin-extensions-lantern
Conflicts: enigma2-plugin-extensions-lantern
Recommends: enigma2-plugin-systemplugins-serviceapp, exteplayer3, libwebp, libjpeg62, ca-certificates
Description: Browse and play from Stremio-compatible add-ons
""" % VERSION


def tar(files):
	buffer = io.BytesIO()
	with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.GNU_FORMAT) as archive:
		folders = set()
		for name, data, mode in files:
			parts = name.split("/")[1:-1]
			for depth in range(1, len(parts) + 1):
				folder = "./" + "/".join(parts[:depth])
				if folder not in folders:
					folders.add(folder)
					info = tarfile.TarInfo(folder)
					info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, int(time.time())
					archive.addfile(info)
			info = tarfile.TarInfo(name)
			info.size, info.mode, info.mtime = len(data), mode, int(time.time())
			archive.addfile(info, io.BytesIO(data))
	return buffer.getvalue()


def main():
	files = [(TARGET + n, open(os.path.join(SOURCE, n), "rb").read(), 0o644) for n in sorted(os.listdir(SOURCE)) if n.endswith((".py", ".json"))]
	fonts = os.path.join(SOURCE, "fonts")
	files += [(TARGET + "fonts/" + n, open(os.path.join(fonts, n), "rb").read(), 0o644) for n in sorted(os.listdir(fonts))]
	texts = os.path.join(SOURCE, "locale")
	files += [(TARGET + "locale/" + n, open(os.path.join(texts, n), "rb").read(), 0o644) for n in sorted(os.listdir(texts))]
	icons = os.path.join(SOURCE, "icons")
	files += [(TARGET + "icons/" + n, open(os.path.join(icons, n), "rb").read(), 0o644) for n in sorted(os.listdir(icons))]
	files.append((TARGET + "plugin.png", open(os.path.join(HERE, "logo", "plugin.png"), "rb").read(), 0o644))
	members = (("debian-binary", b"2.0\n"), ("control.tar.gz", tar([("./control", CONTROL.encode(), 0o644)])), ("data.tar.gz", tar(files)))
	os.makedirs(os.path.join(HERE, "dist"), exist_ok=True)
	path = os.path.join(HERE, "dist", "enigma2-plugin-extensions-cocostremio_%s_all.ipk" % VERSION)
	with open(path, "wb") as out:
		out.write(b"!<arch>\n")
		for name, data in members:
			out.write(("%-16s%-12d%-6d%-6d%-8s%-10d`\n" % (name, time.time(), 0, 0, "100644", len(data))).encode())
			out.write(data + (b"\n" if len(data) % 2 else b""))
	print(path)


main()
