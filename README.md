<img src="icons/128x128/io.github.waylonthomas_creator.FreshFive.png" width="96" alt="">

# Fresh Five

**Get more use out of your AI plan, and wait less for your next 5-hour reset.**

Your next 5-hour window normally doesn't start until you send a message, so every gap pushes your next reset later. Fresh Five sends a tiny "Ok" when a window ends. The next one is already counting down when you sit back down to work.

A native Linux app for Claude Code, Antigravity and Codex, with a live tray icon.

![The main window, settings and welcome screen](screenshot.png)

## What it does

- **Keeps your 5-hour window rolling.** After a reset, one tiny message starts the next window. Read [About Auto-OK](#about-auto-ok) first.
- **Every reset in one place**, with a countdown, how much is left, and the day and time your weekly limit resets.
- **Tells you what to use now**, and warns you when you are using a limit up too fast.
- **Notifications** when a limit runs low and when it is back.
- **Tray icon and compact view.** Closing the window keeps it running in the tray.
- **Only shows the tools you have.** Any one of the three is enough.

Limits are read from each tool's own report (`claude -p /usage`, `agy usage --json`, `codex app-server`). Reading them sends no message.

Your weekly limit stays the same. Fresh Five helps you fit more of it into the hours you work.

## Install

You need Linux with systemd, GTK 4, libadwaita 1.6 or newer, PyGObject and pycairo, and at least one of the three tools, logged in.

**Any distribution**, for your user only:

    git clone https://github.com/waylonthomas-creator/fresh-five.git
    cd fresh-five
    ./install.sh

Run it again to update, or `./install.sh --uninstall` to remove it.

**Arch and CachyOS**, as a package:

    git clone https://github.com/waylonthomas-creator/fresh-five.git
    cd fresh-five/packaging
    makepkg -si

It has been tested on CachyOS with KDE Plasma. GNOME needs an extension such as AppIndicator to show tray icons.

In a terminal, `fresh-five --text` prints a summary and `fresh-five --json` gives readings for scripts.

## About Auto-OK

Auto-OK is on by default. Nothing is sent until you finish the welcome screen, where you can turn it off for any tool, and you can change it later in Settings. It runs the official, unmodified command-line tool with your own login, as if you had typed the message yourself. Fresh Five never reads, stores or sends your login details. It does not raise any limit; it only changes when a window starts.

You are responsible for following each company's rules, which can change. When checked on 30 December 2026:

- **Antigravity:** the [terms](https://antigravity.google/terms) allow running the unmodified tool in headless mode. They don't mention starting windows on a schedule.
- **Codex:** the [documentation](https://learn.chatgpt.com/docs/non-interactive-mode) covers scripted and scheduled runs. The [terms](https://openai.com/policies/terms-of-use/) forbid getting around rate limits, and don't mention starting windows.
- **Claude:** the [consumer terms](https://www.anthropic.com/legal/consumer-terms) restrict automated access unless Anthropic permits it. Claude Code has a [scripted mode](https://code.claude.com/docs/en/headless), but whether this use is permitted is not clearly stated. A company can suspend an account it believes broke its rules.

This is not legal advice. If in doubt, turn Auto-OK off: everything else still works.

It also holds back during quiet hours, when 5% or less of the weekly limit is left, and for 10 minutes after each attempt.

## For developers

- `freshfive/tools.py` reads usage and sends the Ok
- `freshfive/logic.py` holds every decision and all the wording, with no side effects
- `freshfive/engine.py` runs the schedule and notifications
- `freshfive/app.py` is the window, `freshfive/welcome.py` the welcome screen, `freshfive/tray.py` the tray icon
- Tests: `python3 tests/test_logic.py` and `python3 tests/test_engine.py`

It runs as the user service `fresh-five.service`, which restarts it after a crash or freeze. Settings are in `~/.config/fresh-five`, readings and history in `~/.local/state/fresh-five`.

## Licence

[MIT](LICENSE). An independent app, not made, endorsed or sponsored by Anthropic, Google or OpenAI. Claude, Antigravity, Codex and other product names are trademarks of their owners.
