# tvwall

[繁體中文](README.md)

Play YouTube videos or live streams as your Linux wallpaper, with desktop icons still usable on top.

> A personal project. Feel free to use it, but maintenance and updates are not guaranteed.

## Requirements

- Linux Mint + Cinnamon (X11). Only tested on Linux Mint 22 / Cinnamon 6.2 with a single monitor. Other desktops and Wayland may not work.
- `mpv`, `curl`, `unzip`, and the Python 3 GTK 3 and XApp bindings. The installer tells you what is missing.

yt-dlp is downloaded into `bin/`. Deno is downloaded too if you don't have Node 22+.

## Install

```bash
git clone https://github.com/jobimyin/tvwall.git
cd tvwall
./install.sh
```

Remove the shortcuts: `./install.sh --uninstall`

## Usage

Double-click **tvwall** on the desktop. A small TV icon appears in the panel:

- **Left-click**: sound on/off (orange = on, grey = muted)
- **Right-click**: play URL from clipboard, favorites, recently played, pause, language, quit

First run: copy a YouTube URL → right-click → "Play URL from clipboard".

tvwall never changes your wallpaper settings. Quit it and your wallpaper is back.

Commands, handy for keyboard shortcuts: `./tvwall.py <YouTube URL> | mute | pause | fav | status | quit`

Settings, history and favorites are stored in `~/.config/tvwall/config.json`.

## Videos stopped playing?

YouTube probably changed something. Re-run `./install.sh` to update yt-dlp, then restart tvwall.

## Adding a language

Copy `locales/en.json` to a file named after the language code (e.g. `ko.json`), translate it, and restart tvwall.

## Disclaimer

Not affiliated with YouTube or Google. This project does not contain or distribute any video content. You are responsible for complying with YouTube's Terms of Service and copyright law.

## License

[MIT](LICENSE)
