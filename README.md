<p align="center">
  <img src="docs/icon.png" width="128" alt="Seamstress">
</p>

<h1 align="center">Seamstress</h1>

<p align="center">A key-moment soundtrack for League of Legends: the right song, at the right moment, automatically.</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="../../releases/latest">Download</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#picking-music">Picking music</a> ·
  <a href="#settings">Settings</a> ·
  <a href="#using-it-with-pengu-loader">Pengu Loader</a> ·
  <a href="#faq">FAQ</a>
</p>

---

## What it does

Seamstress follows what happens in your League client and in your game. Lobby, queue, champ select, first blood, Baron, a pentakill, victory: at each key moment it turns off the game's own music and plays the song you picked for that moment, through your music player or from local files.

- It never modifies game files and never injects into the client. It only reads Riot's official local APIs (the client LCU API and the in-game Live Client Data API).
- It ships with an esports-style preset for every moment, so it works out of the box. You can swap in your own songs and playlists at any time.
- It switches on a bar start or a pause in the music, and it won't flip songs back and forth when several things happen at once.
- The interface is available in English, 简体中文, Español, 日本語 and 한국어.

![Main window](docs/main.jpg)

---

## Quick start

### 1. Install

Download from [Releases](../../releases/latest):

| System | File | How |
|---|---|---|
| Windows 10 / 11 | `Seamstress-Setup.exe` | Double-click to install. No admin rights needed. |
| Windows (portable) | `Seamstress-Windows-portable.zip` | Unzip and run `Seamstress.exe`. |
| macOS 14.2+ (Apple silicon) | `Seamstress.dmg` | Drag Seamstress into Applications. If macOS blocks the first launch, right-click → Open. |

### 2. First launch

The first time you open Seamstress, a short tutorial walks you through four steps:

1. **Language.** English is selected by default; pick any of the five. You can change it later in Settings.
2. **Music player.** Pick the player you listen with and press **Test**. Seamstress opens it in the background and plays a song. If you can hear it, press **I hear it, use this**. Seamstress remembers the choice and uses that player from then on.
3. **Moments** (can be skipped). An overview of every moment that switches the music. Click a moment to turn it off.
4. **Switching rules** (can be skipped). What each rule does, with the defaults ready to adjust.

![First-run setup](docs/wizard.jpg)

On a Mac, also allow the "system audio recording" permission when asked. Seamstress uses it to adjust volume and detect the beat.

### 3. Play

Open the League client as usual. When the **Client** light at the top turns green, Seamstress is connected. Go into a lobby, queue up and play; the music follows on its own.

> While Seamstress runs it turns off only the **Music** slider in League's sound settings. Ability sounds, voice and ambience stay on, and the setting is restored when you quit.

---

## Features

### Moments it recognizes

| Group | Moment | When |
|---|---|---|
| Client | Lobby | Client home screen and party lobby |
| | Matchmaking | In queue and match found |
| | Draft / Loading | Champion select and the loading screen |
| The Rift | On the Rift | Background music during the game, replacing League's own |
| | First Blood | By default only when **you** get the kill or an assist |
| | Dragon / Voidgrubs / Baron / Elder Dragon | Each set separately; can be limited to your team |
| Teamfights | Solo kill | You get a kill with no assists |
| | Double / Triple / Quadra kill | Only yours by default; can be your team, the enemy or anyone |
| | Still here | All your teammates are dead and you are the last one standing |
| | Team wiped / Enemy wiped | All five players on one side are dead |
| | Pentakill | Your team by default |
| Game end | Victory / Defeat | As soon as the game ends |

### Switching rules

Moments have a rank. Bigger moments cut in fast; smaller ones don't thrash:

- **Phase changes switch right away.** Lobby, queue, champ select, entering the Rift: Seamstress waits at most 4 seconds for a bar start, then switches anyway.
- **Victory / defeat switch instantly**, and their song plays to the end. Returning to the lobby or queueing does not cut it; only champ select does.
- **A more important event always cuts in.** Rank, from low to high: dragon / voidgrubs / first blood → Still here → Baron / Elder → team wipes → pentakill → victory / defeat. A team wipe or pentakill waits at most 1.5 seconds for a bar start; other events at most 3 seconds.
- **Events of the same rank don't thrash.** If a dragon song is playing and the voidgrubs fall, the current song plays at least 20 seconds first.
- **Less important events wait their turn**, for at most 8 seconds; after that they are skipped.
- **The same song keeps playing.** If the song that is playing is also in the next moment's playlist, it simply carries on.
- **Back to the base music.** When an event song ends, Seamstress goes straight back to the music for the current phase (for example On the Rift).
- **No volume fades by default.** Songs switch directly, without fading the player's volume in and out. You can turn fades back on under **Settings → Sound**.
- **It never pulls you out of the game.** NetEase songs are played by the NetEase app (VIP and licensed songs work), but its window never appears: before each switch its windows are cloaked (invisible, off the taskbar, unable to take focus) while the audio keeps playing. Open NetEase yourself from its tray icon and the window comes back; it is also restored when Seamstress quits. Settings also has an experimental "Let Seamstress download and play songs itself" option that never uses the NetEase app, but VIP songs and songs not licensed in your region can't play that way.

All of these times can be changed under **Settings → Switching rules**.

### Music players

| Player | What Seamstress can do |
|---|---|
| **NetEase Cloud Music** | Full control: search, paste links, sync playlists, a specific song or playlist for every moment. |
| **Spotify** | Paste a song, album or playlist link (Spotify has no search without signing in). Seamstress tells Spotify to play that exact song: on Mac in the background, on Windows through a `spotify:` link with the window kept hidden. |
| **Apple Music** (Mac only) | Search your Apple Music library and import your playlists. Seamstress plays that exact song in the background. |
| QQ Music, Kugou | Play / pause and volume only. These apps have no way to be told which song to play, so they play their own queue. Import local files to pick songs per moment. |

Every player has its **own** song library, playlists, scene settings and music folder (`music/<player>/<moment>`; NetEase keeps `music/<moment>`). Switching players never mixes them. Local files you import work with every player.

When you quit Seamstress: if Seamstress opened the player, it closes it too; if the player was already open, it is only paused. When Seamstress opens NetEase (on Windows this includes NetEase sitting only in the tray), its window is minimized as soon as it appears.

### Party sync

If friends in your League party also run Seamstress, everyone hears the same song at the same moment.

- When the party forms, Seamstress compares everyone's setup (scenes, playlists, player). If they match, it picks a leader automatically. If they differ, a window asks the party to pick **one person's setup**, and everyone plays by it. Click the **Party** chip in the header to change it later.
- The leader's Seamstress picks songs as usual. When it switches or stops, everyone else switches or stops with it. If the leader leaves, the others go back to their own setup.
- Following needs NetEase Cloud Music, because songs are matched by NetEase song ID. Friends on other players stay in the room but play their own music.

Party sync goes through a tiny relay. **By default Seamstress uses its official relay, so there is nothing to set up**; friends who keep the default settings connect automatically. You can also use your own relay (in builds where the official relay isn't open yet, party sync uses your own relay). It runs for free on your own Cloudflare account with nothing to install, only one person in the group needs to do it, once, and **Settings → Party sync → Use my own relay** takes three steps:

1. **Sign up for Cloudflare**: press **Open Cloudflare** and make a free account.
2. **Get a token**: press **Open the token page**. The template is already filled in for you; click **Continue to summary → Create Token → Copy**.
3. **Switch back to Seamstress**: the token on your clipboard is recognized (only its last 4 characters are shown); press **Deploy**. If the clipboard can't be read, paste it by hand. The address is filled in and saved for you (the token is used once and not stored).

Then press **Copy for friends**. What you send is a short message with the relay address; when a friend copies it and switches back to Seamstress, it offers to join your relay in one click. Settings save as you change them; there is no Save button. If the Party screen says "Don't see your teammates? They may not have Seamstress, or they're on a different relay", send them the invite.

If you prefer the command line, `relay/deploy_windows.bat` and `relay/deploy_mac.command` still work (they need Node.js).

For party sync, the relay only sees a hash of the party ID, a random per-launch ID, your in-game name and NetEase song IDs, and keeps none of it once the room is empty. Discord reports are different: when you post reports in bot mode (below), each report's images and the text behind its menus and buttons (including the players' in-game names) stay on the relay for 14 days so the menus keep working, and are then deleted automatically. The relay also remembers the bot's application ID and public key so it can verify Discord's requests; the bot token itself is never stored. The free Cloudflare plan is far more than a party needs. If `workers.dev` is blocked where you are, attach your own domain to the Worker in the Cloudflare dashboard.

### Post-game report on Discord

After a game, Seamstress can post a report to a Discord channel. **Settings → Report / Overlay** offers three ways to send it; pick one card:

- **Report image only (webhook)**: create a webhook in the channel settings and paste its address (copying it and switching back to Seamstress also works). No menus or buttons.
- **Report with buttons (official bot, recommended)**: press **Add Seamstress to a server**, pick the server in Discord and authorize. The channel is picked for you; press **Send a test** and you're done. You need the server's "Manage Server" permission; if you don't have it, press **Send to an admin** and send them the link. Once they click it, this connects by itself (it keeps waiting across restarts; the link is valid for an hour). The server's name is shown once connected; if it's the wrong one, press **Not this server?** and start over. The official bot posts up to 40 reports an hour per channel and 10 a minute per link (teammates posting the same game don't count); if a game's report is rate limited, the report chip in the header says it wasn't posted.
- **Your own bot**: create an application in the Discord Developer Portal, paste the bot token and press **Connect**; servers and channels are listed for you. Only this option can do post-game voice.

Since 2.1.0 the report is:

- **One card for the game.** Your team in ranking order, each player with a rating and a title for this game, next to the lead curve.
- **A comment and a title for every player.** Each teammate gets one short line on the card. Whoever finished at the bottom and really did play badly gets a roast line and a roast title instead; if the whole team lost badly, the team gets a line too. Comments can be turned off in Settings.
- **Trends.** A second image shows every player's rating through the game. In bot mode a menu under it lets anyone pick which lines to show; the redrawn chart is visible only to the person who picked.
- **Per-player dimensions.** In bot mode, pick a player from the menu to see their radar and the breakdown of each dimension, again visible only to you.

The same report opens in the app on the **Party** screen, where you can expand each player's dimensions and switch trend lines on and off.

Both button options go through a relay: the official bot through the official relay, your own bot through the relay party sync uses. If you deployed your own relay before 2.1.0, deploy it once more (**Settings → Party sync → Use my own relay**, press **Deploy again**) to get the line menu and the per-player pages; an older relay keeps posting the card and the default trends image.

### Fairer ratings (2.1.1)

Since 2.1.1 the rating takes into account the champion you played, the rank of the lobby and your lane matchup, so a support, a tank or someone stuck in a hard matchup is judged fairly next to everyone else.

- **Optional OP.GG reference data.** After a game Seamstress can look up public statistics for the champions and matchups in that game on OP.GG. Only champion and matchup names are sent, never player names or IDs. Turn it off under **Settings → Report / Overlay**.
- **Local data stays local.** Seamstress also keeps anonymous running totals on your computer to calibrate ratings. Older data fades out with each patch, and anything older than a year is cleared automatically. You can turn this off in the same place.

### Post-game voice in Discord (2.1.2)

With **Settings → Report / Overlay → Post-game voice** turned on, your bot joins the Discord voice channel you are in after each game, speaks a 10–20 second recap, and leaves. A win praises the MVP and calls out whoever finished last; a loss calls out whoever finished last and feels for the best player who got dragged down (or reads the team line when everyone played badly). When the bottom two both played badly, both get called out. It reads the same comments and titles as the report card, and it stops at once if a new game starts or you quit Seamstress.

- It only happens while Seamstress is open, using the bot you already set up for bot mode. Nothing runs on a server.
- Speech comes from your computer's own voices, so it is free and works offline: Windows speech voices (for Chinese, Huihui, or add one under **Settings → Time & language → Speech → Add voices → Chinese (Simplified, China)**) and macOS Spoken Content voices (Tingting, Meijia, Samantha, …; add more under **System Settings → Accessibility → Spoken Content → System voice → Manage Voices**). If Chinese was wanted but there is no Chinese voice, the recap is spoken in English and Settings tells you how to add one.

To set it up:

1. Set up the Discord bot for bot mode first (same bot, same token).
2. In Settings, press **Copy invite link (with Connect and Speak)**, open it in a browser, pick your server and authorize again. The link asks for View Channel, Send Messages, Embed Links, Attach Files, Connect and Speak, nothing else. No privileged intents are needed.
3. If your voice channel has its own permissions, allow the bot View Channel, Connect and Speak there.
4. Fill in your Discord user ID: **Read from Discord** gets it from the Discord desktop app on the same computer, or paste it (Developer Mode → right-click your name → Copy User ID).
5. Turn on **Post-game voice**, save, join a voice channel and press **Broadcast now**.

If you are not in a voice channel on a server the bot is in, nothing happens. Redeploy your relay once (**Settings → Party sync → Use my own relay → Deploy again**) so that, when several friends have voice turned on, only one of them speaks per game.

### AI post-game voice (2.1.4, optional)

**Settings → Report / Overlay → Post-game voice → Voice version** switches between two versions:

- **Classic** (the default) works as in 2.1.2: pool lines read by your computer's own voice, free and offline.
- **AI** has DeepSeek write a fresh line-up and an Azure neural voice read it. You enter your own keys. They stay on your computer and never go into the installer or the logs. Calls are billed to your own accounts at a few cents per game, and Azure's free tier covers 500K characters a month.

The AI version has a **Daily limit** (games): 30 by default, 0 = no limit. The settings page shows today's usage and an approximate cost. If anything goes wrong, that game falls back to Classic automatically: a missing or wrong key, a timeout, an exhausted quota or the daily limit. With only a DeepSeek key, your system voice reads the AI text.

The Discord settings were also tidied up. The **Discord channels (webhooks)** list shows only when delivery is set to Webhook. Voice broadcast needs the bot, so it shows only in bot mode.

### Automatic updates

On startup Seamstress checks GitHub Releases for a newer version and shows a banner when one is available. Press **Download & install**:

- **Windows:** the installer is downloaded and runs silently, and Seamstress restarts on the new version.
- **Mac:** the new `.dmg` is downloaded and opened; drag Seamstress into Applications to replace the old one.

You can turn the check off, or check by hand, under **Settings → Updates**.

---

### Music and Party screens

The window has two screens: **Music** (the moment cards) and **Party** (bets, the coin board and friends; still being stitched). Switch between them with the `Music | Party` switch at the top, the stitched handle on the screen edge, a sideways drag with the mouse, or a two-finger swipe on the trackpad. Shortcuts (ignored while you are typing in a text field):

| Keys | Action |
| --- | --- |
| `Ctrl+1` / `Ctrl+←` (macOS `⌘1` / `⌘←`) | Music |
| `Ctrl+2` / `Ctrl+→` (macOS `⌘2` / `⌘→`) | Party |
| `Ctrl+3` (macOS `⌘3`) | Hall of Fame |

Seamstress remembers the screen you were on. Switching follows **Settings → General → Motion**: at Reduced it is a short fade, at Off it is instant.

## Picking music

Click any moment card to open the music panel on the right. The ▶ **Preview** button on the card plays that moment right away.

The panel has three tabs.

**Playlists.** Every playlist you can use, with which moments use it:

- **Preset**: the built-in esports playlists. They can be refreshed but not deleted.
- **NetEase sync**: one of your NetEase playlists. Paste its link or ID at the top and press **Sync**; press ⟳ any time to pull its latest songs.
- **Custom**: playlists you build inside Seamstress.

Click a playlist to use it for this moment. The same playlist can be used by as many moments as you like.

Syncing runs in the background with a progress bar. While one sync is running, the sync buttons are disabled until it finishes.

![Playlists](docs/playlists.jpg)

**Library.** Every song Seamstress knows about, including the preset songs and the songs of synced playlists. Filter by title or artist.

- Click a song to use it on its own for this moment.
- Tick several songs to **create a new playlist** from them, or **add them to** one of your playlists.
- ✎ on a playlist lets you rename it and remove songs.

![Library](docs/library.jpg)

**Add songs** can also **import local files** (mp3 / ogg / wav / flac, or drag them in). There are two kinds:

- **BGM**: works like a NetEase song. Set it on a moment, or put it in a custom playlist where it mixes with NetEase songs and switches normally.
- **Sound effect**: a horn, a voice line and so on. Only for event moments (First blood, Baron...). It plays right away without waiting for a bar; the current BGM dips and comes back when the effect ends. If an event's playlist has both BGM and effects, one is picked at random each time.

Local files are tagged "Local BGM" or "Local SFX" in the library; click the tag to switch. Imported files are copied to `Music/Seamstress/music/imported`. With party sync on, local files the leader plays are not synced (friends don't have them).

**Add songs.** Search NetEase by song title or artist, or search for playlists.

- **Add** puts a song in your library; **Use** adds it and sets it for this moment at once.
- For a playlist, **Sync** adds it to your playlists; **Sync & use** also sets it for this moment.
- Or paste any NetEase song or playlist share link at the bottom.

![Search](docs/search.jpg)

**Restore presets** (bottom right) puts every moment back on the esports presets. Your library and your own playlists are kept.

**Local files.** Click **Music folder** and drop songs into the subfolder for a moment (mp3 / ogg / wav / flac). A moment with local files plays those first.

### Daily Tarot

**☾ Daily Tarot** in the bottom bar: bind one playlist as your tarot playlist. Every day at 7 AM up to 22 of its songs are drawn, each hidden behind a Major Arcana card. You see The Fool, The Sun and so on, never the song.

- The first open of the day shuffles and deals the cards face down; click one to turn it over (or **Turn all over**).
- Drag a card onto a moment (or click a card, then a moment) and that moment plays the hidden song today. Drag it off or click ✕ to go back to your usual pick.
- Once its song has played, the card shows the song name.
- Moments switched off in Settings don't appear here.

The card art is the Rider–Waite–Smith tarot (1909, illustrated by Pamela Colman Smith, public domain).

---

## Settings

Open **⚙ Settings** at the bottom of the window.

| Section | What you can change |
|---|---|
| General | Interface language |
| Player | Which music player to use, with a **Test** button |
| Switching rules | Minimum play time, how long to wait for a cut point after an event or a phase change, whether to switch on the beat |
| Sound | Game volume fade-out / fade-in times, local music volume, whether to turn off League's own music |
| Scenes | Turn each moment on or off (switched-off moments show as dark red cards), who triggers it (either team / my team / enemy / me), and the game volume while it plays |
| Party sync | On/off, official relay by default, your own relay (3-step setup or a friend's address), copy for friends |
| Updates | Automatic update check, **Check now** |
| Advanced | League install folder (only needed if it isn't found automatically), **Debug mode** (shows the log and diagnostics in the bottom bar), open the raw config file |

![Settings](docs/settings.jpg)

With **Debug mode** on, the bottom bar also has:

- **Log**: what Seamstress is doing right now, such as which phase it saw and why it did or didn't switch.
- **Diagnostics**: a step-by-step check of the League client connection and the music player, with a copy button for bug reports.
- **Quit**: closes Seamstress and restores League's music setting.

Your data lives in the `Music/Seamstress` folder (Windows: `%USERPROFILE%\Music\Seamstress`, Mac: `~/Music/Seamstress`): `settings.json`, the song library `library.json`, the log `seamstress.log` and the local music folders.

### Uninstall

- **Windows:** Settings → Apps → Installed apps → Seamstress → Uninstall.
- **Mac:** quit Seamstress and drag it from Applications to the Trash.
- To remove your settings and local music as well, delete the `Music/Seamstress` folder.

---

## Using it with Pengu Loader

[Pengu Loader](https://pengu.lol) is a plugin loader for the League client (Windows only). Seamstress comes with a tiny Pengu plugin that does **one thing: when the client starts and Seamstress isn't running, it opens Seamstress.** So opening League is enough to have your soundtrack ready.

The plugin doesn't change the client's interface and doesn't read or touch anything in your games. Seamstress works fully without it.

**Setup**

1. Install Seamstress and open it at least once. This registers the `seamstress://` launch link.
2. Install and activate Pengu Loader.
3. Download `Seamstress-Pengu-Plugin.zip` from Releases and unzip it (or use [`pengu-plugin/seamstress`](pengu-plugin/seamstress) from this repo). Copy the whole `seamstress` folder into Pengu Loader's `plugins` folder.
4. Restart the League client. From now on Seamstress starts with it.

> ⚠️ **Risk:** Pengu Loader works by injecting code into the League client, which strictly speaking breaks Riot's Terms of Service. Many people use it, but there is no guarantee it will never be detected or penalized. Decide for yourself; if you'd rather not take the risk, skip the plugin and open Seamstress yourself.

---

## FAQ

**The "Client" light stays grey.**
Make sure the League client is open and you are signed in. Then press **Diagnostics** and copy the result into a bug report.

**My player doesn't start playing.**
Open **Settings → Player** and press **Test**. For NetEase, make sure the desktop app is installed and you have signed in once; Diagnostics shows whether its launch link is registered. For other players, open the player once and play any song so it has a queue.

**A song never starts, or switches to another one by itself.**
Some NetEase songs can't be played in every region (licensing) or need a VIP account. If NetEase stays silent for 8 seconds, Seamstress skips to another song in that moment's playlist and notes it in the log.

**I still hear League's own background music.**
The music setting takes effect from your **next** game.

**Can I pick songs per moment with Spotify?**
Yes. In Spotify, right-click a song, album or playlist → Share → Copy link, then paste it in **Add songs** or **Playlists**. Spotify must be installed and signed in; without Premium, Spotify itself may refuse to play a chosen song.

---

## Building from source

Python 3.11–3.13.

```bash
pip install -r requirements.txt pywebview pytest
python -m pytest tests          # run the tests
python main.py                  # run the app
```

Packaging:

- Windows: `pyinstaller packaging/Seamstress_win.spec`, then compile `packaging/seamstress.iss` with Inno Setup.
- Mac: `swiftc mac/lolduck.swift -o mac/lolduck`, then `pyinstaller packaging/Seamstress_mac.spec`.

Every push to `main` builds Windows and Mac packages on GitHub Actions and publishes a Release named after `APP_VERSION` in `seamstress/app.py`.

---

## Disclaimer

Seamstress is a personal, non-commercial fan project. It is not affiliated with Riot Games, NetEase Cloud Music, Spotify or any other music service. League of Legends and related names are trademarks of Riot Games. Seamstress does not include any copyrighted music; every song is played by your own music player account or from your own files.

## Credits

<!-- credits:start -->

Third-party artwork bundled with Seamstress (generated from `assets/manifest.json` by `tools/gen_credits.py`):

- Lorc, Delapouite and contributors: [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) — <https://game-icons.net> (`seamstress/ui/hof_icons.js`)
- Eric Chadwick / Wayfair LLC (Khronos glTF-Sample-Assets: SheenChair): [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) — <https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/SheenChair> (`seamstress/ui/assets/tex/nap.png`, `seamstress/ui/assets/tex/weave.png`)
- Pamela Colman Smith (Rider–Waite–Smith tarot, 1909): public domain — <https://www.npmjs.com/package/@cometpisces/tarot-kit-images> (`seamstress/ui/tarot/*.jpg` ×78)
- Seamstress (hand redraw of Riot Games' design of Gwen's scissors): [Riot Games "Legal Jibber Jabber" fan content policy](https://www.riotgames.com/en/legal) (`seamstress/ui/assets/shears/gwen-scissors-r35.svg`)
- Gwen illustration (app icon and logo): supplied by the user, author unknown (`assets/Seamstress.icns`, `assets/Seamstress.ico`, `assets/icon-source.jpg`, `assets/icon-1024.png`, `assets/icon-128.png`, `assets/icon-256.png`, `seamstress/ui/logo.png`)
- Adobe; Google (Noto Sans SC): [SIL Open Font License 1.1](https://openfontlicense.org/) — <https://github.com/notofonts/noto-cjk> (`seamstress/ui/assets/fonts/report-sans-400.ttf`, `seamstress/ui/assets/fonts/report-sans-500.ttf`)
- LXGW; The Klee Project Authors: [SIL Open Font License 1.1](https://openfontlicense.org/) — <https://github.com/lxgw/LxgwWenKai> (`seamstress/ui/assets/fonts/wenkai-subset.ttf`)
- The Barlow Project Authors: [SIL Open Font License 1.1](https://openfontlicense.org/) — <https://github.com/jpt/barlow> (`seamstress/ui/assets/fonts/report-num-500.ttf`, `seamstress/ui/assets/fonts/report-num-600.ttf`)
- atelierAnchor: [SIL Open Font License 1.1](https://openfontlicense.org/) — <https://github.com/atelier-anchor/smiley-sans> (`seamstress/ui/assets/fonts/report-display.ttf`)

**Legal**

Seamstress was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.

<!-- credits:end -->

The post-game voice uses discord.py (MIT), davey (MIT), PyNaCl (Apache-2.0, with libsodium under ISC) and libopus (BSD-3-Clause, the copy bundled with pygame-ce). Their license texts ship in the app as `licenses/VOICE-THIRD-PARTY.txt`.
