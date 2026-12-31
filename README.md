<p align="center">
  <img src="docs/banner.png" alt="Fresh Five: get more use out of your AI plan. Wait less for your next 5-hour reset.">
</p>

<p align="center">
  <a href="https://github.com/waylonthomas-creator/fresh-five/releases/latest"><img src="https://img.shields.io/github/v/release/waylonthomas-creator/fresh-five?color=0062ff&label=download" alt="Latest release"></a>
  <a href="https://github.com/waylonthomas-creator/fresh-five/actions/workflows/tests.yml"><img src="https://github.com/waylonthomas-creator/fresh-five/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/GTK_4-libadwaita-f26e00" alt="Built with GTK 4 and libadwaita">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-eb2846" alt="MIT licence"></a>
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#what-you-get"><b>Features</b></a> ·
  <a href="#about-auto-ok"><b>About Auto-OK</b></a> ·
  <a href="https://github.com/waylonthomas-creator/fresh-five/issues"><b>Report a problem</b></a>
</p>

Your 5-hour window doesn't start until you send a message. Step away after one ends, and your next reset moves further away too. **Fresh Five keeps the window rolling:** when one ends, it sends a tiny "Ok" so the next is already counting down when you sit back down.

<p align="center">
  <img src="docs/how-it-helps.png" width="860" alt="Without Fresh Five, a three-hour break leaves two windows in a day. With it, windows run back to back and three fit.">
</p>

It doesn't raise any limit, and your weekly limit stays the same. It helps you fit more of it into the hours you work.

## What you get

| | |
|---|---|
| **Windows that keep rolling** | A tiny message starts the next 5 hours after a reset. It is only sent when no window is running. |
| **Every reset at a glance** | Live countdowns, how much is left, and the day and time your weekly limit resets. |
| **The best tool to use now** | One clear suggestion, based on what is left and what resets first. |
| **A warning before you run out** | See when you'll hit the limit at your current pace, and get a notification when it runs low or comes back. |
| **A live tray icon** | One ring per tool shows the time left, even with the window closed. |
| **Quiet hours** | Pause overnight, and time your first reset for the middle of your working day. |
| **Your choice of model** | The smallest sends the Ok unless you pick another. |
| **Looks at home on Linux** | Native GTK 4 and libadwaita, light and dark, with a compact view. |

<p align="center">
  <img src="screenshot.png" alt="The main window in light mode, settings, the compact view and the welcome screen">
</p>

## Works with

**Claude Code**, **Antigravity** and **Codex**. Any one of them is enough, and only the ones you have are shown.

## Install

You need Linux with systemd, GTK 4 and libadwaita 1.6 or newer, and at least one of the tools above, installed and logged in.

**Arch and CachyOS:** download the package from the [latest release](https://github.com/waylonthomas-creator/fresh-five/releases/latest), then:

```bash
sudo pacman -U fresh-five-*.pkg.tar.zst
```

**Any distribution**, for your user only:

```bash
git clone https://github.com/waylonthomas-creator/fresh-five.git
cd fresh-five
./install.sh
```

If something is missing, the installer says which packages to add on Arch, Fedora, Debian and Ubuntu. Run it again to update, or use `./install.sh --uninstall` to remove it.

Used daily on CachyOS with KDE Plasma. GNOME needs an extension such as AppIndicator to show tray icons.

<details>
<summary><b>Use it from a terminal</b></summary>

```bash
fresh-five            # open the window
fresh-five --text     # print a summary
fresh-five --json     # readings for scripts and panels
```

</details>

## About Auto-OK

Auto-OK is on by default, but nothing is sent until you finish the welcome screen. You can turn it off there or in Settings, for any tool.

It runs the official, unmodified command-line tool with your own login, as if you had typed the message yourself. **Fresh Five never reads, stores or sends your login details.** It holds back during quiet hours, when 5% or less of your weekly limit is left, and for 10 minutes after each attempt.

You are responsible for following each company's rules, which can change. When checked on 30 December 2026:

- **Antigravity:** the [terms](https://antigravity.google/terms) allow running the unmodified tool in headless mode. They don't mention starting windows on a schedule.
- **Codex:** the [documentation](https://learn.chatgpt.com/docs/non-interactive-mode) covers scripted and scheduled runs. The [terms](https://openai.com/policies/terms-of-use/) forbid getting around rate limits, and don't mention starting windows.
- **Claude:** the [consumer terms](https://www.anthropic.com/legal/consumer-terms) restrict automated access unless Anthropic permits it. Claude Code has a [scripted mode](https://code.claude.com/docs/en/headless), but whether this use is permitted is not clearly stated. A company can suspend an account it believes broke its rules.

This is not legal advice. If in doubt, turn Auto-OK off: everything else still works.

## For developers

Limits come from each tool's own report (`claude -p /usage`, `agy usage --json`, `codex app-server`). Reading them sends no message.

- `freshfive/tools.py` reads usage and sends the Ok
- `freshfive/logic.py` holds every decision and all the wording, with no side effects
- `freshfive/engine.py` runs the schedule and notifications
- `freshfive/app.py` is the window, `freshfive/welcome.py` the welcome screen, `freshfive/tray.py` the tray icon
- Tests: `python3 tests/test_logic.py` and `python3 tests/test_engine.py`

It runs as the user service `fresh-five.service`, which restarts it after a crash or freeze. Settings are in `~/.config/fresh-five`, readings and history in `~/.local/state/fresh-five`.

Ideas and fixes are welcome. For a problem, please include the report from **About > Troubleshooting**.

## Licence

[MIT](LICENSE). An independent app, not made, endorsed or sponsored by Anthropic, Google or OpenAI. Claude, Antigravity, Codex and other product names are trademarks of their owners.
