# CocoStremio guide

## Providers

The core knows no provider. `src/CocoStremio/defaults.json` lists the addresses installed on first start;
everything added later lives on the receiver in `/etc/enigma2/cocostremio/addons.json`.
Any add-on that follows the Stremio protocol (catalog, meta, stream, subtitles) works.

## Tracking

What counts as watched is a setting, "Counts as watched after", 90 % unless changed. Nuvio's server always marks at 90 % by itself:
with a higher setting a video can be marked in Nuvio while it is still unfinished here.

- **Nuvio**: on as soon as an account is connected, "Share progress and my list with Nuvio" turns it off.
- **Simkl**: Settings, Simkl account. The position is sent when playback stops, there is no live "now watching".
  Taking back the mark of a film moves it to "plan to watch" there, because removing it would delete its rating too.

Both ways, the newer change wins. What was watched here before connecting is not uploaded.

"My list" is shared with the chosen Nuvio profile, not with Simkl. The list of Nuvio is kept in `list.json` until signing out. Titles that were
saved on the receiver before stay there and are shown too; Settings, Nuvio account can copy them to Nuvio. Taking a title off the list removes it in both.

Changes made without a connection wait in `tracking.json` and are sent later. Marks from the accounts are in `watched.json`.
Titles are matched by their IMDb and TMDB ids.

Simkl needs an app ID. Register an app of the type "TV, devices & command line" at https://simkl.com/settings/developer/
and put its client ID into `CLIENT_ID` in `src/CocoStremio/simkl.py`. It is public, not a secret.

## Home page

Settings, Rows of the home page: every row has buttons to move it up or down, to hide or show it (the eye), and to remove it from this list (the cross).
Left and right choose the button, OK presses it, blue lists the removed and hidden rows, where you tick those that should come back. The original order is a line of its own there.
This is kept in `home.json` on the receiver and never sent to Nuvio. Rows that are new in Nuvio or in an add-on appear behind the row they follow there.

Settings, Poster size: a slider from extra small (16 posters side by side, 3 rows) to large (9 posters, 2 rows), for the home page, folders and search results.

Settings, Search add-ons (or the Menu key on the results of a search) does the same for the rows of a search. A row that is off is never asked,
which helps with add-ons that pay for each search. This is kept in `search.json`.

## Posters

A slice of the next poster at the edge of the screen shows that a row goes on. The frame glides to the next poster, Settings, Appearance, Gliding frame turns that off.

Settings, Poster cache: downloaded posters can be kept or not, and where: in memory (4 to 32 MB, depending on the receiver, until the restart), on the internal flash or on a mounted
disk or share (in a folder `cocostremio-cache`, from 50 MB to 2 GB, at least 200 MB always stay free). OK opens the folder chooser for any other place. If the disk or share is missing, memory is used. Without keeping them, each poster is downloaded every time.

## Appearance

Settings, Appearance has seven backgrounds, one of them true black for OLED screens, an own background colour from a palette or a hex code (a bright one is made darker, so that the letters stay readable), and seven highlight colours. A change is shown at once. The pictures of the other themes are made on the receiver from `icons/theme.json`, which `icons.py` writes.

## Series and skipping

A series is under "Continue watching" while it has an episode to go on with. New episodes are looked for every 12 hours, when CocoStremio is opened,
for up to 8 series at a time. The next episode starts with the same release type, or else with a stream of the same add-on and resolution.

The times of intros, recaps and credits come from [introdb.app](https://introdb.app), where volunteers collect them. It is asked for each episode and
film that has an IMDb number, and gets that number, the season and the episode. "Skip intro, recap and credits" turns it off. Not every title is known
there, and the times can be off for another cut. "By itself" skips intros and recaps, credits always need the button.

## Search

The titles that appear while you type come from Cinemeta, which gets the letters typed so far. "Search" (or the green button) asks the add-ons and shows a row for each. They never get unfinished words.
The last 10 searches are listed when the search opens, OK on one asks all add-ons again. They stay on the receiver, in `searches.json`.

The names of directors come from Cinemeta when it knows them, because some add-ons list assistants.

## Languages

English and Hungarian. The language of the receiver is used unless another is chosen in the settings. To add one, copy
`src/CocoStremio/locale/hu.json`, translate the right-hand texts, and add the language to `LANGUAGES` in `options.py`.

## Limits

- Only plain video links (http/https) are played. Torrents, YouTube and browser-only streams are hidden.
- Quality, size and language of a stream are read from the text of the add-on. What it does not mention is not known.
- Size, colour and position are for subtitles from add-ons. Embedded ones follow the settings of the receiver.
- A Nuvio account can be connected (Settings, Nuvio account), by phone with a QR code or with the remote. Its enabled add-ons, home page rows and collections are only read.
  They replace the receiver's own add-ons, which are kept in `addons-aside.json` until signing out. Profiles with a PIN and Nuvio's own plugins are not supported.

Add-on addresses can contain personal keys. They are stored in `/etc/enigma2/cocostremio/addons.json`, readable by root only.
The sign-ins are kept the same way in `nuvio.json` and `simkl.json`. The Nuvio password is never stored, and signing out deletes the contents of the file.

## Font

`src/CocoStremio/fonts/cocostremio.ttf` is Liberation Sans with the symbols of Noto Emoji, both under the SIL Open Font License (`OFL.txt`).
`tools/make_font.py` builds it. Enigma2 draws a character in one colour, so the colour emoji in the stream list
(Twemoji, CC BY 4.0) are made of several characters on top of each other, see `emoji.py`.

## Logo

`logo/make.py` draws every logo file. `logo/dog.png` is the dog of the Coconut logo.

## Building it yourself

`python3 build.py` makes the `.ipk` in `dist/`. `./deploy.sh BOX_ADDRESS` also installs it over ssh and restarts the GUI, unless a recording is running.

## Tests

    python3 tests/test_core.py
    python3 tests/walkthrough.py /some/output/folder
    python3 tests/walkthrough_series.py /some/output/folder

The walkthroughs run the screens in a simulated Enigma2 (needs Pillow and internet access) and save pictures of them. They can run at the same time.
