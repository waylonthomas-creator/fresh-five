# AI Resets

See when your 5-hour and weekly limits for Claude Code, Antigravity and Codex reset, and which one to use now. A native Linux app with a live tray icon.

![The main window, settings and welcome screen](screenshot.png)

## What it does

- **Every reset in one place**, with a countdown, how much is left, and the day and time your weekly limit resets.
- **Tells you what to use now**, and warns you when you are using a limit up too fast.
- **Notifications** when a limit runs low and when it is back.
- **Auto-OK:** after a reset, one tiny message starts the next 5-hour window. Read [About Auto-OK](#about-auto-ok) first.
- **Tray icon and compact view.** Closing the window keeps it running in the tray.
- **Only shows the tools you have.** Any one of the three is enough.

Limits are read from each tool's own report (`claude -p /usage`, `agy usage --json`, `codex app-server`). Reading them sends no message.

## Install

You need Linux with systemd, GTK 4, libadwaita 1.6 or newer, PyGObject and pycairo, and at least one of the three tools, logged in.

**Any distribution**, for your user only:

    git clone https://github.com/waylonthomas-creator/ai-resets.git
    cd ai-resets
    ./install.sh

Run it again to update, or `./install.sh --uninstall` to remove it.

**Arch and CachyOS**, as a package:

    git clone https://github.com/waylonthomas-creator/ai-resets.git
    cd ai-resets/packaging
    makepkg -si

It has been tested on CachyOS with KDE Plasma. GNOME needs an extension such as AppIndicator to show tray icons.

In a terminal, `ai-resets --text` prints a summary and `ai-resets --json` gives readings for scripts.

## About Auto-OK

Auto-OK is on by default. Nothing is sent until you finish the welcome screen, where you can turn it off for any tool, and you can change it later in Settings. It runs the official, unmodified command-line tool with your own login, as if you had typed the message yourself. AI Resets never reads, stores or sends your login details. It does not add to your limits; it only changes when a window starts.

You are responsible for following each company's rules, which can change. When checked on 30 December 2026:

- **Antigravity:** the [terms](https://antigravity.google/terms) allow running the unmodified tool in headless mode. They don't mention starting windows on a schedule.
- **Codex:** the [documentation](https://learn.chatgpt.com/docs/non-interactive-mode) covers scripted and scheduled runs. The [terms](https://openai.com/policies/terms-of-use/) forbid getting around rate limits, and don't mention starting windows.
- **Claude:** the [consumer terms](https://www.anthropic.com/legal/consumer-terms) restrict automated access unless Anthropic permits it. Claude Code has a [scripted mode](https://code.claude.com/docs/en/headless), but whether this use is permitted is not clearly stated. A company can suspend an account it believes broke its rules.

This is not legal advice. If in doubt, turn Auto-OK off: everything else still works.

It also holds back during quiet hours, when 5% or less of the weekly limit is left, and for 10 minutes after each attempt.

## For developers

- `airesets/tools.py` reads usage and sends the Ok
- `airesets/logic.py` holds every decision and all the wording, with no side effects
- `airesets/engine.py` runs the schedule and notifications
- `airesets/app.py` is the window, `airesets/welcome.py` the welcome screen, `airesets/tray.py` the tray icon
- Tests: `python3 tests/test_logic.py` and `python3 tests/test_engine.py`

It runs as the user service `ai-resets.service`, which restarts it after a crash or freeze. Settings are in `~/.config/ai-resets`, readings and history in `~/.local/state/ai-resets`.

## Licence

[MIT](LICENSE). An independent app, not made, endorsed or sponsored by Anthropic, Google or OpenAI. Claude, Antigravity, Codex and other product names are trademarks of their owners.
