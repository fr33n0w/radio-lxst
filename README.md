# radio-lxst

> ## ⚠ License: source-available, not open source
> **Use it and share it unchanged. Fork it on GitHub to propose changes, write your own plugins and themes. No published modified versions, ports or rewrites, no sale. Unofficial builds may not call themselves radio-lxst or announce as radio-lxst stations.**
> Read the [radio-lxst License](LICENSE) before you use the code.
>
> ### Why this license
> **radio-lxst is free**: free to download, to use, to run a station with and to share, and the whole source is here to read. It is source-available, not open source: you can read it all, propose changes and write plugins. What you cannot do is sell it or publish modified copies. You are encouraged to participate in **THIS** project and propose your improvements, instead of creating hidden clones and not even dropping a line about them to the original author.
>
> **FOR USERS NOTHING CHANGES.** Installing, running stations, relays and players, listening and sharing official copies is free and stays free. The limits are for developers only.
>
> The license protects the code and the network. Unofficial clones and rewrites of Reticulum software have already caused problems on the network, and clones of radio-lxst of unclear origin, not even forked from this repository, started to appear too. Stations and players talk over a shared protocol: a modified copy under the same name can break players, mislead listeners or carry code nobody has checked.
>
> So changes go through this project: fixes and ideas are welcome as issues and pull requests, from your fork on GitHub. Plugins and themes you make are yours, share them as you like. If you want your own modified radio, write your own and give it its own name.

Internet radio over [Reticulum](https://reticulum.network). Put a web radio stream, a folder of music or a live sound card input on the air, and listeners tune in by **calling** the station, like a phone call, with [LXST](https://pypi.org/project/lxst/): from the radio-lxst player, Sideband, Columba or rnphone.

Version 1.1 · [radio-lxst License](LICENSE)

**Install guide (PDF):** [English](docs/radio-lxst_Install_Guide_EN.pdf) · [Italiano](docs/radio-lxst_Guida_Installazione_IT.pdf) - Windows, Linux, Raspberry Pi, Android, station and player, themes, Sideband/Columba/rnphone, LXMF commands, remote administration (admins, commands by message, the remote control), updates and common errors.

| Station (Windows) | Player (Linux) | Web control |
|---|---|---|
| ![station](screenshots/station.png) | ![player](screenshots/player.png) | ![web control](screenshots/web.png) |

## What it does

- **Server**: plays an existing stream (Icecast, Shoutcast, Zeno, any http audio) a folder with its subfolders (shuffle, next track, fade, crossfade, beatmix, gap removal) or a live input (mic, line in, VB-Cable, an SDR app, Loopback of what the PC plays), with volume and limiter. Many listeners at once, each on its own encrypted Reticulum Link (each one costs ~28 kbit/s of upload: set listener slots to cap it; when full, new callers get "busy"). Announces itself so players can find it.
- **Player**: list of the stations heard on the network, a steady 3 s buffer, volume, output device, and the station's name, listeners and track during the call.
- **Compatible**: any LXST phone (Sideband, Columba, rnphone) can listen too, it just calls the station's Call ID.

## Quickstart

### Ready program (Windows, Linux)

No Python needed: download from the [Releases](../../releases) `radio-lxst-1.1-windows.zip`, or for Linux (64 bit PC) `radio-lxst-1.1-linux.tar.gz` (Debian 13, Ubuntu 24.04, Mint 22 or newer) or `radio-lxst-1.1-linux-compat.tar.gz` (Ubuntu 22.04, Mint 21, Debian 12 or newer: take this one if unsure), extract it and open `radio-lxst.exe` (Linux: `./radio-lxst`). Reticulum is inside. The first time a short setup checks ffmpeg (Windows: **Install ffmpeg** button) and Reticulum (**Add backbone**, **Add local network**), then one button per program: station, remote control, player, relay, lrctool, also together. The first word opens one part: `radio-lxst station`, `player`, `remote`, `relay`, `lrctool` (with windows); `radio-lxst server --settings settings.json` (station with no windows, same settings as its window), `server ... --ctl` (its commands), `client CALLID` (terminal player), `relay --headless CALLID`, `lrctool list FOLDER`, `rnsd`, `rnstatus`. The options are those of the Python programs below (`radio_lxst.py` = `server`, `radio_client.py` = `client`, `radio_relay.py` = `relay`). Linux menu: `sh linux-menu.sh` in the folder puts radio-lxst in the applications menu with its icon (`sh linux-menu.sh remove` takes it away; it works from the sources too). On a Linux server the binary needs only ffmpeg; a systemd service for it is in the install guide (1.4).

**Local network** (**Add local network**, on Android **+ Local network**) is the Reticulum AutoInterface: like in RNS, it needs IPv6 on the network card, the local `fe80::` address is enough. On Windows with IPv6 off, turn on the local one only (PowerShell as admin, `Wi-Fi` = the card's name), then restart Reticulum:

```
Enable-NetAdapterBinding -Name "Wi-Fi" -ComponentID ms_tcpip6
netsh interface ipv6 set interface "Wi-Fi" routerdiscovery=disabled
```

On the local network only, a phone hears the stations of the PC. For the stations on the internet too, the PC's Reticulum needs both:

- `enable_transport = Yes` in `[reticulum]`
- at least one `BackboneInterface` or `TCPClientInterface` in `[interfaces]` (e.g. the one **Add backbone** writes)

Then restart Reticulum (rnsd and the programs).

![launcher](screenshots/launcher.png)

### From the sources

You need Python 3.11+ and a working Reticulum setup (if `rnsd` is running the programs use it, otherwise they start Reticulum with your `~/.reticulum` config). The server also needs [ffmpeg](https://ffmpeg.org).

### Windows

```
pip install -r requirements.txt
winget install Gyan.FFmpeg
```

- Server: double click `radio-gui.bat`, choose the source in **Input**, press **On air**, copy the **Call ID**.
- Player: double click `client-gui.bat`, paste the Call ID (or double click a station in the list), press **Play**.

### Linux (Debian/Ubuntu)

```
sudo apt install python3-pip python3-tk
sudo apt install --no-install-recommends ffmpeg
pip install -r requirements.txt --break-system-packages
python3 radio_gui.py           # server
python3 radio_client_gui.py    # player
```

The player plays through PulseAudio or PipeWire. If `pip` fails on `pycodec2` (pulled in by `lxst`, not used here): `sudo apt install libcodec2-dev` and retry.

### Android

Player only (Android 7+), with its own Reticulum inside: no Python or Sideband needed.

1. On the phone, download `radio-lxst-player-1.1.apk` from the [Releases](../../releases) and open it (allow installs from your browser or file manager).
2. Open the app: the first time it makes its identity and LXMF stamp (a few minutes, once). It connects by itself to a public node and the stations show up as they announce.
3. Press **Play** on a station. The app tells when a new version is out, downloads it and opens the installer: stations, favourites and settings stay.
4. Only from 0.9 to 1.0 (new signing key): **Settings > Save backup**, uninstall 0.9, install 1.0, **Restore**.

- **Player**: display with the station logo and track cover, Play/Stop, Mute, Next, Random, favourite star, like / dislike (tap again = take back, long press = help), heart to the station, comments and the station NomadNet page, volume (sticks to 0 dB, mark on the bar), quality (SHQ, STEADY, HQ, MQ...), buffer, **Heard today** (tap = that station again, long press = copy the title). Top right: network traffic of the app, down / up now and since it started.
- **Stations**: tap = listen, long press = favourites, copy Call ID or addresses, Forget. **Chat**: the station's RRC room. **Commands**: LXMF messages and the Admin row. **More**: Settings, My stats, Log (**Share log**), Status, About.
- The notification has Play/Stop, Mute, Next, Random and Quit; a strip at the bottom of the other pages too.
- **Settings**: your name, theme and theme editor (the same as on the PC), logo and covers, **Lyrics** (two rows in the display, tap them for the whole text, Sync and Search; from the station first, then LRCLIB), Leveler (off by default), station options, Reticulum interfaces (ready to use; **+ Backbone interface**, **+ Local network**, or the config file by hand), identity (Copy key, Import, New), **Save backup...** / **Restore...** (identity, stations, favourites, chat hubs, settings in one file).
- **Screen off**: let the app run without battery limits (tap the yellow warning, or Settings > Battery settings), or Android slows it down and the audio skips.
- **RNode over Bluetooth** (LoRa) is experimental: it connects, but LoRa is too slow for music.

### Cardputer ADV

Pocket player for the M5Stack Cardputer ADV, over WiFi. From the [Releases](../../releases): `radio-lxst-cardputer-1.1-for-launcher.bin` for the bmorcelli launcher (SD > Install), or `radio-lxst-1.1-cardputer-flash.bin` to flash at 0x0 (esptool, M5Burner). Pick the WiFi and it plays: Player, Stations with favourites, Setup (server, buffer, Steady/High quality, themes, LED, Power save), About with update check. Volume up to 400%, the RGB LED shows the state (green = playing), `c` scans every station, `i` shows album, year and genre. Keys, LED colours and settings in the install guide.

## Terminal

Server (also fine on a headless box):

```
python radio_lxst.py --url https://example.com/live.mp3 --name "My Radio"
python radio_lxst.py --folder ~/music --shuffle --mix 5 --trim-silence --name "My Radio"
python radio_lxst.py --list-inputs
python radio_lxst.py --input "CABLE Output" --name "My Radio"
python radio_lxst.py --settings settings.json   # same setup as the GUI
```

Folder options: `--fade SEC` (fade in/out of each track), `--mix SEC` (crossfade, wins over fade between tracks), `--trim-silence` (cut the silence at start and end of tracks, and gaps longer than 20 s inside them), `--beatmix BEATS` (mix on the beat, see Beatmix below), `--loop-out`, `--loop-in`, `--loop BEATS`, `--loop-times N` (Beatmix loops), `--normalize LUFS` (same loudness for every track, -18 to -8), `--exclude SUBFOLDER` (leave a subfolder out, repeat for more; kept for that folder, `--ctl exclude` lists them, `include` takes one back).

Options: `--slots N` (max listeners at once, 0 = no limit), `--announce-every MIN` (default 120), `--no-lxmf`, `--lxmf-every HOURS`, `--gain DB`, `--ceiling DBFS`, `--no-limiter`, `--phone-any`, `--frame-ms 60|120`, `--identity FILE`, `--rnsconfig DIR`.

Same setup as the GUI: `python radio_lxst.py --settings settings.json` (options given on the line win). Relative paths in the file are taken from its folder. More stations at once: one settings file each, with its own `identity` (own Call ID and storage), started with `python radio_gui.py other.json` or `--settings other.json`. A second station on the same identity folder does not start.

Started with options only: `--ctl save settings.json` writes them all, with what commands changed since, to a file; start with `--settings settings.json` from then on and every command saves in it.

Control a running terminal station from another terminal on the same machine (everything the GUI does: on air, stop, announce, source, next, seek, playlist, folder options, volume, output, replies, log):

```
python radio_lxst.py --settings settings.json --ctl            # prompt, help lists the commands (full list below)
python radio_lxst.py --settings settings.json --ctl next       # one command
python radio_lxst.py --settings settings.json --ctl play 12
python radio_lxst.py --settings settings.json --ctl slots 5      # listener slots, live (0 = no limit)
python radio_lxst.py --settings settings.json --ctl audiocheck 5 # master out every 5 s (default 2), Enter or Ctrl+C stops
python radio_lxst.py --settings settings.json --stats          # statistics (also with the GUI station)
nc -U storage/ctl.sock                                         # Linux: same text commands with netcat
```

Use the same `--settings` (or `--identity`) as the station. Changes are saved in its settings file. The channel is local only: a Unix socket in the identity folder (owner only) on Linux and Mac, 127.0.0.1 with a token in `ctl.json` on Windows (send `auth TOKEN` first). The station prints all its addresses at start, `id` shows them again. `identity export FILE`, `identity import FILE|TEXT` and `identity new` work as in Settings (backup, then restart); terminal only, never by LXMF. Started with no source, it waits off air for one (`source folder PATH`, then `onair`). Only a station started from the terminal opens the channel (the GUI station has its buttons; `--stats` works with both). Plain text lines, so `nc` works too; `quit` leaves the station running, `shutdown` stops it.

<details><summary>All <code>--ctl</code> commands (same as <code>help</code>)</summary>

<!-- ctl-help -->
```
Station
  help [SECTION]             all of it, or one section: station source folder playlist output master lyrics page chat replies
  status                     what is on air, listeners, settings
  onair | start              go on air (on air: switch to the source set)
  stop                       go off air, listeners are cut off
  announce                   announce now (one every 10 min at most)
  id                         call ID and addresses
  identity                   addresses and the identity file
  identity export FILE       save it (FILE.txt = base32; relative = identity folder): keep it private
  identity import FILE|TEXT  use another one (raw, hex, base32, base64), the old one goes to identity_backups, restart
  identity new               a new identity, the old one goes to identity_backups, restart
  listeners                  who is listening, numbered for kick/ban
  kick N|CALLID              cut a listener off (can call again)
  ban N|CALLID | unban CALLID | banned   keep a listener out (banned = the list)
  restart                    restart the station: no new announce, the track on air goes on
  version                    this version, and the one on GitHub
  stats                      statistics, this run and all time, most played tracks, top listeners
  stats clear top            most played starts again from zero (the playlist keeps its play counts)
  log [N]                    last N log lines (default 30)
  follow                     new log lines as they come (Enter to stop)
  watch [S]                  status every S seconds (default 5, Enter to stop)
  audiocheck [S]             master out every S seconds (default 2): peaks, LUFS, limiter, normalize
  admin                      LXMF addresses that can send these commands by message
  admin add HASH | admin remove HASH   (set-admin HASH = admin add)
  remote                     what the remote control window may do
  remote shutdown on|off     let it shut the station down (terminal only, never by LXMF)
  web                        web control page: on or off, address, password set or not
  web on|off | web port N | web lan on|off   (lan = other computers too, else this one only)
  web password TEXT          its password (needed to turn it on); web logout = every browser out
  save FILE                  write all settings to FILE (start later with --settings FILE)
  shutdown                   stop the station and quit the program
  quit                       close this connection, the station keeps going
Source
  source                     the source set
  source url URL | source folder PATH | source input DEVICE
  source relay CALLID        relay of another radio-lxst station (radio_relay.py)
  relay                      relay: the origin, its state, the relay's own
  relays on|off              let Radio Relays put this station on air again (off by default)
  folders                    folders used before, numbered: source folder N (also remote and LXMF)
  inputs                     input devices
  switch                     put the source set on air now, listeners stay
  next                       next track (folder)
  seek M:SS                  jump in the track on air (folder)
Folder options (from the next track)
  shuffle on|off   fade on|off|SEC   mix on|off|SEC   trim on|off
  beatmix on|off|BEATS (8 16 32 64 128)   loop out on|off   loop in on|off
  loop beats 4|8|16   loop times 4|8|16
  jingles                    settings and the next one to play
  jingles on|off   jingles every N (1-99 tracks)   jingles order name|random
  jingles folder PATH        audio files played between the tracks (read again as they change)
  jingles show on|off        in the list as tracks (numbered, moved like them), or a clean list
  jingles fade tracks|short|none   in and out of a jingle: like the tracks, 0.3 s, or a clean cut
  jingles remove N           take out the jingle after track N, or skip the next one there
  jingles add N              a jingle at random from the folder after track N, in the list
  jingles minutes N          stream URL: a jingle every N minutes (1-240), the stream goes down under it
Playlist (TRACKS = numbers from list, 3-7, 2,5,9 or part of a name)
  list [FROM [COUNT]]        tracks, > = on air, ~ = mixing, * = played since start
  find TEXT                  tracks with TEXT in the name
  play TRACK                 play now (off air: goes on air with the folder)
  queue TRACKS               play after the track on air
  remove TRACKS              out of the list, files stay on disk
  clear yes                  empty the list (files stay, add the folder to get it back)
  move TRACKS up|down [N] | move TRACK to POS
  add PATH                   add a file or a folder from anywhere
  import PLAYLIST            add the tracks of a .m3u .m3u8 .pls .xspf .wpl .asx (skips URLs, missing, not supported)
  added                      files and folders added
  unadd N|PATH               forget an added file or folder
  exclude                    subfolders left out of the list
  exclude SUBFOLDER          leave a subfolder out (its name inside the folder, or its path), kept
  include N|SUBFOLDER        take a left out subfolder back
  unplayed TRACKS            clear the played mark
  reshuffle                  shuffle the list now
  sort KEY [desc]            KEY: name bpm len plays fresh last random
  bpm TRACKS                 analyse the BPM again
  check [all|stop|TRACKS]    broken files (silent parts, decode errors): not played, ! in list
  rescan                     read the folder again
  confirm on|off             ask before Play now / Next track changes the track on air (GUI)
Schedule (shows at set times, while on air)
  schedule                   the list and what is on / next
  schedule add DAYS HH:MM END PATH [SHOW NAME]   DAYS daily|mon-fri|sat-sun|mon,wed,...;
                             END HH:MM or "end" (when the file / every track of the folder has played)
  schedule remove|on|off N   schedule now N (start it now)   schedule stop (back to the station source)
  schedule put JSON          add or change a show (what the remote window sends; from afar only paths
                             in a known folder)
Output
  volume DB (-24..12)   limiter on|off   ceiling DB (-12..0)   normalize on|off|LUFS (-18..-8)
  show TEXT | show off       transmission name, before the track: "SHOW | track" (live)
  hide on|off                hide titles: listeners, chat, LXMF see only the show name
  name TEXT   slots N (0 = no limit)   quality steady|high (live)   phone60 on|off
  announce start on|off   announce every MIN (0 = off, min 20)   autostart on|off (GUI)
  lxmf on|off   lxmf every HOURS   lxmf admin on|off (commands by message from the admins)
  monitor on|off   monitor device NAME|default   outputs
Master out (before volume and limiter, live)
  master                     the chain and what it does now
  master on|off              the whole master DSP (limiter and normalize stay as they are)
  master presets | master preset NAME   a ready chain: Light Balanced Clear Modern Tape master Vinyl Soft Dance
                             Rock Ambient Talk CD quality Radio broadcast Streaming platform Multipurpose
  master lowcut on|off   master highcut on|off   (30 Hz, 20 kHz)
  master mono on|off|HZ (60..200)   bass in mono under HZ (default 120)
  master width PERCENT (0..200)   stereo width, 100 = as it is, 0 = mono
  master eq on|off | master eq PRESET | master eq G1 G2 G3 G4 G5 G6 G7   (60 150 400 1k 3k 6k 12k Hz, -12..12 dB)
                             presets: Flat Warm Bright Loudness Bass boost Voice Fix MP3
  master leveler on|off | master leveler target LUFS (-24..-8) | range DB (1..18) | speed slow|medium|fast
  master comp on|off | master comp PRESET (Gentle Radio Punchy Heavy)
  master comp thr DB | ratio N | attack MS | release MS | makeup DB   (any of them, one line)
  master comp bands 1|3      one compressor, or three bands (150 Hz, 3 kHz) with their own settings
  master mb PRESET (Gentle Radio Clear Loud) | master mb low|mid|high thr DB ratio N gain DB
  master deess on|off|DB (-50..-10)   de-esser threshold (default -30)
  master sat on|off | master sat DRIVE (0..100)
  master set KEY VALUE       one setting by name, VALUE as JSON (what the remote window sends)
  master save NAME [| DESC]  keep the chain on now as your own preset (in master presets)
  master export NAME [| DESC]   the chain on now as one line of text, to share
  master import TEXT|FILE    a shared preset: kept and put on air (FILE from the terminal only)
  master delete NAME         one of your own presets
Plugins (.py files in the plugins folder next to the settings)
  plugins                    each plugin: on or off, type, name, ms a frame, error
  plugins on|off NAME        one plugin on or off (audio plugins run after the master, before the limiter)
  plugins NAME               its settings and their values
  plugins set NAME KEY VALUE one setting (a number, on|off, one of its choices or a text)
  plugins apply NAME {JSON}  many settings at once: {"style": "Aurora", "seed": 42}
  plugins up|down NAME       order of the audio plugins
  plugins reload             read the folder again (new and changed files)
Lyrics (of the track on air)
  lyrics                     what the station found and where from, sent to players or not
  lyrics show                the whole text
  lyrics send on|off         players with Lyrics on get them from the station (not with hide on)
  lyrics again               look it up again (after adding a .lrc or a file in storage/lyrics)
  lyrics search [TEXT]       search LRCLIB by hand (no TEXT = the track on air), numbered
  lyrics pick N              use result N for the track on air, kept
Votes (likes and dislikes of the players)
  votes                      the track on air: likes, dislikes and who voted
  votes top | votes worst    most liked, most disliked (all time)
  votes on|off               players can vote (default on)
  votes clear all            forget every vote
Hearts and comments (of the players)
  hearts                     how many listeners gave the station a heart, the latest of them
  hearts clear all           forget every heart
  comments                   on|off, the latest 20 numbered (#N), on the station or on a track
  comments N                 the latest N (at most 200)
  comments on|off            players can give hearts and write comments (default on)
  comments del N             delete comment #N (players drop it too)
  comments clear all         delete every comment
Logo and covers (players show them as the station draws them)
  cover                      logo, effects, the cover on air, sent or not
  cover send on|off          send logo and covers to players (default on)
  cover logo PATH | cover logo name   a picture (png, jpg, gif, webp) or the station name with the icon (PATH from the terminal only)
  cover fx logo|track EFFECT   lkd, neon, dots, lcd, scan, ansi, original
  cover default PATH | cover default none   picture for tracks without one, else a grey record (PATH from the terminal only)
  art                          art plugin pictures: kept, backups
  art keep logo|cover [PLUGIN] keep the logo / cover the art plugin draws now (storage/covers/kept)
  art set logo|cover [PLUGIN]  keep it and use it now: logo, or cover of the folder on air
  art kept | art backups       the lists, newest first (N = number in the list, or the file name)
  art use N logo|default|folder   a kept one becomes logo, default cover or cover of the folder on air
  art delete N | art restore N    the old picture replaced by use goes to backups: restore puts it back
NomadNet page
  page                       page state, node address
  page on|off                serve it as a NomadNet node
  page announce MIN          minutes between node announces (default 360, min 60)
  page name TEXT | page name default   node name (default: the station name in capitals)
  page file on|off | page file PATH   also write it to a .mu file (PATH from the terminal only)
  page text TEXT             the About text (\n = new line), page text clear
  page colors NAME           Sunset Ocean Neon Forest Amber Rainbow Ice Mono
  page center all|header     centre the whole page, or only the header and the footer
  page stats on|off   page top on|off (most played)   page chat on|off   page auto|custom (custom = the page edited by hand)
  page ifaces                interfaces of the RNS config
  page iface NAME on|off [ADDRESS]   show one (TCP server needs its public address, host or host:port)
  page show                  the page as served
RRC chat room
  chat                       room state, hub, who is in, last lines
  chat on|off                join the room on the hub
  chat hub HASH              the RRC hub (rrc.hub address)
  chat hubs                  hubs saved and heard
  chat hub save|forget [HASH]   keep a hub in the list or take it out (no HASH = the hub set)
  chat room NAME | chat room default   room name (default: the station name, letters and digits)
  chat topic TEXT | chat topic default   topic (default: the station name)
  chat lock on|off           only the station changes the topic
  chat np off|track|MIN      now playing in the room: never, each track, every MIN minutes (min 5)
  chat greet on|off          a line when a listener tunes in
  chat cmds on|off           answer !commands in the room (!help lists them)
  chat say TEXT              write in the room as the station (/... = hub command)
Replies (LXMF autoresponder and RRC room lines)
  replies                    keys, + = custom
  reply KEY                  show it
  reply KEY TEXT             set it (\n = new line), reply KEY default = back to default
```
<!-- /ctl-help -->

</details>

Playlist at the `--ctl` prompt (paths with spaces in quotes):

```
list                          # numbered tracks, > = on air
add "/music/new album"        # a folder or a file from anywhere, the files stay where they are
add /music/one.mp3
remove 3-7                    # out of the list, files stay on disk
clear yes                     # empty the list, the track on air plays to its end
add /music                    # the playlist folder again: its tracks come back
import ~/mix.m3u              # the tracks of a playlist file (.m3u .pls .xspf .wpl .asx)
added / unadd N               # files and folders added, forget one
```

An empty list on air stays silent; a track added plays within 10 s.

`audiocheck` prints, for the last S seconds of what goes on air: peak L/R in dBFS, loudness in LUFS (3 s short-term, and over S) and dB RMS (3 s), volume, limiter (idle, or how much of the time it acted and by how many dB) and Normalize (target, loudness of the track on air, gain it gets, or off).

Player:

```
python radio_client.py <Call ID>
python radio_client.py --list 60      # wait 60 s for station announces
python radio_client.py <Call ID> --cmd status   # send a command, print the reply
python radio_client.py --scan 20      # every station in turn, 20 s each
```

Options: `--quality SHQ|STEADY|HQ|MQ|LBW|VLBW|ULBW|LORA`, `--buffer SEC`, `--volume DB`, `--device NAME`, `--nick NAME`, `--scan SEC` (from the Call ID given, or the first station by name). Each new track is printed with album, year and genre when the station sends them.

On Linux use `python3`.

## Using the GUIs

Server:
- **Input**: stream URL, folder or line input (pick the device from the list, **Refresh** after plugging one in). The folder is read with all its subfolders. **Fade in/out** (default 3 s), **Mix tracks** (crossfade, default 5 s, wins over fade between tracks) and **Remove gaps** change from the next track, also on air. **Beatmix** (experimental, not always in time: fine for fun, not for a real live show; 8 to 128 beats, default 32) tries to mix like a DJ when both tracks have a BPM: the next track starts on a bar of the one playing, stretched to its tempo (pitch kept, at most 8%), so the beats fall together: it comes up over the first half of the mix, the old one goes down over the second half; after the mix the new one slides back to its own tempo. Before each mix the start of the new track is test-rendered and its kicks lined up with the old one. **Loop out** repeats 4, 8 or 16 beats of the old track from the mix point, **Loop in** the first beats of the new one, 4, 8 or 16 times; then the new track goes on. **Next track** and **Play now** also beatmix, on the first bar 2 s or more ahead. Turned on while on air, it works from the end of the next track. While two tracks are mixed (Beatmix or Mix) the station progress bar blinks amber and both tracks turn amber in the Playlist. With Beatmix on, the Log gets one line per change of track (tempos, stretch, beats found, or why it fell back to Mix/Fade) and, after the mix, how far apart the kicks of the two tracks were heard; the same lines go to `storage/beatmix.jsonl`. Tracks without a BPM, or too far apart, get Mix or Fade. With Beatmix on, Remove gaps cuts only the start and the end of tracks with a BPM. With a folder the display shows a progress bar of the track (elapsed, time left and length under it, from ffprobe), the player shows it too, in time with what it plays. Click the station bar to jump in the track (not during a mix); a click at the very end lands just before the mix, to try mixes without waiting. With a stream or line input the box shows a scrolling text instead: `HTTP STREAM: name` (the stream icy-name, or the URL) or `LINE INPUT: device` on the station, `LIVE STREAMING: name` on the player (the stream name only, never the URL or the device). If the stream sends the track title (StreamTitle, read every 20 s) it is added: `Live streaming - title`, also in the player track line, status replies and on-air messages; otherwise plain `Live streaming`. **Switch now** changes source on air, listeners stay connected: the old source keeps playing while the new one connects (no gap), then they crossfade (Mix seconds, else Fade, else a quick cut).
- **Jingles** (Input, folder playlist only): a folder of jingles, one played every N tracks (1 to 99), **By name** in turn or **Random** (all of them once before one comes again). They mix or fade like the tracks (no beatmix), or pick **fade** short (0.3 s) or none: the jingle plays whole, after the track, are not marked as played, not counted in Stats and not said in the RRC room. The folder is read again as you add or remove files. **Show in playlist** puts them in the list as numbered ♪ tracks: drag them like any track, **Remove** takes one out (no new one in its place). The list holds as many ahead as the folder has jingles; a played one moves forward. Changing every N or the order places them again; off keeps the list clean.
- **Playlist**: the tracks of the folder set in Input (subfolders included), the one on air marked ▶. Drag a track or use ▲ ▼ beside the list to move it, **Queue next** puts it after the one on air, **Play now** (or double click) fades to it (if the station is off it asks, then goes on air; does nothing while a stream or line input is on air; with **Ask before changing track on air** it asks first, also for **Next track now**), **Next track now** skips to the next one, **Shuffle** and **Sort** (drop-down: title, BPM, length, plays, not played yet, last played, random) reorder the list once, **Rescan** reads the folder again (and the added ones). **+ Files** and **+ Folder** add tracks from anywhere: they stay where they are, only the playlist keeps them; **+ Playlist** adds the tracks of a playlist file (.m3u, .m3u8, .pls, .xspf, .wpl, .asx), skipping web links, missing files and formats the station cannot play (the Log says how many); **Remove** takes the selected tracks out of the list, the files on disk are not touched (a track of the folder comes back if you add it again with **+ Files**); **Clear** empties the list (asks first, files stay on disk), **+ Folder** on the playlist folder brings it back. **Played** marks the tracks aired since the station started (**Set unplayed** clears the mark), **Plays** and **Last played** are kept in `storage/played.json`, **Length** in `storage/bpm.json`. **BPM** is measured in the background, one track at a time (numpy only, cached in `storage/bpm.json`); **Detect BPM** measures the selected tracks again. **Check files** finds broken files (silent parts, like a download with lost pieces, or decode errors; in jingles only decode errors count, pauses between words are fine): they turn red with the reason and are not played, kept in `storage/filecheck.json` (only new or changed files are checked again; with tracks selected it checks those again). Changes work on air. Your order is saved in `storage/playlist.json` and used at every On air (also by the terminal server): new files go to the end, removed ones drop out. **Shuffle every round** in Input mixes the list again each time it starts over. **Search** (Ctrl+F) shows only the tracks whose name or folder has all the words typed, with their own numbers: select them (Ctrl+A = all) and Remove, Queue next or Play now; tracks are not moved while searching, Esc or ✕ brings the whole list back.

- **Schedule** (after Playlist): shows at set times, while on air. Each show has days, a start time, a file or a folder (optional shuffle) and a show name used as transmission name while it plays. At its start it crossfades in over the track on air. It ends at a set time, or when it has played (the file, or every track of the folder once). Then the station goes back to its own source: a folder goes on with the track after the one the show cut (that same track again if it had just started). **Start now** and **End show now** for a try; switching source by hand ends the show. Saved in `storage/schedule.json`. Terminal and LXMF: `schedule` commands (`schedule add` only from the terminal).

- **Theme** (top right): 20 looks (Classic, Dark, Light, Amber, Blue Night, Synthwave, On Air Red, Nord, Sepia, Matrix, High Contrast, Ocean, Sunset, 8-bit Blue, Ice, Forest, Pocket Green, Cyberpunk, Mint, XMAS with snow on the display), changed at once: listeners stay on. The player has it next to Your name.

![themes](screenshots/themes.png)

- **UI size** (after Theme, station, player and remote): 70% to 200%, everything grows or shrinks together (text, display, lists). **Auto** takes the size of the desktop (a 2560x1440 screen at 150% gets 150%). Changed at once, saved.
- **Spectrum** (**View** menu next to Theme, station and player): bar analyser of the audio on the display, 30 Hz to 22 kHz. Untick it to save CPU on a small PC or a Pi.
- **Waveform** (station, **View** menu): the shape of the track on air above the progress bar, played part lit; click it to jump in the track, like the bar. Worked out by ffmpeg in a second or two when the track starts (until then a thin line). Untick it for the plain bar.
- **Lyrics** (player, **View** menu, off by default): the words of the song heard, from [LRCLIB](https://lrclib.net). Only while the box is ticked: the player asks the station first (when it sends lyrics, over the same link as the audio, about 1-2 KB a track, compressed), then looks them up itself (artist, title and length go to lrclib.net). In the display (two rows under the bar: the line sung now and the next one) or in a window with the whole text (**WINDOW »** in the display, **In the display** in the window) or both (**Both**, kept for the next time); closing the window moves them to the display, only the **Lyrics** box turns them off. Tracks from a folder follow the song; a text without timing follows it by estimate (**~**), streams get the text going by. A translation after the original (an [English] header) is shown under each line. **Sync** -0.5 / +0.5 s if the lines come late or early (**− 0 +** in the display too). The timing comes from the LRCLIB users who uploaded the text: it follows the song only when their version is the one on air, while a live version, a remix or an edit with other timing will drift. With the right title and a well-made text the lines are spot on. **Search...** looks by artist and title by hand, **Use this one** keeps the choice for that track. Your own `Artist - Title.lrc` or `.txt` in `storage/lyrics/` comes first. Found texts are kept in `storage/lyrics_cache/`, misses are asked again after 3 days.
- **Logo and covers** (**View** menu: **Cover**, in station, player and remote): the station logo left of the name, the cover of the track on air left of waveform and bar. The station draws them with an effect and the players show them as they come: **LKD blue** (the blue pixels of a Pioneer car stereo, with a light passing), **LKD neon**, **Dot matrix**, **LCD**, **Scanlines**, **ANSI art**, **Original**. Logo: a picture (png, jpg, gif also animated, webp) in Settings **Picture...**, or the station name with the radio-lxst icon (**Use the name**, the default). Covers: your own picture in `storage/covers/tracks` (named as the track), else the picture inside the file, else yours in `storage/covers/folders` (named as the folder), else `cover.jpg`/`folder.jpg` beside it, else one saved by **Fill tracks without cover** (`storage/covers/filled`), else the **Default cover** of Settings, else a grey record. Hidden titles send folder, filled and default covers only (a track's own picture could tell it); streams and live input show the logo only. Each picture travels once (a few KB, an animated logo up to about 60 KB) and the player keeps it in `storage/covers_cache`; **Send logo and covers to players** off for slow links. A relay shows the origin's. Click (tap on Android) the logo or the cover for a bigger view: the station draws a 256 px version only when asked. `--ctl cover`, `cover send on|off`, `cover logo PATH|name`, `cover default PATH|none`, `cover fx logo|track EFFECT`.
- **Like / Dislike** (player, thumbs next to Restart): vote the track you hear, the counts of all listeners beside them. One vote per listener per track, all time: the same thumb again takes it back, the other changes it. Works with hidden titles too: the vote goes to the track on air. On a relay the votes go to the origin and the counts are the origin's. The station keeps them with the listener name in `storage/votes.json` (**Stats**: most liked, **Clear likes** forgets them all; Settings **Votes** to turn them off, also in the remote; `--ctl votes`, `votes top`, `votes worst`, `votes clear all`). Players older than 1.0 and phones cannot vote.
- **Heart and comments** (player, after the thumbs): the heart says you like the station (one per listener, tap again to take it back), the number is all its hearts. The speech bubble opens the comments: on the station (always there) and on the tracks, each one with who wrote it, when and where; tick **On the track playing now** to write on the track, untick it to write on the station (300 characters). The bubble says **new** when comments came since you last looked. Only what changed travels: the window asks for the comments written after the last one it has. On a relay they go to the origin and its listeners read the same comments. The station keeps them in `storage/hearts.json` and `storage/comments.json`; `--ctl comments` lists them, `comments del N` deletes one, `comments off` turns hearts and comments off. Station tab **Social**: comments above, likes and hearts below (drag the line between them, kept); select a comment and **Delete selected** (spam), **Clear** (two clicks), hearts and comments on/off.
- **NomadNet page** (player tab **NomadNet**, Android: the page button after the speech bubble): the NomadNet page of the station you listen to, drawn as NomadNet shows it; tap or click a link to copy it. The station sends it over the listening link, no NomadNet node to add; through a relay it comes from the origin. A station without this (older version) is asked on its own NomadNet node, same identity. Page off: **Radio Station NomadNet Page Not Available**.
- **Lyrics** (station and remote, **View** menu): the same display rows and window for the track on air. The station finds them like the player: the track's own `Song.lrc` or `Song.txt` next to the audio file, `storage/lyrics/`, then LRCLIB. **Send lyrics to players** (Settings, off by default) gives them to the players that ask, over their link only, nothing goes on the network; never with **Hide titles**, which says so. Live streams only when the stream sends a real artist - title. `--ctl lyrics` shows, sends and searches them.
- **List columns**: Listeners and Stations fit their content; drag a column edge to set your width (kept), double click the edge to make it fit again. In the Playlist Track fills the window until you drag it: then it keeps your width, even wider than the window (the list scrolls sideways); hover on a cut title to read it whole. Long lists show a scrollbar.
- **Stations order** (player): favourites (on or off air), then stations on air, then stations off air; subscribed first, then the others, each by name. A thin line closes the favourites.
- **Unofficial builds** (player): stations that send a version that is not a plain radio-lxst number (like `0.9.0-rs`) stay out of the list, Next and Random; the Log names each one once. `"show_unofficial": true` in `client_settings.json` shows them.
- **Forget stations off air** (player, on by default, 6 hours): stations off air or silent for longer leave the list, so no more status and path requests go out for them; favourites, subscribed stations and the one playing stay. A new announce lists them again. A station not heard for 6 hours (no announce, no answer) shows off, "not heard"; one you cannot tune in shows "no reply" and is asked again.
- The player keeps its window size and place.
- **Display meters**: L/R peak meters in dB (-48 to 0 dBFS, every audio frame counted), amber line = limiter ceiling. VOL in dB, LIM = limiter gain reduction now in dB, OUT = loudness on air in LUFS (3 s), below it in dB RMS (3 s, no weighting: a different scale, usually 1-3 dB under the LUFS), then dBFS pk = the highest peak of the last 1.5 s, the number of the VU peak line. Frequencies under the spectrum, dB at its left (bar level, 0 = loud); yellow caps = peak of each bar (1.5 s), dashed line = limiter ceiling (station); GR = limiter gain reduction strip (full = 12 dB). The waveform is drawn at the level going on air (volume and Normalize included): dashed line = limiter ceiling, amber = peaks the limiter will hold, red ticks above = where it acted.
- **Edit** (next to Theme, station, player, remote and web control page): theme editor. Start from a theme, then take the colours, fonts, progress bar and effect from different themes, change any colour (**Randomize UI** for new backgrounds, **Randomize texts** for new text colours that read well on them, **Randomize** for everything), and save it with a name (Custom1, Custom2...). Every change shows at once on the whole window (on the phone on the editor and its display preview): **Save and use** keeps it, **Close** goes back. Custom themes show in the Theme menu of all three windows and are kept in `custom_themes.json`. **Export** saves a theme to a file to share, **Import** loads one (or a whole `custom_themes.json`) after checking it is a valid theme. **Copy** puts the theme on the clipboard as text, **Paste** loads a copied one. Share yours in [Discussions > Themes](https://github.com/fr33n0w/radio-lxst/discussions/categories/themes): Copy, then paste it in the form with a screenshot. 20 progress bars (classic, leds, pixel, neon, chars, wave, candy, dots, slider, gradient, steps, ecg, ascii, tape, vu, fire, sine, dash, blocks, comet) and 20 effects (rain, grid, glitch, lamp, bubbles, stars, scanlines, fireflies, aurora, notes, vinyl, drops, confetti, radiowaves, lightning, eq, dust, blizzard, radar, sparkles), also for **Randomize**.
- **Effects** (station and player, **View** menu): the progress bar takes the style of the theme: LED segments (On Air Red, Amber, Sepia), 8-bit blocks (8-bit Blue, Pocket Green), neon tube (Synthwave, Cyberpunk, Sunset), falling glyphs (Matrix), water (Ocean, Ice, Blue Night, Forest), candy cane (XMAS); the other themes keep the plain bar. Some themes also get an effect behind the display: digital rain (Matrix), sun and grid (Synthwave), glitches (Cyberpunk), glowing lamp on air (On Air Red), bubbles (Ocean), snow (XMAS). Untick it for the plain bar and no effects.
- **Settings**: station name, **Transmission name** (show or playlist on air, changed live: players, status replies, page and chat see `NAME | track`; empty or **Off** = just the track; terminal and LXMF: `show TEXT`, `show off`), **Hide titles** (players, status replies, `!now`, LXMF and the page show only the transmission name, `!last` and `!top` too; with no transmission name `!now` and `!last` give no answer, the tab warns; `hide on|off`), quality, announce on air and every N minutes (20 at least), go on air at start. One announce every 10 minutes at most, Announce now included: one asked sooner waits for the 10 minutes and goes out if the station is still on air. Stop asks for confirmation, then sends no announce. **Next track now** (after Stop) skips to the next track of the folder on air, like the one in Playlist: it asks first when **Ask before changing** is on. **Restart** (last button) asks too, then opens the station again without a new announce: listeners are back in a few seconds. **LXMF**: autoresponder and subscriber messages on or off, LXMF address announced every N hours (1 at least, default 3), admin commands by message on or off. **Identity**: Call ID, LXST, LXMF and NomadNet addresses (click to copy). **Export...** saves the identity file (a .txt name = base32 text), **Copy base32** puts it in the clipboard: keep both private. **Import...** (file) and **Paste** take raw, hex, base32 or base64; **New** makes a fresh one. Each asks first, saves the old identity in `identity_backups` next to it and restarts the station: new Call ID and addresses, announce stamps made again (a few minutes, in the background).
- **Replies**: two sections. **LXMF messages**: what the station answers to each command (help, info, status, subscribe, unsubscribe, any other message, the on-air message). **RRC chat room**: the answers to the room commands and the lines the station writes there (now playing, listener tuned in with `{who}`, on air, restarting, off air), one line each. Placeholders like `{name}`, `{listeners}`, `{now_playing}` are filled when sent; `{track_info}` adds ` | Album (Year) - Genre` of the track on air, `{album}`, `{year}`, `{genre}` one each (only from the file tags, never from the file name; nothing with Hide titles); `{page}` adds the NomadNet page line while the node is on. Empty or **Default** = the built-in text. `link` and `!link` are fixed: they always send the addresses and the link to this repo. Saved in `storage/replies.json`, used by the terminal server too (`reply rrc_now TEXT`).
- **NomadNet**: a page that presents the station, header and footer centred (or all of it, **Centre the whole page**): the name in big coloured letters (8 colour sets), Radio status with ON AIR or OFF AIR, the track, listeners, your About text, how to listen (Call ID, players, LXMF link, the RRC chat room and hub if on, **RRC chat** to hide it, a link to the page itself), the stats (most played only if you tick it) and the GitHub links, visits today and in all at the bottom. Pick the interfaces of your Reticulum config to list (hosts the station connects to, TCP server with its public address, RNode with its radio settings) so listeners can reach the station in one hop. **Serve the station page as a NomadNet node**: a node on the station identity, page made fresh at each visit (30 a minute at most); announced every 360 minutes by default (60 at least), on air or not, one more stamp at the first start (made in the background, the tab shows it, then the node announces once). **Node name**: empty = the station name in capitals. **Also write it to a file**: a .mu every minute for a NomadNet node of yours. **Preview** shows it, **Edit page...** lets you write your own (ASCII header, anything): placeholders like `{now}` or `{listeners}` keep it live, saved in `storage/page.mu`; **Use the automatic page** goes back. Terminal and LXMF: `page` commands (`help` lists them).
- **Stats**: this run and all time: running and on-air time, listens, different listeners, peak, listening time, radio-lxst players and phones, tracks played, data sent, subscribes, messages, plus the most played tracks (**Clear most played** starts them again from zero, here and on the page) and the **Top listeners** under them (listening time, all time, only listeners who sent a name: the same list as `!toplisteners` in the room). Saved every minute in `storage/stats.json`, counts only (listeners are told apart by a salted hash, no names). The same table with `--stats` or `stats` at the `--ctl` prompt; with the GUI station running `--stats` shows the all-time totals of the last save.
- **Listeners**: who is tuned in (with the name from their LXMF announce, when known, (admin) after it for an admin, and a ✓ in Sub if subscribed), the app in Client (radio-lxst with its version, phone for Sideband/Columba/rnphone, older client for radio-lxst 0.7 or rBrowser), quality, time, kbit/s. Right click: copy, Kick, Ban.
- **RRC Chat**: the station joins a room on an RRC hub (rrcd) and stays in it, so listeners chat together with rBrowser2 or any RRC client. Pick the hub from the list (hubs heard announcing, plus the ones you **Save**) or paste its address. The room is named after the station (letters and digits) unless you type one. The first time the station founds and registers the room, then sets its topic (empty = the station name); **Lock the topic** = only the station changes it. If someone else already owns that room, the tab says so: pick another name. Messages show in the tab, write below and press Enter (`/` = hub command). Optional: **Now playing** in the room at each track or every N minutes, a line when a listener tunes in (only with someone in the room). The station says in the room when it goes on air, restarts or goes off air. **Answer !commands** (the topic then ends with "| !help for commands"): anyone in the room can write `!now` (or `!track`, `!np`), `!last` (tracks before), `!status` (or `!uptime`), `!listeners`, `!toplisteners` (or `!fans`: who listened longest, only listeners who sent a name, all time, kept in `storage/top_listeners.json`), `!stats`, `!top` (most played, only with **Most played** on in NomadNet), `!info`, `!link`, `!page` (NomadNet page), `!help` and the station answers in the room (one every 3 s per user, 20 a minute in all, past that a "try again in N s" once; no subscribe, that stays on LXMF, and no admin commands). Who is in the room and how many are on the right. **Text size** sets the size of the chat text (11 by default, the same in the player); the chat colours stay readable in every theme. The room is on the NomadNet page and in the `info` reply. Needs `cbor2` (in requirements.txt). Terminal and LXMF: `chat` commands.

- Volume and limiter work live; the display shows how much the limiter pulls down.
- **Normalize** (folder only): every track is brought to the same loudness, -18 to -8 LUFS (-14 like streaming services, -8 for a hotter master). The loudness of each track is measured in the background with the BPM; it changes from the next track. Quiet tracks are raised at most 12 dB, the limiter holds the peaks, so near -8 the result can stay a little under the target. OUT on the station display shows the loudness going on air (LUFS short-term, 3 s, K-weighted like the track measure) to check it. The Gain dB column of the playlist shows what each track gets; Volume is added after, so -11 with Volume -1.5 lands near -12.5.
- **MASTER OUT** (last tab): the final polish of the stream, live, before Volume and the limiter: **Low cut** 30 Hz and **High cut** 20 kHz, **Mono bass** (the bass under 60-200 Hz in mono: tighter, better on phones) and stereo **Width**, a 7-band **EQ** with presets (Warm, Bright, Loudness, Bass boost, Voice, Fix MP3) and its curve, a **Leveler** (slow AGC: brings the last 3 s to a target loudness, so loud and quiet tracks end up alike; it holds in pauses and fades), a **De-esser** for sharp S sounds, a **Compressor** with one band or **3 bands** (under 150 Hz, up to 3 kHz, above) with presets or your own settings and their gain reduction, a light **Saturator**. Limiter and Normalize are here too. Not sure what all this does? Pick a **Preset** for the whole chain (Light, Balanced, Clear, Modern, Tape master, Vinyl, Soft, Dance, Rock, Ambient, Talk, CD quality at -10 LUFS, Radio broadcast and Streaming platform at -14, Multipurpose): light touches, measured on real tracks so they land on their loudness without pushing the limiter. **Master DSP** (in the tab and as a button after Restart) turns the whole chain off and on live, limiter and normalize stay as they are. **Presets** row: **Save** keeps the chain on now as your own preset, **Export** / **Copy** share it as a file or text, **Import** / **Paste** take one (checked, values kept in range) and put it on air, **Delete** removes your own; kept in `storage/master_presets.json`. All off by default; `master` at the `--ctl` prompt and by LXMF does the same.

- **Remote control...** (top left), or `python radio_gui.py --remote [CALLID]` (`remote-gui.bat`) with no station on this PC: the station window for a station running elsewhere, terminal or GUI, over Reticulum. Same display (spectrum, waveform, meters, click on the bar to jump; **MONITOR** in it calls the station like a player to hear what goes on air, Steady packets, about 28 kbit/s like a listener, not on LoRa; right click: output device and its volume), the buttons, volume, limiter and normalize, Listeners with Kick and Ban, **RRC Chat** (the same tab as the station: room settings, the room, write in it as the station; its data travels only while the tab is open), **Input** (stream address, a folder the station used before, input device, folder options, Switch now), **Playlist** (the station list with play now, queue, move and drag, remove, sort, search, Check files; tracks are added on the station; the list travels compressed only when it changes, about 22 KB for 1000 tracks), **Schedule** (shows at set times; from afar a show plays a known folder of the station, or a file or folder inside one), **Settings** (name, live with an announce, slots, transmission name, Hide titles, quality, announces, monitor, LXMF, send lyrics, votes; the identity is only shown, export, import and new stay on the station), **Replies**, **NomadNet** (page settings and Preview; Edit page by hand and the file path stay on the station), **Stats** (with most liked), **Social** (hearts, comments, likes: delete and clear), **Plugins** (on and off, order, settings, Reload; the files are added on the station), **MASTER OUT** (the same tab as the station with its presets, saved on the station; it scrolls when the window is low), **Lyrics** (what the station finds, also when it sends none), the station Log, and a **Console** for every `--ctl` command but the terminal-only ones (shutdown, identity, paths, admin), with the same **Commands** list as the player Admin row. **FOLDER** puts on air one of the folders the station used before (`folders`), never a path typed from afar. The buttons name the station they act on (Stop station, Restart station, Shut down station); after a Restart the window says the station is restarting and reconnects by itself. **Shut down station** works only if the owner allowed it: `--ctl remote shutdown on` on the station, or the box in Settings of a GUI station; a station run by systemd with Restart=always comes back by itself. It uses the player identity: the station must list the player LXMF address as admin (shown at the top, `--ctl admin add HASH` or Set admin). Pick the station by its Call ID, the last ones are kept in `remote_settings.json`. Every 0.4 s, slower on LoRa.
- **Web control**: the remote control in a browser, from the station itself. Off by default: Settings > Web control (GUI) or `--ctl web password TEXT` then `--ctl web on` (terminal). Port 8580, this computer only unless **From other computers too** (`web lan on`). Password always needed, wrong ones block the address for 60 s. Same commands and limits as the remote control. Only a page that reaches the station as `127.0.0.1` (same computer or SSH tunnel, not through a web proxy) may also add files, folders and playlists, pick a new folder and set the logo; from elsewhere copy new music into the folder on air and press **Rescan**. Using it from another place:
  - **Same computer**: `http://127.0.0.1:8580`.
  - **Home network**: turn on **From other computers too**, open `http://STATION-IP:8580`.
  - **Server far away (VPS, headless)**: leave it on this computer only and use an SSH tunnel: `ssh -L 8580:127.0.0.1:8580 user@server`, then open `http://127.0.0.1:8580` on your PC. Encrypted, nothing opened in the firewall, and the page counts as the station's own computer.
  - Not on a public IP: the page is plain HTTP, password and login travel unencrypted. HTTPS proxies (Apache, nginx) are not supported. Without SSH use the remote control over Reticulum.

  Headless station: `--web-password` sets the password and turns the page on. Display, buttons and every tab of the remote control. **MON** on the display plays what goes on air in the browser, up to 4 browsers at once (PC and phone together): pick the quality players hear (High, Medium, Low, Minimum) and the volume next to it. The audio comes about 3 s after the station (the status line shows it); about 80 kbit/s whatever the quality. CPU and RAM of the station at the bottom right. Themes as in the windows (progress bar, effect, fonts; **Effects** in View), **Edit** next to Theme: the same theme editor, the themes saved on the station for its windows and every web page; Import and Export as files of this browser.

- **MON** on the display: hear what goes on air on this PC (choose the device in Settings > Monitor).
- Meters have a dB scale; the amber line is the limiter ceiling.

Player:
- Double click a station to listen. Click the ☆ at the start of a row (or right click > Add to favourites) to star a station: favourites stay at the top of the list. **Refresh** asks the stations for their state now, one at a time (favourites and those on air first): the line over the list shows which one and how many, **Stop** ends it. **Quality** is what the station streams (High = 60 ms packets, Steady = 120 ms); on the station you listen to, **Receiving** shows what you get (Opus profile, packet length) and **kbit/s** the rate, like the station Listeners tab. "Play last station at start" resumes on launch. **Next** and **Random** switch to another station on air (Next goes by name, never the one playing). **Scan** (or the key **c**) plays every station of the list in turn (also those off air), for the seconds in the list next to the button (10, 20, 30, 60) counted from when the audio starts; a station that does not start in 15 s is skipped. **Next** while scanning skips to the next one at once and the scan goes on; Scan again, Stop, Play, Random or a station from the list end it. **Mute** silences the audio and keeps the station connected. **Restart** closes the player and opens it again the same way it was started. Double click the volume slider for 0 dB (the mark under it). Click the track row of the display to show album, year and genre after the title (when the station sends them), click again to hide them. **Save station** puts the Call ID typed in the list without listening (a station seen on a map whose announce never reached you): its name and state are asked at once. **My stats** (today and all time, in `storage/my_stats.json`, never track titles): listening time, listens, longest listen, tracks heard (a count), stations listened and seen, audio dropouts, and the stations you listen to most. "Retry on hang up" (on by default, `--reconnect` in the terminal player) tries 3 times when the station closes the call (at once if it announces again), then shows it offline.
- Buffer: more seconds = fewer dropouts on slow paths. **DROPS** counts the times the buffer ran empty (network); **CARD** the times the sound card ran dry with audio still in the buffer (PC too busy). From 0.9 stations, a packet lost on the way (LoRa, a busy link) is filled by the Opus decoder, so the buffer keeps its size instead of shrinking; the Log counts them as lost packets filled.
- **Leveler** (next to buffer, on by default; `--leveler` in the terminal player): every station at about the same loudness (-16 LUFS, at most 12 dB up or down, slow, never into the peaks of the last seconds).
- Your name: sent to the station inside the call, shown in its listener list. Empty = `Radio-LXST Client #xxxx` (start of your identity hash).
- **RRC Chat**: when the station you listen to has a chat room, the tab shows "NAME chats in #room on the hub ..." with **Join**: press it to enter the room. The player never joins by itself, at start the chat is off (hub and room stay saved). **Chat on RRC** with a hub and a room of your choice works for any other room. **Nick**: empty = Your name. Who is in the room and how many are on the right, write below and press Enter (`/` = hub command). **Text size** as in the station (11 by default). Same identity as the player, needs `cbor2`.
- **LXMF Commands**: pick a station and press help, info, status, link, subscribe or unsubscribe; the replies show below. They go over LXMF from the player identity (its LXMF address is at the bottom of the window, click to copy: the one a station adds with Set admin) to the station's LXMF address, shown in the list. On-air messages reach the player while it is open: they show in the status bar and the Log for a while, and in LXMF Commands. The tab and the Sub column of Stations show if you are subscribed. **Clear** empties only the replies shown, the subscription stays (`storage/subscriptions.json`). The first start makes the announce stamp of the player's LXMF address in the background (STAMP on the display, a few minutes, once): the command buttons are grey until then. **Announce** (next to Clear) sends the player's LXMF announce, so stations learn its key: once every 10 minutes at most. **Admin**: a station that adds your player address with Set admin tells it so, and an Admin row shows at the bottom for that station: type a command or pick one with **Commands** (the list covers the replies, Esc closes it; a word in capitals, like TEXT or TRACK, is selected to type over), then Enter or Send.

- If the first path is stale the player drops it and asks for a fresh one, then gives up. If the station is lost while playing (no audio for 20 s) it redials after 15, 30, 60 and 120 s; a station that stops on purpose is not redialed.

Line input, for example from an SDR program:
- Send the SDR audio to **CABLE Input** (VB-Audio Virtual Cable) and choose **CABLE Output**, or
- leave it on the speakers and choose **Loopback: <your speakers>**: everything the PC plays goes on air.
- On Linux the PulseAudio/PipeWire monitor sources work as loopback.

Both windows check GitHub at start and every 12 hours: when a newer version is out, a bar above the status line says so, click it to open the repo. Nothing is installed by itself. The version is in the window title, and the About tab shows it with the repo link and a fresh update check. If the shared Reticulum instance (rnsd or the app running it) goes away, a red bar says so (green for 5 s when it is back) and the station badge blinks WAITING; the station stays on air and is back on the network as soon as the instance returns. Loss and return are written in the log, terminal versions too. The terminal server and player write the same notice in their log.

Addresses are copied with a click: the CALL ID line on the display, the addresses in Settings, right click on a station or a listener.

## Plugins

Small Python files that add effects, visualizers or actions, in station and player (tab **Plugins**). The `plugins` folder next to the settings gets the examples the first time; **Open folder** shows it; new examples of a new version are added there too (one you deleted does not come back). A file saved, added or removed there is loaded by itself in a second, no restart (**Reload** does it by hand).

- **On / Off** (or double click, Space): one plugin. **Settings...** (or Enter): its settings in a window. **Up / Down**: order of the audio plugins.
- **Audio** plugins: in the station after MASTER OUT, before volume and limiter (every listener hears them); in the player only what you hear.
- **Visualizers** (player only, one at a time): **Visualizer in** window (double click or F11 = full screen, Esc back) or display (in place of the spectrum: click it to open it in the window, closing the window brings it back). The window runs on the graphics card (OpenGL, [pyglet](https://pyglet.org)): sharp and smooth at any size. Without OpenGL it falls back to a plain window ( forces it).
- **GPU visualizers** (Kaleidoscope, Fractal): drawn whole by the graphics card, in the window and in the display (needs OpenGL).
- **Events** plugins: called when the track changes, like `now_playing.txt` for OBS.
- **Cover art** plugins (station, one at a time): draw the logo when the station has no picture and the cover of each track without its own (in place of the default cover and the grey record). **Cover maker**: 22 styles (Gradient, Bauhaus, Synthwave, Waves, Marble, Mosaic, Vinyl, Rings, Aurora, Peaks, Galaxy, Plasma, Stripes, Contour, Spiral, Tiles, Kaleido, Skyline, Equaliser, Halftone, Sunburst, Glitch) or Random, colours from the name or one of 19 palettes (Warm, Cool, Neon, Sunset, Ocean, Gold, Vaporwave...), one cover per folder, track or station, title, folder or station name written on it, in a frame (Box, Rounded, Circle, Banner, Ribbon, Brackets, Underline, Stamp, Double, Hexagon, Ticket, Neon tube, Film, Plaque or Random), with a **Finish** (Vignette, Scanlines, Light leak, Dots, Worn, Duotone); the same name always gets the same picture. **Draw**: logo and covers, logo only or covers only; **Use on**: missing pictures, or every picture (also over the real ones: they stay on disk and come back when it is off); **Fill tracks without cover**: the cover drawn when a track without one goes on air is saved in `storage/covers/filled` (for the track with one cover per track or the title written on it, else for the folder; the track's comes first) and stays the same when the look changes (delete the file to draw it again). Its Settings window (web control: **Cover studio...**) works on a preview: **Randomize** draws another look, **Back** returns to the one before, and nothing changes on air until **Apply** (**Discard** drops the changes, closing the window too). The preview shows logo and cover through any display effect; **Keep logo** / **Keep cover** save the previewed ones in `storage/covers/kept`, **Set logo** / **Set cover** also put them on air at once (cover: of the folder on air), **Kept** puts one to use as logo, default cover or cover of the folder on air (the picture it replaces goes to `storage/covers/backup`, **Restore** puts it back). `--ctl art`.
- **Telegram now playing** (station): posts each track to your channel or group. Token from @BotFather, chat = `@channel` or the chat id (the bot admin of the channel, or in the group). With titles hidden only the show goes out.
- A plugin that fails or takes too long goes off by itself, with its error in red. The radio keeps going.
- **A plugin is a Python program** and runs with your rights: install only plugins you trust, read the file first. Plugins come only from that folder: nothing downloads them, and admins by LXMF or the remote window can turn them on or off and change their settings, never add or change their files. Settings named token, password, secret or key are hidden in the station log.

| | |
|---|---|
| <a href="screenshots/station_plugins.png"><img src="screenshots/station_plugins.png" width="420" alt="Station plugins: Reverb on, Cover maker drawing"></a><br>Station plugins: Reverb on, Cover maker drawing | <a href="screenshots/cover_studio.png"><img src="screenshots/cover_studio.png" width="420" alt="Cover maker settings and preview"></a><br>Cover maker settings and preview |

Examples: Saturator, Stereo width, EQ 3 bands, Reverb, Vinyl noise (record crackle, hiss and rumble in the silences, or always), Station ID (station: every N minutes says the radio name over the music, the music goes down under it; text to speech with the voices of Windows (those added in Settings > Speech too), espeak-ng on Linux, say on macOS, or a file of the jingle folder; phrases one at a time or in turn, fixed ones and your own (split by |) together; echo and reverb on the voice), Now playing, Play log (station: each track aired in a monthly or daily CSV/TSV of the plugins folder, with date, time, seconds aired, artist, title, composer, album and listeners from the tags, for the music rights reports; check it before sending it on), Track notification (player: desktop notification at each track; Linux needs notify-send), Bars, Scope, Waterfall, VU meters, Stars, Cover pulse, Christmas, Milk, Kaleidoscope, Fractal, DJ Buddy (a little DJ walking on the spectrum: hops on the kicks, shouts DJ lines and your own, says the track on air; display only).

New plugins: ask in [Discussions > Plugin requests](https://github.com/fr33n0w/radio-lxst/discussions/categories/plugin-requests). Every plugin included in radio-lxst is checked before it goes online; a plugin made from a request credits who asked, in its description and in the list above. You can also make and share your own, under any license you like: read the examples and take ideas from them, but write your own code (using the plugin interface, its function and setting names, is fine). Share yours in [Discussions > Plugins](https://github.com/fr33n0w/radio-lxst/discussions/categories/plugins).

A plugin is one `.py` file:

```python
NAME = "Gain"
KIND = "dsp"                       # dsp, vis, general or art
ABOUT = "Louder or softer."
PARAMS = {"gain": (-12, 12, 0, "dB")}  # (min, max, default, unit), True/False, ["choice", ...] or "text"

def process(block, rate, p):       # block: float32 (frames, 2), -1..1
    return block * 10 ** (p["gain"] / 20)
```

A cover art plugin has `logo(name, px, p)` and/or `cover(info, px, p)` (info: station, title, folder, path) giving a picture (px, px, 3) 0..255 (None: the usual picture), and may call `draw_text(img, text, size, y, colour)` (DejaVu Sans Mono, a font file, or the pixel letters) and `text_box(...)` (where that text goes, to draw a frame first). A visualizer has `draw(img, a, p)`: `img` is a numpy picture (height, width, 3) to paint, `a` the audio (`a.bands` 32 bands 0..1, `a.wave`, `a.level`, `a.bass`, `a.beat`, `a.t`, `a.track`, `a.station`, `a.cover` = the cover or logo as a picture, or None); `PLACE = "display"` keeps it in the display, never a window. An events plugin has `event(name, info, p)`. A GPU visualizer has `SHADER`, GLSL in Shadertoy style (`mainImage`), with `iTime`, `iResolution`, `uLevel`, `uBass`, `uBeat`, `band(i)`, `wave(x)` and each setting as `p_KEY`. The examples show the rest, and the [appendix](#appendix-writing-a-plugin) walks through one.

## Radio Relay

Puts another radio-lxst station on air again as a station of its own: more slots than the origin has, or the same radio on another network. `relay-gui.bat` or `python radio_relay.py` opens a small window: the origin's Call ID, your part of the name, slots, quality, **Start relay** / **Stop relay** / **Restart relay**, "Start the relay when this window opens", **Monitor** (hear what the relay puts on air, on this PC), the state of both and the log. Without a window: `python radio_relay.py --headless CALLID` (the Call ID is kept for the next time), commands with `python radio_relay.py --ctl` (`relay`, `status`, `listeners`, `stop`, `onair`, `name`, `slots`...).

![Radio Relay](screenshots/relay.png)

- Only stations that allow it: **Allow relays** in the station Settings (or `--ctl relays on`, also in the remote), off by default. A station that does not allow relays sends the relay away ("station relay not allowed"); the relay asks again every 5 minutes, and is cut off if the station takes it back.
- The name is `Your part: Origin name (RELAY)`, or `Origin name (RELAY)`: the origin's name comes from the origin and cannot be changed.
- It listens to the origin like a player (one slot there, about 56 kbit/s down) and codes the audio again for its own listeners, who pick their quality as on any station. Track, progress bar and show come from the origin. Likes and dislikes of its listeners go to the origin, one vote per listener as if they listened there.
- The origin goes off air: the relay goes off air too, and back on by itself when the origin plays again. **Stop relay** keeps it off and hangs up on the origin.
- Its own folder `relay/` (settings and identity, so its own Call ID): a station on the same PC is not touched. Closing the window asks whether to shut the relay down or leave it running.

## lrctool

Lyrics for your tracks, saved next to them as `Song.lrc` (timed) or `Song.txt` (words only). The station reads these files before LRCLIB, and picks up a changed one within a few seconds. `lrctool-gui.bat` or `python lrctool.py` lists the station's tracks (or **Folder...**, **Playlist...**). The **Lyrics** column shows `synced`, `text` or `-`.

![lrctool](screenshots/lrctool.png)

1. **Find on LRCLIB**: the selected tracks, or all those without lyrics. Tracks with no artist in their tags or file name are only kept when LRCLIB's artist is in their folder names.
2. Click a track and check it: **Play**, **Stop**, **-5 s / +5 s**, or click the bar to jump. Wrong words: **Clear here** deletes the file (asks first).
3. Not on LRCLIB: write or paste the words, one line each, then **Save** (makes `Song.txt`).
4. To time it, tick **Sync mode** and press **Play**. Press Space (**Stamp**) as each highlighted line starts. Backspace (**Back**) undoes the last line, a click on a line plays from there, **Times -0.1 / +0.1** moves all the times, **Clear times** removes them. Then **Save** (makes `Song.lrc`).
5. A station on another computer: pick its Call ID under **Station** and **Connect** (you must be its admin, as for the remote control). The **Station** column shows what it has (`?` = not paired: **Match...**). **Send to station** sends the selected tracks, or all those it lacks. **Clear on station** deletes the station's file (asks first). Only tracks in its playlist.

In a terminal: `python lrctool.py list|fetch [FOLDER|PLAYLIST]` (`fetch --dry` saves nothing), `python lrctool.py sync Song.mp3` (times `Song.txt` with Enter), `python lrctool.py shift Song.lrc 0.5`, `python lrctool.py send --to CALLID [FOLDER]`.

## Listening with Sideband, Columba or rnphone

- **Sideband**: Voice, enter the Call ID, call. Best profile **HQST** (High Quality Streaming) or **BLST** (Balanced Streaming), the LXST 0.6.2 streaming modes; with an older Sideband use SHQ. Use **half duplex**. To see the station name instead of an anonymous caller, save its LXMF address as a contact.
- **Columba**: Chats > Voice > New call > Find by identity hash, paste the Call ID, Derive & look up (Search Network if it is not found), Start call. Profile MQ, HQ or SHQ.
- **rnphone** (`pip install lxst`): type the Call ID and press Enter; Enter again hangs up. It always calls with profile MQ (stereo 24 kHz).
- Columba: not the low bandwidth profiles (ULBW, VLBW, LBW), it expects Codec2 there and the station sends Opus only.

## Messaging the station

With LXMF on, the station answers messages sent to its LXMF address:

- `help`, `info` (also all the station addresses, to copy), `status` (on air, listeners, now playing, short stats: `{stats}` in the reply), `link` (Call ID, all the station addresses, link to this repo)
- `subscribe`: a message each time the station goes on air, with the track or "Live Stream", and when it is stopped
- `unsubscribe`
- anything else: a hello with the list of commands

The player sends them from its **LXMF Commands** tab, rBrowser from the Commands pane of its Radio tab.

If the station has not heard the sender's announce yet, it asks the network for the sender's key first and then answers.

At most 20 answers per sender per minute, one on-air message every 30 min at most. Messages, subscriptions and deliveries show up in the station log. Subscribers are kept in `storage/subscribers.json`.

**Admin by LXMF**: add your LXMF address with **Set admin** (next to Announce now) or `--ctl set-admin HASH`, then send the `--ctl` commands as messages (`help` lists the sections, `help master` sends one: the whole list is more than a message). Not by message: `shutdown`, `save`, `add`, `import`, `unadd`, `identity`, `source folder` with a path (`source folder N` from `folders` is fine), `lxmf off`, adding or removing admins. `admin` lists them, `admin remove HASH` takes one off. Kept in `storage/admins.json`. Off for everyone: Settings > LXMF or `lxmf admin off`. The admin gets a message when added or removed. Also by message: `restart` (no new announce, you get a message when it is back), `kick N` / `ban N` (N from `listeners`; `banned`, `unban CALLID`, kept in `storage/banned.json`), `version`.

## Audio quality

- **Station**: **High** (default) sends 60 ms packets, up to 56 kbit/s per listener. **Steady** sends 120 ms packets, about 28 kbit/s, steadier on slow paths. Both are meant for internet links (TCP, I2P), not LoRa. It changes live (`quality steady|high` in the terminal): no Stop, listeners stay connected.
- **Player**: AUDIO QUALITY is the Opus profile: SHQ and HQ stereo 48 kHz, MQ stereo 24 kHz, LBW, VLBW and ULBW mono for low bandwidth. **STEADY** is SHQ in 120 ms packets, asked to the station even when it sends High: you get Steady, the other listeners keep High. It changes during the call; **Receiving** shows what you get. Stations before 0.8 ignore it.
- **LORA** (experimental): 8 kHz mono at 6 kbit/s, three 120 ms frames per packet (about 3 packets/s, ~8 kbit/s on air with the Reticulum overhead), no logo, covers or lyrics asked. Needs a fast LoRa preset (SF7, 250-500 kHz) and a buffer of 8-10 s. In the EU 868 MHz band the duty cycle is 1% (10% at 869.4-869.65): a stream transmits all the time, so it is for short tests, not a service. Stations before 1.0 send plain ULBW.
- **Phones** (Sideband, rnphone, Columba) always get 60 ms packets (`--phone-any` or `phone60 off` sends them Steady too).
- **Linux on WiFi**: if the player drops out while other devices keep playing, turn off WiFi power save (on by default in Mint and Ubuntu): `sudo iw dev wlan0 set power_save off` (your interface name from `iw dev`), or for good `wifi.powersave = 2` in `/etc/NetworkManager/conf.d/default-wifi-powersave-on.conf`, then `sudo systemctl restart NetworkManager`.
- One station is enough: no need for a High and a Steady copy of the same radio, which doubles the announces on the network.

## How it works

- radio-lxst is the first broadcast station on LXST. LXST calls are one to one, so a radio-lxst station answers many calls at once and sends the same stream to every listener. Public since version 0.1 (18 November 2026).
- Mark Qvist updated LXST for compatibility with radio-lxst stations and their music modes (LXST 0.6.2, needed from radio-lxst 1.0). Thanks, Mark!
- The station announces up to three destinations from one identity, 5 s apart: `lxst.telephony` (the number to call), `radiolxst.station` (only name, version and quality: it says the station exists) and, with LXMF on, `lxmf.delivery` (its name in Sideband, messages) every few hours only.
- ffmpeg decodes stream and files, the sound card input is read directly; radio-lxst encodes Opus once per quality in use and sends the same frames to every listener on that quality.
- Announces never carry what changes: a station heard announcing is shown on air, without opening a link. The players ask each station for its state (on air, listeners, track or "Live streaming", slots) with a `status` request over a Link: every 20 min per station heard in the last 6 hours, one at a time, not while the player is minimised, and with **Refresh**; a station that does not reply is asked less often (after 40 min, then every hour: each try may send a path request across the network) until it answers or announces again; the station playing tells it inside the call instead. A station that does not answer shows "no reply". A station on air by its status whose last call got no answer shows "ON - No reply", until a call plays or it announces again. The station answers 120 status requests a minute at most. Stations before 0.4 still put their state in the announce and are read from there.
- With RNS 1.6.1 or newer every announce carries a stamp. On the first start of a new station they take a few minutes (the display shows STAMPS n/2 or n/3), the station goes on air by itself when they are ready; later starts reuse them from disk.
- Stamps are random work: the time changes a lot from one to the next, even on the same machine. On Linux RNS uses all cores at low priority while making them, on Windows and macOS one core. To keep a small board free, limit the cores in `~/.reticulum/config` (slower stamps, same result), then restart:

  ```
  [stamps]
    max_workers = 1
  ```
- During the call the station also sends name, listeners and track in a msgpack key (`"radiolxst"`). LXST only reads the signalling and audio keys, so other phones ignore it.
- The caller's microphone is ignored.

## Changes

- 1.1: Fixed missing Windows taskbar icon.
- 1.1: Scan plays every station, Next skips ahead.
- 1.1: Android station search and filters.
- 1.1: Added Cover maker plugin.
- 1.1: Cover studio with Keep and Restore.
- 1.1: Cover preview with Randomize and Apply.
- 1.1: Station list Refresh shows progress (thanks casca).
- 1.1: Added web control page.
- 1.1: Added Python plugins.
- 1.1: Added player visualizers.
- 1.1: Added OpenGL visualizer window.
- 1.1: Added DJ Buddy visualizer.
- 1.1: Added Telegram now playing.
- 1.1: Fixed dead stations shown on air.
- 1.1: Added Check files in the playlist.
- 1.1: Added jingle fade option.
- 1.1: Added plugins commands.
- 1.1: Station name asked at first On air.
- 1.1: Added AutoInterface on Android.
- 1.1: Fixed garbled lyrics.
- 1.1: Fixed lyrics tooltip left on screen.
- 1.1: Downloads in About.
- 1.1: Cardputer likes, hearts and comments.
- 1.1: Android Commands follow the station on air.
- 1.1: Plugin requests in Discussions.
- 1.1: Added Reverb plugin.
- 1.1: Added Vinyl noise plugin.
- 1.1: Added Station ID plugin.
- 1.1: Added Play log plugin.
- 1.1: Lighter display, paused when minimised.
- 1.1: Uses less memory.
- 1.1: Added track notifications.
- 1.1: Added four visualizers.
- 1.1: New examples reach old folders.
- 1.1: Plugin windows with the app icon.
- 1.1: Remote has every station tab.
- 1.1: Name change live on air.
- 1.1: License: interoperability is free.
- 1.1: License: plugins, themes, forks for proposals.
- 1.1: Fixed audio on macOS.
- 1.1: Fixed player gaps with many stations.
- 1.1: Player asks stations less often.
- 1.1: Cover maker Set logo, Set cover.
- 1.1: Cover maker fills missing covers.
- 1.1: Big covers open faster.
- 1.1: Track covers before folder covers.
- 1.1: Security fixes for web control.
- 1.1: Closes links that never identify.
- 1.1: Long pastes refused with a note.
- 1.1: Faster, safer playlist reading.
- 1.1: Fixed terminal crash on redirected output.
- 1.1: ON - No reply for stations not answering.
- 1.1: Station list shows the call in progress.
- 1.1: Android About shows the build.
- 1.1: License: nothing changes for users.
- 1.1: README appendix on writing plugins.
- 1.1: Plugins category in Discussions.
- 1.1: Reverb starts without stalling.

<details><summary>1.0</summary>

- 1.0: Source-available radio-lxst License.
- 1.0: Cardputer ADV player firmware.
- 1.0: Cardputer scan, LED, power save.
- 1.0: Cardputer album, year, genre (key i).
- 1.0: Cardputer boot counter in About.
- 1.0: Cardputer updates over the air.
- 1.0: Album, year and genre from tags (thanks gabuzon).
- 1.0: Scan time beside the Scan button.
- 1.0: Terminal player --scan.
- 1.0: Scan in the player.
- 1.0: Linux binary for older systems.
- 1.0: Linux menu entry script.
- 1.0: About links downloads and license.
- 1.0: New launcher and station icons.
- 1.0: Faster stamps on Windows and macOS.
- 1.0: Fixed silent station started from the launcher.
- 1.0: Off air stations at the bottom.
- 1.0: Unofficial builds hidden in the player.
- 1.0: Fixed empty playlist after choosing a folder.
- 1.0: Safer handling of received data.
- 1.0: Lyrics found from file names.
- 1.0: Fast remote with very long playlists.
- 1.0: Exclude subfolders of the folder.
- 1.0: Ready program for Windows and Linux.
- 1.0: Windows no longer grow in memory.
- 1.0: No freeze on the first start.
- 1.0: LXST stream modes (BLST, HQST), named in Quality.
- 1.0: Station NomadNet page in players.
- 1.0: Resizable Social tab.
- 1.0: Randomize UI and texts apart.
- 1.0: Added Android app updates.
- 1.0: Fixed GUI start on old Python.
- 1.0: Fixed cut Announce timer on Android.
- 1.0: Lighter ffmpeg on Windows.
- 1.0: Share Master DSP presets.
- 1.0: Station sends lyrics to players.
- 1.0: Lyrics on station and remote.
- 1.0: 20 bars and 20 effects in themes.
- 1.0: Lyrics and presets by --ctl.
- 1.0: Presets and lyrics in remote.
- 1.0: Remote MONITOR works over I2P.
- 1.0: Station addresses in LXMF info.
- 1.0: Added Radio Relay.
- 1.0: Allow relays in station settings.
- 1.0: Relay autostart and Restart.
- 1.0: UI size 70%, 80% and 90%.
- 1.0: Long tabs scroll.
- 1.0: Display switches under View.
- 1.0: Added lrctool for lyrics files.
- 1.0: lrctool sends lyrics to a station.
- 1.0: lrctool Stop and Clear buttons.
- 1.0: No lyrics guessed by title only.
- 1.0: macOS ._ files skipped.
- 1.0: New icons for station, relay, remote, lrctool.
- 1.0: Like and dislike tracks.
- 1.0: Votes in remote and relays.
- 1.0: Station logo and track covers.
- 1.0: Default cover for tracks.
- 1.0: Android player named in replies.
- 1.0: Lyrics in the Android player.
- 1.0: 20 bars and effects on Android.
- 1.0: Android Leveler off by default.
- 1.0: Votes and covers on Android.
- 1.0: Zoom on logo and covers.
- 1.0: Experimental LORA quality.

</details>

<details><summary>0.9</summary>

- 0.9: Needs RNS 1.6.2.
- 0.9: Added theme editor.
- 0.9: Copy and Paste themes as text.
- 0.9: Window size and place remembered.
- 0.9: Waveforms cached, lighter restart.
- 0.9: Added scheduled shows.
- 0.9: Added Hide titles.
- 0.9: Added player Leveler.
- 0.9: Lost packets filled, steady buffer.
- 0.9: Chat room in the link reply.
- 0.9: Added Android player APK.
- 0.9: Fixed choppy audio on slow devices.
- 0.9: Fixed player start with window off screen.
- 0.9: Fixed big cut text on high DPI screens.
- 0.9: Switch now always visible in the remote.
- 0.9: Added UI size.
- 0.9: Fixed restart while preparing stamps.
- 0.9: Added + Jingle in the playlist.
- 0.9: Jingles are draggable playlist tracks.
- 0.9: Added timed jingles on streams.
- 0.9: Wide Track column in the playlist.
- 0.9: Full title on hover in the playlist.
- 0.9: Fixed tracks moved by column drag.
- 0.9: Added lyrics in the player.
- 0.9: Lyrics translation under each line.
- 0.9: Lyrics in display and window.

</details>

<details><summary>0.8</summary>

- 0.8: Added admin commands by LXMF.
- 0.8: Output tab is now Settings.
- 0.8: Client Admin row for your stations.
- 0.8: Added themes.
- 0.8: VU meter with peak line.
- 0.8: Client changes theme without restart.
- 0.8: Added Restart to the station.
- 0.8: Restart keeps the track on air.
- 0.8: Client can ask for Steady.
- 0.8: Client shows its LXMF address.
- 0.8: Station changes theme without restart.
- 0.8: Admin commands in a list.
- 0.8: Fixed crashes from audio device names.
- 0.8: Added restart, kick, ban, version commands.
- 0.8: Announce every 120 min by default.
- 0.8: Added station NomadNet page.
- 0.8: Kick and ban from the Listeners menu.
- 0.8: Listeners show the client version.
- 0.8: Added Transmission name.
- 0.8: Added playlist search.
- 0.8: Long track names scroll.
- 0.8: Fixed Restart on big playlists.
- 0.8: Playlist counts tracks and folders.
- 0.8: Added + Playlist (m3u, pls, xspf, wpl, asx).
- 0.8: Page stamp no longer stalls the audio.
- 0.8: Page visits today and total.
- 0.8: Most played optional on the page.
- 0.8: Added Clear most played.
- 0.8: Page node announces every 360 min.
- 0.8: Page centres only header and footer.
- 0.8: Page lists connected hosts.
- 0.8: Fixed listener selection lost.
- 0.8: Added RRC chat room.
- 0.8: Page shows the RRC chat.
- 0.8: Page links to itself.
- 0.8: Faster chat settings.
- 0.8: Chat text size.
- 0.8: Restart and off air notices.
- 0.8: Added spectrum analyser.
- 0.8: Added track waveform.
- 0.8: Theme styles for the progress bar.
- 0.8: Theme effects on the display.
- 0.8: Added audiocheck command.
- 0.8: OUT level in real LUFS.
- 0.8: Finer and taller VU meter.
- 0.8: Units on the display.
- 0.8: Spectrum frequencies and limiter strip.
- 0.8: Limiter shown on the waveform.
- 0.8: Taller progress bar.
- 0.8: Fixed display overlap on Linux.
- 0.8: OUT level also in dB RMS.
- 0.8: OUT peak in dBFS.
- 0.8: Spectrum up to 22 kHz.
- 0.8: Spectrum shows soft highs.
- 0.8: Taller spectrum with dB scale.
- 0.8: Spectrum peak caps and limiter line.
- 0.8: Taller waveform.
- 0.8: Same display layout in every theme.
- 0.8: Client window is now RADIO-LXST PLAYER.
- 0.8: Terminal player shows OUT LUFS and peak.
- 0.8: List columns keep their width.
- 0.8: Columns fit their content.
- 0.8: Stations in a fixed order.
- 0.8: Scrollbar on long lists.
- 0.8: Forget stations off air.
- 0.8: Player keeps its window size.
- 0.8: Player errors go to the Log.
- 0.8: Section lines on the display.
- 0.8: Track row with show name.
- 0.8: Full width bar, times under it.
- 0.8: Wider station volume slider.
- 0.8: RRC keepalive, drop reason in the Log.
- 0.8: Chat users list and count.
- 0.8: Chat readable in every theme.
- 0.8: Fixed chat not scrolling down.
- 0.8: Player joins the station chat.
- 0.8: Room !commands, RRC replies editable.
- 0.8: Added MASTER OUT tab.
- 0.8: Master presets and Master DSP button.
- 0.8: Next track now on the station bar.
- 0.8: Fixed player chat text size.
- 0.8: Link and info show the NomadNet page.
- 0.8: More room commands, top listeners.
- 0.8: Top listeners in the Stats tab.
- 0.8: Save and forget hubs from --ctl.
- 0.8: Scrollbars follow the theme.
- 0.8: Fixed accents in stream titles.
- 0.8: Station shows LXMF, NomadNet, RRC state.
- 0.8: New button icons.
- 0.8: Identity export, import, new (also --ctl).
- 0.8: First stamps no longer freeze the GUI.
- 0.8: Remote control of a station.
- 0.8: Folders and shut down from the remote.
- 0.8: Clearer remote control buttons.
- 0.8: RRC Chat tab in the remote.
- 0.8: Input tab in the remote.
- 0.8: Playlist tab in the remote.
- 0.8: Settings tab in the remote.
- 0.8: Replies, NomadNet, Stats, MASTER OUT in the remote.
- 0.8: Help by LXMF in sections (help master...).
- 0.8: Every command in the Commands list.
- 0.8: Added Jingles every N tracks.
- 0.8: MONITOR in the remote control.
- 0.8: Admins marked in Listeners.
- 0.8: confirm on|off from --ctl.
- 0.8: Apostrophes in name, show, chat say and topic.

</details>

<details><summary>0.7</summary>

- 0.7: Added terminal station control.
- 0.7: Terminal station starts without a source.
- 0.7: Fixed silent audio in Columba.
- 0.7: High quality by default.
- 0.7: Added Clear to Playlist.
- 0.7: Client shows stream quality.
- 0.7: Quality changes live.
- 0.7: Fixed clicks on busy PCs.
- 0.7: Lighter Playlist while measuring BPM.
- 0.7: Artist from file tags when missing.
- 0.7: Station shows OUT level.
- 0.7: Client shows CPU and RAM.
- 0.7: Playlist keeps its scroll on Remove.
- 0.7: Fixed ffmpeg not found as Linux service.
- 0.7: Client counts all sound card gaps.
- 0.7: Fixed jumps after long listening.
- 0.7: Fixed crash on quick Stop/Play or MON.
- 0.7: Fixed choppy audio on Windows.
- 0.7: Client quality changes while listening.
- 0.7: Added station Stats.
- 0.7: Added playlist Gain column.
- 0.7: Added app icons.
- 0.7: Added Restart and Save to the client.
- 0.7: Client shows OUT level.
- 0.7: Fixed gaps while the client works.
- 0.7: Fewer requests to silent stations.
- 0.7: Client shows station version.
- 0.7: Added My stats to the client.
- 0.7: Added Next and Random to the client.
- 0.7: Longer volume slider, double click = 0 dB.
- 0.7: Fixed stamp work left running on close.
- 0.7: Fixed missing button icons on Linux.
- 0.7: Fixed empty station version while listening.
- 0.7: Added favourite stations.

</details>

<details><summary>0.6</summary>

- 0.6: Folder reads subfolders.
- 0.6: Added fade, crossfade, gap removal.
- 0.6: Added track progress bar.
- 0.6: Scrolling live text for streams.
- 0.6: Shows the stream track title.
- 0.6: Crossfade on source switch.
- 0.6: Added Playlist tab.
- 0.6: Added played marks.
- 0.6: Added BPM detection.
- 0.6: More playlist sort options.
- 0.6: Added play counts and lengths.
- 0.6: Play now starts the station.
- 0.6: Optional confirm before track change.
- 0.6: Shows CPU and RAM use.
- 0.6: Added Beatmix (experimental).
- 0.6: Shows track time left.
- 0.6: Bar blinks during mixes.
- 0.6: Mixing tracks amber in Playlist.
- 0.6: Added Beatmix log.
- 0.6: Added Normalize.
- 0.6: Fixed clipping in mixes.
- 0.6: Beatmix aligns kicks better.
- 0.6: Track on air in bold.
- 0.6: Add files and folders to Playlist.
- 0.6: Terminal reads GUI settings.
- 0.6: One station per identity.
- 0.6: Fixed gap at track change.
- 0.6: Fixed jump at track change.
- 0.6: Beatmix test-renders each mix.
- 0.6: Added Beatmix loop out/in.
- 0.6: Beatmix kicks closer together.
- 0.6: Fixed beatmix of same-BPM tracks.
- 0.6: Fixed mono/surround output in client.
- 0.6: Stop asks before going off air.
- 0.6: Client sees stations back on air.
- 0.6: Added Retry on hang up.
- 0.6: Added Mute to the client.
- 0.6: Fixed client giving up after one retry.
- 0.6: Fixed shaking window on long titles.
- 0.6: Click the bar to seek.
- 0.6: Beatmix follows tempo changes in DJ sets.
- 0.6: Beatmix not fooled by off-beat bass.
- 0.6: Smoother beatmix fades.

</details>

<details><summary>0.5</summary>

- 0.5: Added update check on GitHub.
- 0.5: Added About tab and version in title.
- 0.5: Shows lost RNS shared instance.
- 0.5: One client at a time.
- 0.5: Station answers unknown senders.
- 0.5: Fixed right click menu on Linux (thanks ant9000).
- 0.5: Client log shows the LXMF address.
- 0.5: Added client Announce button.
- 0.5: Clear keeps subscriptions.

</details>

<details><summary>0.4</summary>

- 0.4: Added LXMF autoresponder.
- 0.4: Added subscribe for on-air messages.
- 0.4: Listener names in the list.
- 0.4: Announces 5 s apart.
- 0.4: LXMF announce every 3 h.
- 0.4: Added listener slots.
- 0.4: Stopped stations shown offline.
- 0.4: Ignore replayed station announces.
- 0.4: Client sends its name in the call.
- 0.4: 20 LXMF replies per minute.
- 0.4: Added client Commands tab.
- 0.4: Added custom station replies.
- 0.4: link sends all addresses and repo.
- 0.4: Client shows subscriptions.
- 0.4: Held announces sent after the gap.
- 0.4: Station state by request, not in announces.

</details>

<details><summary>0.3</summary>

- 0.3: Added MON local monitor.
- 0.3: Added dB scale and ceiling line on meters.
- 0.3: Added stamp preparation before going on air.
- 0.3: Announce every 60 min by default.
- 0.3: Announce limits: periodic 20 min min, any 10 min min.
- 0.3: Client buffer 3 s by default.
- 0.3: Client retries a stale path.
- 0.3: Client redials after a drop.
- 0.3: Fixed audio crashes on Windows.
- 0.3: Fixed crash when switching stations.
- 0.3: "Live streaming" for streams and line input.
- 0.3: Client log file in storage.

</details>

<details><summary>0.2</summary>

- 0.2: Added line input source (mic, sound card, VB-Cable, loopback).

</details>

<details><summary>0.1</summary>

- 0.1: First release.

</details>

## Files

`radio_lxst.py` station engine and terminal station, `radio_relay.py` and `relay.py` Radio Relay, `lrctool.py` lyrics files, `station_lxmf.py` station messages, `radio_gui.py` station window, `station_ctl.py` terminal control and commands, `station_stats.py` statistics, `station_votes.py` likes and dislikes, `station_social.py` hearts and comments, `comments_gui.py` the player's comments window, `covers.py` logo and covers, `station_art.py` Cover maker pictures kept, `station_page.py` NomadNet page, `station_rrc.py` station RRC chat, `station_remote.py` remote control server, `remote_gui.py` remote control window, `station_web.py` and `webui/` web control page, `master.py` and `master_tab.py` MASTER OUT, `radio_client.py` player engine and terminal player, `client_lxmf.py` player commands, `radio_client_gui.py` player window, `player_rrc.py` player RRC chat, `listener_stats.py` player My stats, `lyrics.py` and `lyrics_gui.py` player lyrics, `ui_common.py` shared look, `update_check.py` new version check, `bpm.py` BPM detection, `rns_watch.py` shared instance watch, `icons/` window icons, `fonts/` DejaVu Sans Mono for NomadNet pages (used when no installed font draws their letters right), `docs/` install guides.

Settings are saved next to the scripts (`settings.json`, `client_settings.json`), identities and the station list in `storage/`. The player GUI also writes `storage/client.log` (and `client_crash.log` if it ever crashes). Run one server per identity. Only one player at a time can use the same `storage/` folder: a second one (window or terminal) says so and does not start.

## Responsible use

Whoever runs a station is solely responsible for what it broadcasts and must hold the rights to it. The author strongly discourages music piracy: broadcast only your own works, free-licensed music, or content you are allowed to share.

## Gallery

Click a picture to see it full size.

| | |
|---|---|
| <a href="screenshots/station.png"><img src="screenshots/station.png" width="420" alt="Station (Windows)"></a><br>Station (Windows) | <a href="screenshots/player.png"><img src="screenshots/player.png" width="420" alt="Player (Linux)"></a><br>Player (Linux) |
| <a href="screenshots/win_player.png"><img src="screenshots/win_player.png" width="420" alt="Player with Kaleidoscope in the display (Windows)"></a><br>Player with Kaleidoscope in the display (Windows) | <a href="screenshots/player_tuning.png"><img src="screenshots/player_tuning.png" width="420" alt="Player: call in progress and ON - No reply (Linux)"></a><br>Player: call in progress and ON - No reply (Linux) |
| <a href="screenshots/web.png"><img src="screenshots/web.png" width="420" alt="Web control in the browser"></a><br>Web control in the browser | <a href="screenshots/web_plugins.png"><img src="screenshots/web_plugins.png" width="420" alt="Web control: plugins"></a><br>Web control: plugins |
| <a href="screenshots/station_plugins.png"><img src="screenshots/station_plugins.png" width="420" alt="Station plugins (Windows)"></a><br>Station plugins (Windows) | <a href="screenshots/player_plugins.png"><img src="screenshots/player_plugins.png" width="420" alt="Player plugins (Linux)"></a><br>Player plugins (Linux) |
| <a href="screenshots/cover_studio.png"><img src="screenshots/cover_studio.png" width="420" alt="Cover maker settings and preview"></a><br>Cover maker settings and preview | <a href="screenshots/remote_settings.png"><img src="screenshots/remote_settings.png" width="420" alt="Remote control: station Settings"></a><br>Remote control: station Settings |
| <a href="screenshots/station_chat.png"><img src="screenshots/station_chat.png" width="420" alt="RRC chat room of the station"></a><br>RRC chat room of the station | <a href="screenshots/station_playlist.png"><img src="screenshots/station_playlist.png" width="420" alt="Station playlist"></a><br>Station playlist |
| <a href="screenshots/remote_plugins.png"><img src="screenshots/remote_plugins.png" width="420" alt="Remote control: plugin settings"></a><br>Remote control: plugin settings | <a href="screenshots/station_master.png"><img src="screenshots/station_master.png" width="420" alt="MASTER OUT"></a><br>MASTER OUT |
| <a href="screenshots/player_commands.png"><img src="screenshots/player_commands.png" width="420" alt="Player: admin commands over LXMF"></a><br>Player: admin commands over LXMF | <a href="screenshots/relay.png"><img src="screenshots/relay.png" width="420" alt="Radio Relay"></a><br>Radio Relay |
| <a href="screenshots/lrctool.png"><img src="screenshots/lrctool.png" width="420" alt="lrctool"></a><br>lrctool | <a href="screenshots/launcher.png"><img src="screenshots/launcher.png" width="420" alt="Launcher of the ready program"></a><br>Launcher of the ready program |
| <a href="screenshots/themes.png"><img src="screenshots/themes.png" width="420" alt="Themes"></a><br>Themes | <a href="screenshots/remote_master.png"><img src="screenshots/remote_master.png" width="420" alt="Remote control: MASTER OUT"></a><br>Remote control: MASTER OUT |

## Appendix: writing a plugin

A plugin is one `.py` file in the `plugins` folder (**Open folder** in the Plugins tab). Save it and it is loaded in a second, no restart; **Reload** does it by hand. An error shows in red next to its name, and a plugin that fails or is too slow goes off by itself: the radio keeps going.

**At the top of the file**

- `NAME`: shown in the list. `KIND`: `dsp` (audio), `vis` (visualizer, player only), `general` (events) or `art` (logo and covers, station only). `ABOUT`: one line, shown under the list.
- `PARAMS`: its settings, shown in **Settings...**, in the web control and with `--ctl plugins set`. `(min, max, default, "unit")` is a slider, `True`/`False` a check box, `["first", "second"]` a list (the first is the default), `"text"` a text field. The function gets them as `p`, a dict of the values now.
- `WHERE = ("station",)` or `("player",)`: only there (default both).
- `init(rate, p)`: optional, called once loaded and when a setting changes.

**Example: Echo** (`dsp`, tested): the delay line is kept between frames, `init` builds it again when the delay changes, `process` gives back a block of the same shape.

```python
"""Echo: the sound comes back after a delay, softer each time."""
import numpy as np

NAME = "Echo"                      # shown in the Plugins tab
KIND = "dsp"                       # dsp, vis, general or art
ABOUT = "The sound comes back after a delay, softer each time."
PARAMS = {
    "delay": (50, 1000, 300, "ms"),    # (min, max, default, unit): a slider
    "repeat": (0, 90, 40, "%"),        # how much of each echo comes back again
    "mix": (0, 100, 30, "%"),          # how loud the echo is
    "ping_pong": False,                # True/False: a check box
}

buf = np.zeros((1, 2), np.float32)     # the sound kept for the delay
pos = 0


def init(rate, p):
    """Once loaded and when a setting changes: the delay line, emptied."""
    global buf, pos
    buf = np.zeros((int(rate * p["delay"] / 1000), 2), np.float32)
    pos = 0


def process(block, rate, p):
    """block: float32 (frames, 2), -1..1. Give back a block of the same shape, fast: it runs on every frame."""
    out = block.copy()
    size = len(buf)
    for start in range(0, len(block), size):   # a block longer than the delay: in pieces
        out[start:start + size] = echo(block[start:start + size], p)
    return out


def echo(piece, p):
    global pos
    idx = (pos + np.arange(len(piece))) % len(buf)  # where this piece sits in the delay line
    late = buf[idx]                                  # the sound of one delay ago
    if p["ping_pong"]:
        late = late[:, ::-1]                         # each echo swaps left and right
    buf[idx] = piece + late * (p["repeat"] / 100)
    pos = (pos + len(piece)) % len(buf)
    return piece + late * (p["mix"] / 100)
```

**The other kinds, the bare bones**

```python
# vis: paint img, a numpy picture (height, width, 3), from the audio in a
KIND = "vis"
def draw(img, a, p):                  # a.bands (32, 0..1), a.wave, a.level, a.bass, a.beat, a.track, a.cover
    img[:] = (img * 0.8).astype("uint8")        # fade what was there
    h = img.shape[0]
    img[h - int(a.level * h):, :] = (44, 255, 74)   # a bar as high as the level

# general: called in a thread of its own, it may take its time
KIND = "general"
def event(name, info, p):             # name: on_air, off_air, track, station (player)
    if name == "track":
        now = radio_now()             # {"on_air", "station", "track", ...}
        print(now.get("track"))

# art (station): the picture of a track without its own cover, None = the usual one
import numpy as np
KIND = "art"
def cover(info, px, p):               # info: station, title, folder, path
    img = np.zeros((px, px, 3), np.uint8)
    draw_text(img, info["title"], 0.12, 0.5)       # size and height: shares of the picture
    return img
```

A GPU visualizer has `SHADER`, GLSL in Shadertoy style (`mainImage`) with `iTime`, `iResolution`, `uLevel`, `uBass`, `uBeat`, `band(i)`, `wave(x)` and each setting as `p_KEY`: see `vis_kaleido.py`. The examples in the folder show the rest.

**Rules of thumb**

- `process` and `draw` run on every frame: no network, no files, no `sleep` there. Slow work goes in a `general` plugin.
- Give back the same shape you got, with no NaN: anything else turns the plugin off.
- Settings named token, password, secret or key are hidden in the station log.

**Sharing and contributing**

Your plugins are yours: share them under any license you like, as long as they do not include code of radio-lxst (take ideas from the examples, write your own code). To have one included in radio-lxst, propose it here on GitHub, as a pull request or in [Discussions > Plugins](https://github.com/fr33n0w/radio-lxst/discussions/categories/plugins) (the form asks for the code, its license and whether you want it included): contributions go through this project so the author can check them. Each one is credited to who made it and stays their work, not part of the software written by the author, and it is checked before it goes online, for security and to keep radio-lxst fast.

## Third-party software

radio-lxst stands on the work of these projects, thanks to all of them. Each one keeps its own license; the license texts are in `THIRD_PARTY_LICENSES.txt` of the ready program.

| Software | License |
|---|---|
| [Reticulum](https://github.com/markqvist/Reticulum) (RNS) and [LXMF](https://github.com/markqvist/LXMF), by Mark Qvist | Reticulum License |
| [LXST](https://github.com/markqvist/LXST), by Mark Qvist | CC BY-NC-ND 4.0 |
| [Opus](https://opus-codec.org), Ogg, FLAC and Vorbis (Xiph.Org), PyOgg and pydub (inside LXST) | BSD-3-Clause; PyOgg and pydub their own |
| [Codec2](https://github.com/drowe67/codec2) and [pycodec2](https://github.com/gregorias/pycodec2) | LGPL-2.1; BSD |
| [Python](https://www.python.org) with Tkinter and Tcl/Tk | PSF License; Tcl/Tk License |
| [numpy](https://numpy.org) | BSD-3-Clause |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause |
| [cbor2](https://github.com/agronholm/cbor2) | MIT |
| [cryptography](https://github.com/pyca/cryptography) | Apache-2.0 or BSD-3-Clause |
| [PyNaCl](https://github.com/pyca/pynacl) and [bcrypt](https://github.com/pyca/bcrypt) | Apache-2.0 |
| [cffi](https://cffi.readthedocs.io) | MIT |
| [pycparser](https://github.com/eliben/pycparser) | BSD-3-Clause |
| [pyserial](https://github.com/pyserial/pyserial) | BSD-3-Clause |
| [PyAudio](https://people.csail.mit.edu/hubert/pyaudio/) and PortAudio | MIT |
| [SoundCard](https://github.com/bastibe/SoundCard) | BSD-3-Clause |
| [pyglet](https://pyglet.org) | BSD-3-Clause |
| [Pillow](https://python-pillow.org) | MIT-CMU |
| [PyWinRT](https://github.com/pywinrt/pywinrt) (winrt, Windows) | MIT |
| OpenSSL, libffi, SQLite, zlib | Apache-2.0, MIT, public domain, zlib License |
| Microsoft Visual C++ runtime (Windows) | Microsoft redistributable |
| [Nuitka](https://nuitka.net), compiles the ready program | its own license |
| [DejaVu fonts](https://dejavu-fonts.github.io) (DejaVu Sans Mono) | DejaVu Fonts License |
| [FFmpeg](https://ffmpeg.org), used as a separate program, not included | LGPL-2.1 or GPL |
| Android: [Chaquopy](https://chaquo.com/chaquopy/), AndroidX, Material Components, Kotlin | MIT; Apache-2.0 |

## License

**radio-lxst License**, source-available (not open source): free to use and to share unchanged, citing the original project. For users nothing is restricted: installing, running stations, relays and players, listening and sharing official copies is free; the limits are for developers only. You may fork it on GitHub to propose changes, and make and share your own plugins and themes (take ideas from the included ones, but write your own code). Any other modified versions, forks, ports or rewrites (also into other languages, also with automated tools) and sale only with the author's written permission. The name radio-lxst, its logo and icons are for official releases only: other builds may not use them or present themselves as radio-lxst. Interoperability is free: any software that follows the protocol as the official player does (no flooding, no malformed data) may discover radio-lxst stations, call them and listen to them; only announcing or acting as a radio-lxst station and administering stations are reserved to official releases. LXST is a separate project by Mark Qvist ([LXST](https://github.com/markqvist/LXST), CC BY-NC-ND 4.0) and its name is not claimed; [Reticulum](https://github.com/markqvist/Reticulum) and [LXMF](https://github.com/markqvist/LXMF), also by Mark Qvist, are under the Reticulum License. Not for systems meant to harm people, not for piracy, not for AI/ML training. Fixes and ideas are welcome as issues and pull requests. The third-party software it uses keeps its own licenses: see [Third-party software](#third-party-software). Full text in [LICENSE](LICENSE).
