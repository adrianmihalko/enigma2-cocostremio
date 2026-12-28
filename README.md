<p align="center"><img src="logo/header.png" alt="CocoStremio" width="100%"></p>

<p align="center"><b>A full Stremio client for Enigma2 receivers.</b><br>
Your add-ons, posters, search and progress, right on the satellite box and its remote.</p>

![Home page](docs/screenshots/home.png)

| | |
|---|---|
| ![Title with seasons and episodes](docs/screenshots/details.png) | ![Search with a row for each add-on](docs/screenshots/search.png) |
| ![Editing the rows of the home page](docs/screenshots/rows.png) | ![Settings](docs/screenshots/settings.png) |

<sub>Pictures from the test suite, which runs the app in a simulated Enigma2.</sub>

## Features

**Browse**
- Works with add-ons that follow the Stremio protocol: catalogs, details, streams, subtitles
- Poster rows, "Continue watching", "My list", genres, seasons and episodes
- Search with titles while you type, then a row of results for each add-on

**Watch**
- Streams of all add-ons in one list, sorted and filtered by quality, size or language
- Resume, next episode by itself, a button to skip intros and credits
- Subtitles with timing, size, colour and position, and a preferred audio language

**Sync**
- Nuvio: add-ons, home page, collections, progress and "My list"
- Simkl: progress and watched marks (needs your own client ID, see the [guide](docs/GUIDE.md#tracking))

**Make it yours**
- Move, hide and remove the rows of the home page
- Seven backgrounds with true black for OLED or any dark colour of your own, seven highlight colours, four poster sizes
- Poster cache in memory, on flash, on a disk or on a network share
- Add-ons and accounts can be entered on the phone, by QR code
- English and Hungarian

## Install

You need a receiver whose image uses **Python 3**. Tested on a Vu+ Uno 4K.

On a computer with Python 3, with the address of your receiver:

    ./deploy.sh BOX_ADDRESS

This builds the package, installs it over ssh and restarts the GUI, unless a recording is running. Then open CocoStremio from the plugin menu.

Or build it with `python3 build.py`, copy the `.ipk` from `dist/` to the receiver, run `opkg install` on it and restart the GUI.

The package recommends ServiceApp, exteplayer3, libwebp, libjpeg62 and ca-certificates. Settings, Components shows what is missing and can install it.

## Good to know

- Cinemeta and OpenSubtitles are set up on first start. Neither provides streams: add an add-on that does.
- Only plain video links (http/https) are played. Torrents, YouTube and browser-only streams are hidden.
- Add-on addresses can contain personal keys. They stay on the receiver, readable by root only.

The [guide](docs/GUIDE.md) explains all settings, what is stored where, which services are asked, and how to run the tests or add a language.

## Disclaimer

An independent project, not affiliated with Stremio, Nuvio or Simkl. It hosts no content. Use it only with media you are allowed to watch.
Posters in the pictures belong to their owners.

## License

[GPL-3.0](LICENSE). If you pass on a changed version, share its source under the same license.
The CocoStremio name and logo are not covered, a changed version needs its own. See [NOTICE](NOTICE.md).
