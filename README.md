<p align="center"><img src="logo/header.png" alt="CocoStremio" width="100%"></p>

<p align="center"><b>A full Stremio client for Enigma2 receivers.</b><br>
Your add-ons, posters, search and progress, right on the satellite box and its remote.</p>

It started as a little AI proof-of-concept project, but it works really well.

**Tested on:** Vu+ Uno 4K. Other receivers should work if their image uses Python 3.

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

**[Download the .ipk](https://github.com/adrianmihalko/enigma2-cocostremio/releases/latest/download/enigma2-plugin-extensions-cocostremio_all.ipk)** (the image of your receiver must use Python 3, tested on a Vu+ Uno 4K)

**The quick way:** connect to the receiver by SSH or Telnet and paste this:

```sh
cd /tmp
wget https://github.com/adrianmihalko/enigma2-cocostremio/releases/latest/download/enigma2-plugin-extensions-cocostremio_all.ipk
opkg update
opkg install enigma2-plugin-extensions-cocostremio_all.ipk
```

**With FTP:** copy the `.ipk` to `/tmp` on the receiver, then run the last two lines above.

Then restart the GUI (Menu, Standby / Restart, Restart GUI) and open **CocoStremio** from the plugin menu.

To update, do the same again, your settings stay. To remove it: `opkg remove enigma2-plugin-extensions-cocostremio`

### Best way to set it up: use Nuvio

Typing add-on addresses with a remote is no fun. Set everything up in [Nuvio](https://nuvio.tv) first, then bring it over:

1. In Nuvio, on your phone or in the [browser](https://web.nuvio.tv), sign in, install your add-ons and arrange your home page.
2. Check there that everything works and a video plays.
3. In CocoStremio press **Menu**, open **Nuvio account** and sign in, with your phone (QR code) or with the remote.
4. Choose your profile. Your add-ons, home page rows, collections, watch progress and "My list" appear on the receiver.

Changed something in Nuvio later? Menu, Nuvio account, **Sync now** fetches it.

CocoStremio plays only direct video links (http/https). A stream that is a torrent in Nuvio does not show up here. Profiles with a PIN and Nuvio's own plugins are not supported.

You can also use CocoStremio without an account: press **yellow** (Add-ons) and add them from your phone.

### Additional components

Some receivers lack parts that CocoStremio can use. Without them videos may not start or posters stay empty.

**In the app:** press **Menu**, open **Components** (under General) and press **green** (Install missing). Restart the GUI when it asks.

**Or by SSH / Telnet:**

```sh
opkg update
for p in enigma2-plugin-systemplugins-serviceapp exteplayer3 libwebp libjpeg62 ca-certificates; do opkg install $p; done
```

| Package | What it is for |
|---|---|
| `enigma2-plugin-systemplugins-serviceapp` | Lets CocoStremio use the player exteplayer3 |
| `exteplayer3` | Plays videos that the built-in player cannot, such as some large MKV files |
| `libwebp` | Shows WebP pictures, without it many posters stay empty |
| `libjpeg62` | Makes large covers load faster |
| `ca-certificates` | Secure connections to add-ons and Nuvio |

They come from the feed of your image. Not every image has all of them, CocoStremio also runs without the missing ones.
If a video still does not play, choose another one under Menu, **Player**.

## Good to know

- Cinemeta and OpenSubtitles are set up on first start. Neither provides streams: add an add-on that does.
- Only plain video links (http/https) are played. Torrents, YouTube and browser-only streams are hidden.
- Add-on addresses can contain personal keys. They stay on the receiver, readable by root only.

The [guide](docs/GUIDE.md) explains all settings, what is stored where, which services are asked, and how to run the tests or add a language.

## Legal disclaimer

- **No media.** CocoStremio does not contain, host, upload, store or distribute any films, series, TV channels or other media files, and it comes with no links to copyrighted films or series. It is only a player and browser.
- **Third-party add-ons.** Everything you see and play comes from add-ons and services that you choose and install yourself. They are run by others. The author has no control over them, does not check them and is not responsible for their content, legality or availability.
- **What is set up at first.** Cinemeta (titles, descriptions, posters) and OpenSubtitles (subtitles). Neither provides streams. The built-in playback test only links to freely licensed Blender films on public servers.
- **Your responsibility.** Use CocoStremio only with content that you have the right to access, and follow the laws of your country and the terms of the services you use. The author does not support or encourage piracy.
- **Copyright complaints.** No media is hosted here, so none can be removed here. Please contact the add-on or the server that provides the content. For anything in this repository itself, open an issue.
- **Trademarks.** This is an independent project, not affiliated with or endorsed by Stremio, Nuvio, Simkl, Vu+ or any other company named here. All names, logos and the posters in the screenshots belong to their owners.
- **No warranty.** The software is provided as it is, and you use it at your own risk. See the [license](LICENSE).

## License

[GPL-3.0](LICENSE). If you pass on a changed version, share its source under the same license.
The CocoStremio name and logo are not covered, a changed version needs its own. See [NOTICE](NOTICE.md).

## Support

If you like CocoStremio, you can buy me a coffee: **[ko-fi.com/nairdam](https://ko-fi.com/nairdam)** ☕
