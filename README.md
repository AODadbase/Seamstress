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
  <a href="#post-game-report-on-discord">Discord reports</a> ·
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

First time? Follow these steps; it takes about 5 minutes. Each step says what you should see when it's done, so you know it worked before moving on.

### Step 1: Download

Open the [Releases](../../releases/latest) page, scroll down to **Assets** and download the file for your computer:

| Your computer | Download |
|---|---|
| Windows 10 / 11 | `Seamstress-Setup.exe` (recommended) |
| Windows, without installing | `Seamstress-Windows-portable.zip` |
| Mac with Apple silicon (M1 / M2 / M3 / M4), macOS 14.2 or later | `Seamstress.dmg` |

> Not sure which chip your Mac has? Click the Apple logo in the top-left corner → **About This Mac**. If "Chip" starts with Apple M, you're good.

### Step 2: Install

**Windows**

1. Double-click `Seamstress-Setup.exe` and keep pressing Next. No administrator rights needed.
2. If a blue "Windows protected your PC" box appears, press **More info** → **Run anyway**. (Seamstress is a personal project without a paid code-signing certificate, so Windows doesn't recognize it.)
3. Portable version: unzip it into any folder and double-click `Seamstress.exe` inside.

**Mac**

1. Double-click `Seamstress.dmg` and drag the Seamstress icon onto the Applications folder next to it.
2. If the first launch says the developer can't be verified: **right-click** Seamstress in Applications → **Open** → **Open** again.
   On newer macOS without that button: **System Settings → Privacy & Security**, scroll down and press **Open Anyway** next to Seamstress.
3. When macOS asks for "System Audio Recording" (or "Screen & System Audio Recording"), press **Allow**. Seamstress only uses it to set volumes and hear the beat; it records nothing.

**You should see**: a dark blue window, a short opening animation, then the setup guide.

### Step 3: Click through the 5-page setup guide

From page 2 on you can go **Back**, and you can skip the last three pages (**Skip this step** / **Maybe later**). Everything can be changed later in **⚙ Settings**.

1. **Language**: pick one and press Next.
2. **Music player**: pick the app you normally listen with (NetEase Cloud Music can do the most), then press **Test**.
   - If you hear a song, press **I can hear it, use this player**.
   - If not: make sure that player is installed and you've signed in once; QQ Music and Kugou need you to open them and play any song first. If it still fails, pick another player. Local music files work with every player.
3. **Moments**: every moment that switches the music (lobby, champ select, first blood, Baron, pentakill, victory, …). Click one to grey it out and turn it off. If unsure, leave them all on.
4. **Switching rules**: when to switch and how long to wait. If it doesn't make sense yet, just press Next; the defaults are good.
5. **Playing with friends?**
   - **Party sync**: leave it on. When friends with Seamstress are in your League party, you all hear the same song. Nothing to fill in.
   - **Discord reports**: if you want post-game reports in Discord, press **Set up after this** and see step 5 below; otherwise press **Done**.

The last page says setup is complete; press **Start**.

**You should see**: the main screen, a row of moment cards, each showing the song it will play.

### Step 4: Play a game

Open and sign in to the League client as usual. Leave Seamstress open; you don't need to touch it.

- The **Client** light at the top turns green when it's connected.
- From then on, the music follows you through lobby, queue, champ select and the game.
- While Seamstress runs, it turns off only the "Music" slider in League's sound settings (abilities, voices and ambience stay) and restores it when you quit. **The very first time, this takes effect from the next game**, so hearing League's own music in that first game is normal.

To change a song, click any card; the song picker opens on the right. See [Picking music](#picking-music).

### Step 5 (optional): Send reports to Discord

After each game Seamstress can post a report image (everyone's rating, title, a one-line comment and a trends chart) to your Discord channel. The easiest way:

1. Open **⚙ Settings → Report / Overlay** and pick the **Report with buttons (official bot)** card.
2. Press **Add Seamstress to a server**. Discord opens in your browser: pick your server and press **Authorize**.
3. Back in Seamstress, pick the channel for reports and press **Send a test**. A test message in the channel means it worked.

Authorizing needs the server's "Manage Server" permission. If you don't have it, you don't need to chase anyone:

- **The bot is already in the server** (someone added it before): press **Copy code** in Settings, go to the text channel you want reports in, type `/connect` (`/连接软件` in Chinese), paste the code into `code` and send it. Seamstress connects by itself.
- **The bot isn't in the server yet**: press **Send to an admin** and send them the copied message. Once they click the link, you're connected.

More options (webhook, your own bot, post-game voice) and **reports without the app open, via `/link`**, are in [Post-game report on Discord](#post-game-report-on-discord).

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

When a game ends, a report can appear in Discord automatically. There are two ways; use either or both:

| | Sent by the Seamstress app | Without the app: cloud bot `/link` |
|---|---|---|
| What you do | Pick a sending option in Settings → Report / Overlay (one of three below) | Send `/link` once in your server |
| When it posts | As soon as the end-of-game screen appears | 1–8 minutes after the game |
| What's in it | Everything: achievements, Hall of Fame, SS coins, bets, AI comments | Ratings, titles, comments, trends and dimensions; none of the local-only extras |
| Game modes | Every League mode, including ARAM: Mayhem | Rotating modes such as ARAM: Mayhem can't be reported (see "Cloud limits" below) |

When both post the same game in the same server, usually only the app's report is kept. You can still get two copies if the app sends by webhook or through a relay you deployed yourself, or if the app posts later than the cloud bot.

#### From the app: three options

In **Settings → Report / Overlay**, pick one card:

- **Report with buttons (official bot, recommended)**: press **Add Seamstress to a server**, pick the server in Discord and authorize, then pick a channel back in the app and press **Send a test**.
  - You need the server's "Manage Server" permission. If you don't have it, press **Send to an admin** and send them the link. Once they click it, this connects by itself (it keeps waiting across restarts; the link is valid for an hour).
  - **The bot is already in the server** (someone added it): no admin needed. Press **Copy code**, type `/connect` (`/连接软件` in Chinese) in the text channel you want reports in, paste the code into `code` and send it. Seamstress connects by itself, and can post only to the channel where you sent the command. A code is valid for an hour and works once.
  - The server's name is shown once connected; if it's the wrong one, press **Not this server?** and start over.
  - The official bot posts up to 40 reports an hour per channel and 10 a minute per link (teammates posting the same game don't count). If a game's report is rate limited, the report chip in the header says it wasn't posted.
- **Report image only (webhook)**: create a webhook in the channel's settings → Integrations → Webhooks and paste its address (copying it and switching back to Seamstress also works). No menus or buttons.
- **Your own bot**: create an application in the Discord Developer Portal, paste the bot token and press **Connect**; servers and channels are listed for you. Only this option can do [post-game voice](#post-game-voice-in-discord).

#### Without the app: `/link`

When the official Seamstress bot is in your server, anyone can link their Riot ID to it. After that, whenever you play League **while in one of the server's voice channels**, a report is posted after the game even if Seamstress isn't running on your computer.

The bot knows you're playing from your Discord "Playing" status, so the **Discord desktop app** must be open on the PC you play on, with activity sharing turned on under **User Settings → Activity Privacy**.

1. In any channel of the server, type `/link` (`/绑定` in Chinese) and fill `riot_id` with `Name#TAG` (shown at the top right of the League client, e.g. `Faker#KR1`). Leave `region` empty to detect it automatically.
2. The bot shows the account's current summoner icon. If it's yours, press **That's me, link it** within 10 minutes.
3. Join a voice channel and play. 1–8 minutes after the game, the report appears in **the voice channel's own text chat**, and the bot joins the voice channel to read a short recap, then leaves.

To stop: type `/unlink` (`/解绑`).

#### Cloud limits

The cloud bot can only get data from Riot's official API, so:

- **Rotating modes such as ARAM: Mayhem can't be reported**: Riot doesn't give third parties the details of those games. If you have the Seamstress app open, it still posts them (its data comes from your own client).
- Teamfight Tactics isn't reported.
- Things only the app on your computer has are missing: achievements, Hall of Fame, SS coins, bets / duels, average rank, the AI comments on the report card.
- It's slower than the app: at least 1 minute and up to about 8 minutes after the game.
- It only posts while you are in one of that server's voice channels and the Discord desktop app shows you as playing League.

#### What's in a report

- **One card for the game.** Your team in ranking order, each player with a rating and a title for this game, next to the lead curve.
- **A comment and a title for every player.** Whoever finished at the bottom and really did play badly gets a roast line and a roast title instead; if the whole team lost badly, the team gets a line too. Comments can be turned off in Settings.
- **Trends.** A second image shows every player's rating through the game. Reports with buttons have a menu under it that lets anyone pick which lines to show; the redrawn chart is visible only to the person who picked.
- **Per-player dimensions.** In reports with buttons, pick a player from the menu to see their radar and the breakdown of each dimension, again visible only to you.

The same report opens in the app on the **Party** screen, where you can expand each player's dimensions and switch trend lines on and off.

Both button options go through a relay: the official bot through the official relay, your own bot through the relay party sync uses. If you deployed your own relay before 2.1.0, deploy it once more (**Settings → Party sync → Use my own relay**, press **Deploy again**) to get the line menu and the per-player pages.

### Fairer ratings

The rating takes into account the champion you played, the rank of the lobby and your lane matchup, so a support, a tank or someone stuck in a hard matchup is judged fairly next to everyone else.

- **Optional OP.GG reference data.** After a game Seamstress can look up public statistics for the champions and matchups in that game on OP.GG. Only champion and matchup names are sent, never player names or IDs. Turn it off under **Settings → Report / Overlay**.
- **Local data stays local.** Seamstress also keeps anonymous running totals on your computer to calibrate ratings. Older data fades out with each patch, and anything older than a year is cleared automatically. You can turn this off in the same place.

### Post-game voice in Discord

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

### AI post-game voice (optional)

**Settings → Report / Overlay → Post-game voice → Voice version** switches between two versions:

- **Classic** (the default): pool lines read by your computer's own voice, free and offline.
- **AI** has DeepSeek write a fresh line-up and an Azure neural voice read it. You enter your own keys. They stay on your computer and never go into the installer or the logs. Calls are billed to your own accounts at a few cents per game, and Azure's free tier covers 500K characters a month.

The AI version has a **Daily limit** (games): 30 by default, 0 = no limit. The settings page shows today's usage and an approximate cost. If anything goes wrong, that game falls back to Classic automatically: a missing or wrong key, a timeout, an exhausted quota or the daily limit. With only a DeepSeek key, your system voice reads the AI text.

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

**I used `/link` but no report shows up after a game.**
Check three things: you were in one of that server's **voice channels** while playing; the game wasn't a rotating mode such as ARAM: Mayhem (the cloud can't get its data, see [Cloud limits](#cloud-limits)); and the Discord desktop app was open on your gaming PC with activity sharing turned on (User Settings → Activity Privacy) and your status not set to Invisible. The report usually appears in the voice channel's own text chat 1–8 minutes after the game.

**I sent `/connect` but the app didn't react.**
First read the bot's reply (only you can see it); it says what went wrong. A code is valid for an hour and works once: to get a new one, go back to **Settings → Report / Overlay**, press **Stop waiting** (if it's shown), then **Copy code**. You must be able to post in the channel where you send the command.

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

Every push to `main` builds Windows and Mac packages on GitHub Actions and publishes a Release named after `APP_VERSION` in `seamstress/version.py`.

---

## License

Seamstress's source code is released under the [GNU General Public License, version 3 (GPL-3.0)](LICENSE). You may use, change and share it freely, but if you share a modified version, it must also be GPL-3.0 and come with its source code.

Fonts, icons, tarot images, the Gwen artwork and the scissors are not covered by the GPL; each keeps its own license. See [Credits](#credits) below and [NOTICE.md](NOTICE.md).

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
