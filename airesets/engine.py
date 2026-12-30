"""Keeps usage up to date, sends the "Ok" and raises notifications. Runs inside the app's main loop."""
import json
import os
import threading
import time

from gi.repository import GLib

from . import logic
from .tools import CONFIG_DIR, STATE_DIR, TIMERS, TOOLS, ToolError, active_timers

SETTINGS, STATE = CONFIG_DIR / 'settings.json', STATE_DIR / 'state.json'


def load(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(data, indent=1))
        os.replace(temp, path)
    except OSError as exc:
        print('Could not save', path, exc)


def load_settings():
    stored = load(SETTINGS)
    settings = {k: dict(v) if isinstance(v, dict) else v for k, v in logic.DEFAULTS.items()}
    settings['welcomed'] = settings['icons'] = bool(stored)  # settings from before these existed
    for key, default in logic.DEFAULTS.items():
        value = stored.get(key)
        if isinstance(default, dict):
            if isinstance(value, dict):
                settings[key].update({k: v for k, v in value.items() if k in default and isinstance(v, type(default[k]))})
        elif key.startswith('quiet_'):
            try:
                hour, minute = map(int, value.split(':'))
                if 0 <= hour < 24 and 0 <= minute < 60:
                    settings[key] = f'{hour:02d}:{minute:02d}'
            except (AttributeError, ValueError):
                pass
        elif isinstance(value, type(default)):
            settings[key] = value
    return settings


class Engine:
    def __init__(self, on_change, notify):
        """notify(id, title, body) shows a desktop notification."""
        self.on_change, self.notify = on_change, notify
        self.settings = load_settings()
        stored = load(STATE)
        self.states = {t.key: s if isinstance(s := stored.get(t.key), dict) else {} for t in TOOLS}
        self.history = [h for h in stored.get('history', []) if isinstance(h, dict)][-60:]
        self.due = {t.key: 0 for t in TOOLS}
        self.detect()
        self.busy = {}      # key: 'reading' or 'sending'
        self.timers = {}    # other timers: {unit: running}
        self.timers_at = 0
        self.visible = False
        self.warnings = []  # tools that just ran low, announced once every reading is in

    # ---------- helpers ----------

    def detect(self):
        """Find which tools this computer has. The rest of the app only deals with those not hidden in Settings."""
        self.installed = [t for t in TOOLS if t.installed()]
        self.choose()

    def choose(self):
        self.tools = [t for t in self.installed if self.settings['show'][t.key]]

    def welcome_done(self, auto):
        """auto: {key: wanted} for the tools shown. One installed later starts with Auto-OK off."""
        self.change(welcomed=True, auto={t.key: bool(auto.get(t.key)) for t in TOOLS})

    def others(self, tool):
        return [TIMERS[u] for u in tool.timers if self.timers.get(u)]

    def store(self):
        save(STATE, {**self.states, 'history': self.history})

    def change(self, **values):
        self.settings.update(values)
        save(SETTINGS, self.settings)
        self.choose()
        for tool in self.tools:  # a new setting may allow an "Ok" that was held back
            if not logic.running(self.states[tool.key], time.time()):
                self.due[tool.key] = 0
        self.on_change()

    def log(self, tool, text):
        self.history = (self.history + [{'at': time.time(), 'tool': tool.key, 'text': text}])[-60:]

    # ---------- the loop ----------

    def tick(self):
        now = time.time()
        if now >= self.timers_at:
            self.timers_at = now + 60
            self.detect()
            threading.Thread(target=lambda: GLib.idle_add(self.got_timers, active_timers()), daemon=True).start()
        while self.warnings and not self.busy:
            self.warn(self.warnings.pop(), now)
        for tool in self.tools:
            if now >= self.due[tool.key] and tool.key not in self.busy:
                self.start(tool, 'reading', tool.read)

    def got_timers(self, timers):
        if timers != self.timers:
            self.timers = timers
            self.on_change()
        return False

    def refresh(self, older_than=0):
        self.detect()
        for tool in self.tools:
            if time.time() - self.states[tool.key].get('at', 0) >= older_than:
                self.due[tool.key] = 0
        self.timers_at = 0
        self.tick()
        self.on_change()

    def start(self, tool, what, action):
        self.busy[tool.key] = what

        def work():
            try:
                result, error = action(), None
            except ToolError as exc:
                result, error = None, str(exc)
            except Exception as exc:  # a bug or a changed report must not stop the other tools
                print(f'{tool.name}: {type(exc).__name__}: {exc}')
                result, error = None, 'gave a usage report this app cannot read'
            GLib.idle_add(self.finished, tool, what, result, error)
        threading.Thread(target=work, daemon=True).start()

    def finished(self, tool, what, result, error):
        self.busy.pop(tool.key, None)
        (self.read if what == 'reading' else self.sent)(tool, result, error)
        self.store()
        self.on_change()
        return False

    # ---------- after a reading ----------

    def read(self, tool, result, error):
        now, state = time.time(), self.states[tool.key]
        if error:
            state.update(error=error, failures=state.get('failures', 0) + 1)
        else:
            before = dict(state)
            state.update(result, at=now, error=None, failures=0)
            sent = state.get('sent', 0)
            if not state['five']['reset'] and state['five']['left'] == 100 and now - sent < logic.COOLDOWN:
                state['five']['reset'] = sent + logic.SPAN  # accepted, but the usage report has not caught up
            self.announce(tool, before, state, now)
        self.due[tool.key] = logic.next_check(state, self.settings, now, self.visible, self.others(tool))
        if logic.should_send(tool.key, state, self.settings, now):
            # Another timer may be about to act on this same reset; give it its chance first.
            reset = state['five']['reset'] or before_reset(before)
            if self.others(tool) and reset and 0 <= now - reset < 120:
                self.due[tool.key] = reset + 120
            else:
                self.send(tool)

    def announce(self, tool, before, state, now):
        old, new = before.get('five') or {}, state['five']
        fresh = bool(old.get('reset') and (not new['reset'] or new['reset'] > old['reset'] + 600))
        if fresh:
            if new['reset'] and not state.get('sending'):
                self.log(tool, 'New window started')
            if state.pop('empty', False) and self.settings['notify_back']:
                self.notify(f'{tool.key}-back', f'{tool.name} is available again', 'Its 5-hour limit has reset.')
            state.pop('low', None)
        left = new['left']
        if left <= 0 and not state.get('empty'):
            state['empty'] = True
            self.log(tool, 'Limit reached')
        if left <= logic.LOW and not state.get('low') and logic.running(state, now):
            state['low'] = True
            self.warnings.append(tool)

    def warn(self, tool, now):
        five = self.states[tool.key]['five']
        if not self.settings['notify_low'] or not logic.running(self.states[tool.key], now):
            return
        left = five['left']
        body = f"It resets at {logic.clock(five['reset'], self.settings)}."
        spare = [(logic.left_now(s, now), t.name) for t in self.tools if t is not tool
                 and logic.usable_at(s := self.states[t.key], now) == now and logic.left_now(s, now) > left + 10]
        if spare:
            body += f' {max(spare)[1]} has {max(spare)[0]}% left.'
        self.notify(f'{tool.key}-low', f'{tool.name} is used up' if left <= 0 else f'{tool.name} has {left}% left', body)

    # ---------- sending the "Ok" ----------

    def send(self, tool):
        if self.busy.get(tool.key):
            return
        self.states[tool.key]['tried'] = time.time()
        self.store()
        model = self.settings['models'][tool.key]

        def action():
            tool.send_ok(model)
            time.sleep(3)
            try:
                return tool.read()
            except ToolError:
                return None
        self.start(tool, 'sending', action)
        self.on_change()

    def sent(self, tool, result, error):
        now, state = time.time(), self.states[tool.key]
        if error:
            self.log(tool, f"Couldn't send Ok: {tool.name} {error}")
            if not state.get('send_failed') and self.settings['notify_ok']:
                self.notify(f'{tool.key}-ok', f"Couldn't start {tool.name}'s window", f'{tool.name} {error}. Trying again in 10 minutes.')
            state['send_failed'] = True
            self.due[tool.key] = now + logic.COOLDOWN + 5
            return
        state.pop('send_failed', None)
        state['sent'] = now
        before = dict(state)
        if result and result['five']['reset']:
            state.update(result, at=now, error=None, failures=0)
        else:  # accepted, but not in the usage report yet
            state['five'] = {'left': 100, 'reset': now + logic.SPAN}
        self.log(tool, 'Sent Ok, new window started')
        state['sending'] = True
        self.announce(tool, before, state, now)
        state.pop('sending')
        self.due[tool.key] = now + 120
        if self.settings['notify_ok']:
            self.notify(f'{tool.key}-ok', f"{tool.name}'s 5-hour window has started",
                        f"It resets at {logic.clock(state['five']['reset'], self.settings)}.")


def before_reset(before):
    return (before.get('five') or {}).get('reset')
