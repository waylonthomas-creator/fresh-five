"""The window, the compact view, settings and the application itself."""
import datetime as dt
import os
import platform
import socket
import subprocess
import threading
import time

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gtk, Pango, PangoCairo

from . import VERSION, logic
from .engine import Engine
from .tools import SPAN, TIMERS, TOOLS
from .tray import Tray, rgb
from .welcome import Welcome

APP_ID = 'local.ai_resets'
WEBSITE = 'https://github.com/waylonthomas-creator/ai-resets'
NOT_LOGGED_IN = 'is not logged in'
SERVICE = 'ai-resets.service'  # starts the app at login, and again if it crashes or freezes
HORIZON = 12 * 3600
AMBER, RED = '#e5a50a', '#e0443e'

CSS = '''
.advice { font-size: 19px; font-weight: 700; }
.count { font-size: 25px; font-weight: 600; font-feature-settings: "tnum"; }
.compact .count { font-size: 17px; }
.secs { font-size: 14px; font-weight: 500; font-feature-settings: "tnum"; }
.compact .secs { font-size: 12px; }
.name { font-size: 15px; font-weight: 600; }
.small { font-size: 13px; }
.soft { color: alpha(currentColor, .72); }
.tag { font-size: 12px; font-weight: 600; padding: 1px 7px; border-radius: 6px; background: alpha(currentColor, .1); }
.tool { padding: 14px 16px; border-radius: 14px; }
.compact .tool { padding: 8px 12px; border-radius: 10px; }
.more { font-size: 13px; font-weight: 400; color: alpha(currentColor, .72); padding: 2px 8px; min-height: 22px; margin: -2px -8px -5px 0; }
.warn { color: @warning_color; }
.bad { color: @error_color; }
'''


def alive():
    """Tell systemd the app is still responding. It restarts the app if this stops."""
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK) as s:
                s.sendto(b'WATCHDOG=1', '\0' + address[1:] if address[0] == '@' else address)
        except OSError:
            pass


def find_app(tool):
    apps = Gio.AppInfo.get_all()
    return next((a for a in apps if a.get_id() == f'{tool.launcher}.desktop'), None) or next(
        (a for a in apps if a.get_name() == tool.name), None)


def tool_icon(tool, size, own=False):
    """The tool's initial on its colour, or with `own` the icon its maker installed on this computer."""
    if not own:
        return badge(tool, size)
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    app = None if theme.has_icon(tool.icon) else find_app(tool)
    if theme.has_icon(tool.icon):
        return Gtk.Image(icon_name=tool.icon, pixel_size=size)
    if app and app.get_icon():
        return Gtk.Image(gicon=app.get_icon(), pixel_size=size)
    return badge(tool, size)


def badge(tool, size):
    image = Gtk.Image(pixel_size=size)
    image.set_from_paintable(Badge(tool))
    return image


class Badge(GObject.Object, Gdk.Paintable):
    def __init__(self, tool):
        super().__init__()
        self.tool = tool

    def do_get_intrinsic_width(self):
        return 48

    def do_get_intrinsic_height(self):
        return 48

    def do_snapshot(self, snapshot, width, height):
        cr = snapshot.append_cairo(Graphene.Rect().init(0, 0, width, height))
        cr.set_source_rgb(*rgb(self.tool.colour))
        rounded(cr, width * .06, height * .06, width * .88, height * .88, width * .22)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face('sans-serif', 0, 1)
        cr.set_font_size(height * .5)
        box = cr.text_extents(self.tool.name[0])
        cr.move_to(width / 2 - box.width / 2 - box.x_bearing, height / 2 - box.height / 2 - box.y_bearing)
        cr.show_text(self.tool.name[0])


def set_at_login(on):
    return subprocess.run(['systemctl', '--user', '-q', 'enable' if on else 'disable', SERVICE], timeout=20,
                          stderr=subprocess.DEVNULL).returncode == 0


def label(css='', text='', **kw):
    w = Gtk.Label(label=text, xalign=kw.pop('xalign', 0), **kw)
    w.set_css_classes(css.split())
    return w


def box(vertical=False, spacing=0, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing, **kw)


def rounded(cr, x, y, w, h, r):
    r, q = min(r, w / 2, h / 2), 1.5707963
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -q, 0)
    cr.arc(x + w - r, y + h - r, r, 0, q)
    cr.arc(x + r, y + h - r, r, q, 2 * q)
    cr.arc(x + r, y + r, r, 2 * q, 3 * q)
    cr.close_path()


class Meter(Gtk.DrawingArea):
    """How much is left, with a mark at how much time is left. A bar short of the mark is running down fast."""

    def __init__(self, colour):
        super().__init__(content_height=14, hexpand=True)
        self.colour, self.left, self.mark = colour, 0, None
        self.set_draw_func(self.draw)

    def show(self, left, mark):
        if (left, mark) != (self.left, self.mark):
            self.left, self.mark = left, mark
            self.queue_draw()

    def draw(self, _area, cr, width, _height):
        c = self.get_color()
        cr.set_source_rgba(c.red, c.green, c.blue, .15)
        rounded(cr, 0, 4, width, 6, 3)
        cr.fill()
        if self.left:
            cr.set_source_rgb(*rgb(RED if self.left <= 5 else AMBER if self.left <= logic.LOW else self.colour))
            rounded(cr, 0, 4, max(6, width * self.left / 100), 6, 3)
            cr.fill()
        if self.mark is not None:
            x = max(0, min(width - 2, width * self.mark - 1))
            cr.set_source_rgba(c.red, c.green, c.blue, .9)
            rounded(cr, x, 0, 2, 14, 1)
            cr.fill()


class Card(Gtk.Box):
    def __init__(self, tool, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.tool, self.window, self.engine = tool, window, window.engine
        self.set_css_classes(['card', 'tool'])
        top = box(spacing=12)
        self.icon = tool_icon(tool, 38, self.engine.settings['icons'])
        top.append(self.icon)
        names = box(True, 1, valign=Gtk.Align.CENTER, hexpand=True)
        first = box(spacing=8)
        first.append(label('name', tool.name))
        self.tag = label('tag', 'Resets first', visible=False, valign=Gtk.Align.CENTER)
        first.append(self.tag)
        self.when = label('small soft', ellipsize=Pango.EllipsizeMode.END)
        names.append(first)
        names.append(self.when)
        top.append(names)
        count = box(spacing=5, valign=Gtk.Align.CENTER)
        self.big, self.secs = label('count'), label('secs soft', width_chars=3, xalign=1)
        for part in (self.big, self.secs):
            part.set_valign(Gtk.Align.BASELINE_FILL)
            count.append(part)
        self.start = Gtk.Button(label='Start now', valign=Gtk.Align.CENTER, visible=False,
                                tooltip_text=f'Send {tool.name} an “Ok” to start its 5-hour window')
        self.start.connect('clicked', lambda *_: self.engine.send(tool))
        self.spinner = Adw.Spinner(visible=False, width_request=18, height_request=18)
        top.append(self.spinner)
        top.append(count)
        top.append(self.start)
        self.append(top)

        self.body = box(True, 6, margin_top=10)
        self.meter = Meter(tool.colour)
        self.body.append(self.meter)
        line = box(spacing=12)
        self.left, self.week = label('small', hexpand=True), label('small soft')
        line.append(self.left)
        line.append(self.week)
        self.body.append(line)
        line = box(spacing=12)
        self.auto = label('small soft', hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.more = Gtk.ToggleButton(label='Details', css_classes=['flat', 'more'])
        line.append(self.auto)
        line.append(self.more)
        self.body.append(line)
        self.details = box(True, 4, margin_top=8)
        self.facts = label('small soft', wrap=True, selectable=False)
        self.details.append(self.facts)
        launch = Gtk.Button(label=f'Open {tool.name}', halign=Gtk.Align.START, margin_top=6, visible=bool(find_app(tool)))
        launch.connect('clicked', self.open_tool)
        self.details.append(launch)
        revealer = Gtk.Revealer(child=self.details)
        self.more.bind_property('active', revealer, 'reveal-child', 0)
        self.body.append(revealer)
        self.append(self.body)

    def open_tool(self, *_):
        app = find_app(self.tool)
        if app:
            env = dict(os.environ)
            token = self.get_display().get_app_launch_context().get_startup_notify_id(app, [])
            if token:
                env['XDG_ACTIVATION_TOKEN'] = token
            try:  # in a scope of its own, so it stays open when AI Resets quits or restarts
                subprocess.Popen(['systemd-run', '--user', '--scope', '--collect', '--quiet', '--slice=app.slice',
                                  'gtk-launch', app.get_id()], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            except OSError:
                pass
        self.window.toast(f"Couldn't find the {self.tool.name} app")

    def layout(self, compact):
        self.icon.set_pixel_size(24 if compact else 38)
        self.body.set_visible(not compact)

    def show(self, first, now):
        tool, settings = self.tool, self.engine.settings
        state, others, busy = self.engine.states[tool.key], self.engine.others(tool), self.engine.busy.get(tool.key)
        compact = settings['compact']
        big, secs, when = logic.describe(state, settings, now)
        left, week, out = logic.left_now(state, now), logic.week_left(state, now), logic.runs_out(state, now)
        stale = state.get('error') and state.get('five')
        ready = big == 'Ready'
        sending = busy == 'sending'
        if sending:
            when = 'Starting its window'
        elif stale and not compact:
            when = f"Not updating since {logic.clock(state['at'], settings, now)}"
        elif compact and left is not None:
            when = f'{left}% left' if week != 0 else 'Week used up'
        self.big.set_text(big)
        self.big.set_visible(not (ready and not compact and not sending) or week == 0)
        self.secs.set_text(secs)
        self.secs.set_visible(bool(secs))
        self.when.set_text(when)
        self.when.set_css_classes(['small', 'warn' if stale and not sending else 'soft'])
        self.when.set_tooltip_text(f"{tool.name} {state['error']}" if state.get('error') else None)
        self.tag.set_visible(first)
        self.start.set_visible(ready and not sending and not compact and week != 0)
        self.spinner.set_visible(sending)

        weekly_out = week == 0
        reset = (state.get('five') or {}).get('reset')
        mark = (reset - now) / SPAN if logic.running(state, now) and not weekly_out else None
        self.meter.show(0 if weekly_out else left or 0, None if mark is None else round(mark, 3))
        self.meter.set_tooltip_text(f'{left}% of the limit and {round(mark * 100)}% of the time left' if mark else None)
        text = '' if left is None else f'{left}% left'
        if out and not weekly_out:
            text += f', out by {logic.clock(out, settings)} at this pace'
        if weekly_out:
            text = 'Nothing left this week'
        self.left.set_text(text)
        low = left is not None and left <= logic.LOW
        self.left.set_css_classes(['small'] + (['bad'] if weekly_out or left is not None and left <= 5 else ['warn'] if low or out else []))
        self.week.set_text('' if week is None else f'Week {week}% left')
        self.week.set_css_classes(['small', 'bad' if week is not None and week <= 5 else
                                   'warn' if week is not None and week <= logic.LOW else 'soft'])
        self.auto.set_text(logic.auto_text(tool.key, state, settings, now, others))
        if self.more.get_active():
            self.facts.set_text('\n'.join(self.details_text(state, others, settings, now)))
        spoken = f'{tool.name}. {big} {secs}. {when}. {text}'
        self.update_property([Gtk.AccessibleProperty.LABEL], [spoken])

    def details_text(self, state, others, settings, now):
        lines = []
        week, other = state.get('week'), state.get('other')
        if week and week['reset']:
            day = dt.datetime.fromtimestamp(week['reset']).strftime('%A')
            lines.append(f"Weekly limit resets {day} at {logic.clock(week['reset'], settings)}")
        if other:
            until = f", resets {logic.clock(other['reset'], settings, now)}" if other['reset'] else ''
            lines.append(f"{other['name']}: {other['left']}% left{until}")
        lines.append(f"Last Ok from this app: {past(state['sent'], settings, now)}" if state.get('sent')
                     else 'No Ok sent from this app yet')
        if others:
            lines.append(f"Also started by {' and '.join(others)}")
        if state.get('at'):
            lines.append(f"Checked {past(state['at'], settings, now)}")
        if state.get('error'):
            lines.append(f"{self.tool.name} {state['error']}")
            if state['error'] == NOT_LOGGED_IN:
                lines.append(f'Log in to {self.tool.name} first, then press Refresh here.')
        if logic.running(state, now):
            lines.append('The mark on the bar shows how much time is left. If the bar is shorter, you are using it up early.')
        return lines


def past(stamp, settings, now):
    if now - stamp < 90:
        return 'just now'
    if now - stamp < 3600:
        return f'{round((now - stamp) / 60)} minutes ago'
    t, today = dt.datetime.fromtimestamp(stamp), dt.datetime.fromtimestamp(now).date()
    text = logic.clock(stamp, settings)
    return f'at {text}' if t.date() == today else f"{t.strftime('%A')} at {text}"


class Timeline(Gtk.DrawingArea):
    """One lane per tool: the current window, then the ones expected after it."""
    LANE, TOP, LEFT = 34, 24, 88

    def __init__(self, engine):
        super().__init__(hexpand=True, has_tooltip=True)
        self.engine, self.lanes = engine, []
        self.set_draw_func(self.draw)
        self.connect('query-tooltip', self.tooltip)

    def show(self, tools, now):
        self.now = now
        e = self.engine
        self.lanes = [(t, logic.forecast(t.key, e.states[t.key], e.settings, now, HORIZON, e.others(t))) for t in tools]
        self.set_content_height(self.TOP + self.LANE * len(tools))
        self.queue_draw()

    def text(self, cr, words, x, y, right=None, alpha=1.0):
        layout = self.create_pango_layout(words)
        font = self.get_pango_context().get_font_description().copy()
        font.set_absolute_size(12.5 * Pango.SCALE)
        layout.set_font_description(font)
        if right is not None and x + layout.get_pixel_size()[0] > right:
            return
        c = self.get_color()
        cr.set_source_rgba(c.red, c.green, c.blue, alpha)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)

    def x(self, stamp, width):
        return self.LEFT + (stamp - self.now) / HORIZON * (width - self.LEFT)

    def draw(self, _area, cr, width, height):
        if not self.lanes:
            return
        now, settings, c = self.now, self.engine.settings, self.get_color()
        if settings['quiet']:  # shade quiet hours, minute by minute edges
            stamp = now
            while stamp < now + HORIZON:
                end = logic.quiet_until(settings, stamp)
                if end:
                    a, b = self.x(stamp, width), min(width, self.x(end, width))
                    cr.set_source_rgba(c.red, c.green, c.blue, .07)
                    cr.rectangle(a, self.TOP - 2, b - a, height - self.TOP + 2)
                    cr.fill()
                    stamp = end
                stamp += 60
        self.text(cr, 'Now', self.LEFT, 0, alpha=.72)
        tick = dt.datetime.fromtimestamp(now).replace(minute=0, second=0, microsecond=0)
        for _ in range(int(HORIZON / 3600) + 1):
            tick += dt.timedelta(hours=1)
            x = self.x(tick.timestamp(), width)
            if tick.hour % 3 or not self.LEFT + 36 < x < width:
                continue
            cr.set_source_rgba(c.red, c.green, c.blue, .3)
            cr.rectangle(round(x), 3, 1, self.TOP - 5)
            cr.fill()
            self.text(cr, tick.strftime('%H:%M' if settings['clock24'] else '%-I %p'), x + 4, 0, right=width, alpha=.72)
        for i, (tool, spans) in enumerate(self.lanes):
            y = self.TOP + i * self.LANE + 3
            self.text(cr, tool.name, 0, y + 5)
            state = self.engine.states[tool.key]
            if not spans:
                self.text(cr, 'No window running' if state.get('five') else 'Not known yet', self.LEFT, y + 5, alpha=.72)
            for start, end in spans:
                current = start == now and logic.running(state, now)
                a, b = self.x(start, width), min(self.x(end, width), width)
                cr.set_source_rgba(*rgb(tool.colour), .75 if current else .25)
                rounded(cr, a, y, max(3, b - a - 3), self.LANE - 7, 5)
                cr.fill()
                if not current:
                    self.text(cr, logic.clock(start, settings), a + 7, y + 5, right=b - 6)

    def tooltip(self, _w, x, y, _keyboard, tip):
        lane = int((y - self.TOP) // self.LANE)
        if not 0 <= lane < len(self.lanes) or x < self.LEFT:
            return False
        tool, spans = self.lanes[lane]
        stamp = self.now + (x - self.LEFT) / max(1, self.get_width() - self.LEFT) * HORIZON
        for start, end in spans:
            if start <= stamp < end:
                s = self.engine.settings
                current = start == self.now and logic.running(self.engine.states[tool.key], self.now)
                tip.set_text(f'{tool.name}: ' + (f'current window, resets {logic.clock(end, s)}' if current else
                             f'expected window, {logic.clock(start, s)} to {logic.clock(end, s)}'))
                return True
        return False


class Preferences(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title='Settings', content_width=440, content_height=640)
        self.window, self.engine = window, window.engine
        s = self.engine.settings
        page = Adw.PreferencesPage()
        self.add(page)

        group = Adw.PreferencesGroup(title='Your tools', description='Auto-OK sends a tiny message when a 5-hour window ends, '
                                     'so the next one starts right away. Nothing is sent if a window is already running, or if '
                                     'less than 5% of the weekly limit is left.')
        for tool in TOOLS:
            group.add(self.tool_row(tool))
        page.add(group)

        group = Adw.PreferencesGroup(title='Quiet hours', description='No Ok is sent during these hours. Set the end a few '
                                     'hours before you start work, and your first reset arrives while you are working.')
        quiet = Adw.ExpanderRow(title='Pause overnight', show_enable_switch=True, enable_expansion=s['quiet'], expanded=s['quiet'])
        quiet.connect('notify::enable-expansion', lambda r, _: self.engine.change(quiet=r.get_enable_expansion()))
        for title, key in (('From', 'quiet_from'), ('Until', 'quiet_to')):
            quiet.add_row(self.time_row(title, key))
        group.add(quiet)
        page.add(group)

        group = Adw.PreferencesGroup(title='Notifications')
        self.switch(group, 'Window started', 'After this app sends an Ok', s['notify_ok'], lambda v: self.engine.change(notify_ok=v))
        self.switch(group, 'Running low', 'At 20% left, with the tool that has the most left', s['notify_low'],
                    lambda v: self.engine.change(notify_low=v))
        self.switch(group, 'Available again', 'When a limit you used up has reset', s['notify_back'],
                    lambda v: self.engine.change(notify_back=v))
        page.add(group)

        group = Adw.PreferencesGroup(title='General')
        self.switch(group, 'Start at login', 'Opens in the tray', self.at_login(), self.autostart)
        self.switch(group, "Use each tool's own icon", 'If it is installed on this computer', s['icons'], self.icons)
        self.switch(group, '24-hour clock', '', s['clock24'], lambda v: self.engine.change(clock24=v))
        page.add(group)

        if self.engine.timers:
            group = Adw.PreferencesGroup(title='Other timers on this computer', description='These also send an Ok, and they '
                                         'ignore the settings above. You can leave them on: this app only steps in when they miss a reset.')
            for unit, on in self.engine.timers.items():
                self.switch(group, TIMERS[unit], unit, on, lambda v, u=unit: self.set_timer(u, v))
            page.add(group)

    def tool_row(self, tool):
        s, key, engine = self.engine.settings, tool.key, self.engine
        if tool not in engine.installed:
            row = Adw.ActionRow(title=tool.name, subtitle='Not found on this computer', sensitive=False)
            row.add_prefix(tool_icon(tool, 32, self.engine.settings['icons']))
            return row
        row = Adw.ExpanderRow(title=tool.name)
        row.add_prefix(tool_icon(tool, 32, s['icons']))

        def summary():
            row.set_subtitle('Hidden' if not s['show'][key] else 'Auto-OK on' if s['auto'][key] else 'Auto-OK off')
            auto.set_sensitive(s['show'][key])
            model.set_sensitive(s['show'][key])

        def change(name, value):
            engine.change(**{name: {**s[name], key: value}})
            summary()
        show = Adw.SwitchRow(title='Show in AI Resets', active=s['show'][key])
        auto = Adw.SwitchRow(title='Auto-OK', active=s['auto'][key])
        show.connect('notify::active', lambda r, _: change('show', r.get_active()))
        auto.connect('notify::active', lambda r, _: change('auto', r.get_active()))
        model = Adw.ComboRow(title='Model for the Ok', subtitle='Bigger ones use more of your limit')
        ids = []

        def fill(models):
            chosen = s['models'][key]
            ids[:] = [None]  # ignore the selection changing while the list is replaced
            models = [('', 'Smallest')] + (models or ([(chosen, chosen)] if chosen else []))
            model.set_model(Gtk.StringList.new([name for _, name in models]))
            names = [i for i, _ in models]
            model.set_selected(names.index(chosen) if chosen in names else 0)
            ids[:] = names

        def picked(*_):
            at = model.get_selected()
            if ids != [None] and at < len(ids) and ids[at] != s['models'][key]:
                change('models', ids[at])
        fill([])
        model.connect('notify::selected', picked)

        def fetch():
            try:
                found = tool.models()
            except Exception as exc:  # the list is a convenience; "Smallest" always works
                print(f'{tool.name} models: {type(exc).__name__}: {exc}')
                return
            GLib.idle_add(lambda: fill(found) and False)
        threading.Thread(target=fetch, daemon=True).start()
        for part in (show, auto, model):
            row.add_row(part)
        summary()
        return row

    def switch(self, group, title, subtitle, active, changed):
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=active)
        row.connect('notify::active', lambda r, _: changed(r.get_active()))
        group.add(row)

    def time_row(self, title, key):
        row = Adw.ActionRow(title=title)
        hour, minute = map(int, self.engine.settings[key].split(':'))
        spins = []
        for value, top, step, name in ((hour, 23, 1, 'hour'), (minute, 59, 5, 'minute')):
            spin = Gtk.SpinButton.new_with_range(0, top, step)
            spin.set_value(value)
            spin.set_wrap(True)
            spin.set_orientation(Gtk.Orientation.HORIZONTAL)
            spin.set_valign(Gtk.Align.CENTER)
            spin.set_width_chars(2)
            spin.update_property([Gtk.AccessibleProperty.LABEL], [f'{title} {name}'])
            spin.connect('output', lambda s: s.set_text(f'{int(s.get_value()):02d}') or True)
            spin.set_text(f'{value:02d}')
            spins.append(spin)
            row.add_suffix(spin)
        save = lambda *_: self.engine.change(**{key: '{:02d}:{:02d}'.format(*(int(s.get_value()) for s in spins))})
        for spin in spins:
            spin.connect('value-changed', save)
        return row

    @staticmethod
    def at_login():
        try:
            return subprocess.run(['systemctl', '--user', '-q', 'is-enabled', SERVICE], timeout=5,
                                  stderr=subprocess.DEVNULL).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def autostart(self, on):
        def work():
            try:
                ok = set_at_login(on)
            except (OSError, subprocess.SubprocessError):
                ok = False
            if not ok:
                GLib.idle_add(lambda: self.add_toast(Adw.Toast(title="Couldn't change the login setting")) and False)
        threading.Thread(target=work, daemon=True).start()

    def icons(self, on):
        self.window.tools = None  # makes the window build its cards again
        self.engine.change(icons=on)

    def set_timer(self, unit, on):
        def work():
            # Stop rather than disable: it is another program's timer, and it comes back at the next login.
            result = subprocess.run(['systemctl', '--user', 'start' if on else 'stop', unit], capture_output=True, text=True)
            if unit == 'reset-pulse-primer.timer' and not on:
                subprocess.run(['systemctl', '--user', 'stop', 'reset-pulse-wakeup*.timer'], capture_output=True)
            if unit == 'agy-window-primer.timer' and not on:
                subprocess.run(['systemctl', '--user', 'stop', 'agy-window-primer-wakeup*.timer'], capture_output=True)
            GLib.idle_add(done, result.returncode)

        def done(code):
            name = TIMERS[unit]
            self.add_toast(Adw.Toast(title=f"Couldn't change {name}" if code else
                                     f'{name} is on' if on else f'{name} is off until you next log in'))
            self.engine.timers_at = 0
            return False
        threading.Thread(target=work, daemon=True).start()


class Activity(Adw.Dialog):
    def __init__(self, window):
        super().__init__(title='Activity', content_width=420, content_height=480)
        engine, now = window.engine, time.time()
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        if engine.history:
            rows = Gtk.ListBox(css_classes=['boxed-list'], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START,
                               margin_top=6, margin_bottom=18, margin_start=16, margin_end=16)
            names = {t.key: t for t in TOOLS}
            for item in reversed(engine.history):
                tool = names.get(item.get('tool'))
                if tool:
                    row = Adw.ActionRow(title=GLib.markup_escape_text(item['text']), subtitle=f"{tool.name}, {past(item['at'], engine.settings, now)}")
                    row.add_prefix(tool_icon(tool, 24, engine.settings['icons']))
                    rows.append(row)
            view.set_content(Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER))
        else:
            view.set_content(Adw.StatusPage(title='Nothing yet', icon_name='document-open-recent-symbolic',
                                            description='New windows and used-up limits will be listed here.'))
        self.set_child(view)


def about(window):
    engine = window.engine
    facts = [f'AI Resets {VERSION}', f'Python {platform.python_version()}',
             f'GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}',
             f'libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}.{Adw.get_micro_version()}',
             f"Desktop {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}, {os.environ.get('XDG_SESSION_TYPE', 'unknown')}", '']
    for tool in TOOLS:
        state = engine.states[tool.key]
        facts.append(f'{tool.name}: ' + ('not found' if tool not in engine.installed else state.get('error') or
                                         ('working' if state.get('five') else 'not read yet')))
    dialog = Adw.AboutDialog(application_name='AI Resets', application_icon=APP_ID, version=VERSION,
                             comments='Shows when your Claude, Antigravity and Codex limits reset, which one to use now, '
                             'and starts the next 5-hour window for you.\n\nAn independent app, not made or endorsed by '
                             'Anthropic, Google or OpenAI. Their names belong to them.',
                             debug_info='\n'.join(facts), debug_info_filename='ai-resets.txt', license_type=Gtk.License.MIT_X11,
                             website=WEBSITE, issue_url=WEBSITE + '/issues')
    dialog.set_release_notes_version(VERSION)
    dialog.set_release_notes('<ul><li>Shows only the tools you have, and lets you hide any of them</li>'
                             '<li>Choose which model gets the Ok</li><li>Welcome screen for new users, with Auto-OK off until you turn it on</li>'
                             '<li>Fixed Antigravity sometimes missing its Ok</li></ul>')
    return dialog


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='AI Resets', icon_name=APP_ID)
        self.app, self.engine = app, app.engine
        header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title='AI Resets'))
        self.reload = Gtk.Button(icon_name='view-refresh-symbolic', action_name='app.refresh', tooltip_text='Refresh (Ctrl+R)')
        header.pack_start(self.reload)
        menu = Gio.Menu()
        for section in ([('Compact view', 'app.compact')], [('Activity', 'app.activity'), ('Settings', 'app.settings')],
                        [('About AI Resets', 'app.about'), ('Quit', 'app.quit')]):
            part = Gio.Menu()
            for text, action in section:
                part.append(text, action)
            menu.append_section(None, part)
        header.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu, tooltip_text='Menu', primary=True))
        self.body = box(True, 12, margin_top=4, margin_bottom=20, margin_start=16, margin_end=16)
        self.advice = box(True, 1, margin_start=2, margin_bottom=4)
        self.heading, self.reason = label('advice', wrap=True), label('small soft', wrap=True)
        self.advice.append(self.heading)
        self.advice.append(self.reason)
        self.body.append(self.advice)
        self.list = box(True, 12)
        self.cards, self.tools = {}, []
        self.body.append(self.list)
        self.next = box(True, 8, margin_top=6, margin_start=2)
        self.next.append(label('name', 'Next 12 hours'))
        self.timeline = Timeline(self.engine)
        self.next.append(self.timeline)
        self.body.append(self.next)
        self.empty = Adw.StatusPage(title='No tools to show', visible=False, vexpand=True, icon_name='system-search-symbolic')
        self.empty.add_css_class('compact')
        self.body.append(self.empty)
        self.scroll = Gtk.ScrolledWindow(child=Adw.Clamp(child=self.body, maximum_size=560), propagate_natural_height=True,
                                         max_content_height=900, hscrollbar_policy=Gtk.PolicyType.NEVER)
        view = Adw.ToolbarView(content=self.scroll)
        view.add_top_bar(header)
        self.toasts = Adw.ToastOverlay(child=view)
        self.welcome = None if self.engine.settings['welcomed'] else Welcome(self.engine, self.welcomed)
        self.set_content(self.welcome or self.toasts)
        self.connect('close-request', self.closing)
        self.connect('map', lambda *_: self.shown(True))
        self.connect('unmap', lambda *_: self.shown(False))
        self.layout()

    def welcomed(self, auto, at_login):
        threading.Thread(target=set_at_login, args=(at_login,), daemon=True).start()
        self.welcome = None
        self.set_content(self.toasts)
        self.engine.welcome_done(auto)
        self.layout()

    def build(self):
        """Make a card for every tool found and shown. Runs again whenever that changes."""
        self.tools = list(self.engine.tools)
        for card in self.cards.values():
            self.list.remove(card)
        self.cards = {t.key: Card(t, self) for t in self.tools}
        for card in self.cards.values():
            card.layout(self.engine.settings['compact'])
            self.list.append(card)
        self.empty.set_visible(not self.tools)
        self.empty.set_description('Every tool is hidden. Turn one on in Settings.' if self.engine.installed else
                                   'Install Claude Code, Antigravity or Codex, and it will show up here by itself.')

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text))

    def shown(self, visible):
        self.engine.visible = visible
        if visible:
            self.engine.refresh(older_than=120)

    def closing(self, *_):
        self.set_visible(False)
        self.app.explain_background()
        return True

    def layout(self):
        compact = self.engine.settings['compact']
        (self.add_css_class if compact else self.remove_css_class)('compact')
        self.list.set_spacing(6 if compact else 12)
        self.body.set_margin_bottom(12 if compact else 20)
        for side in ('start', 'end'):
            getattr(self.body, f'set_margin_{side}')(10 if compact else 16)
        for card in self.cards.values():
            card.layout(compact)
        self.set_default_size(450 if self.welcome or not compact else 330, -1)
        self.show(time.time())

    def show(self, now):
        if self.welcome:
            self.welcome.show(now)
            return
        if self.tools != self.engine.tools:
            self.build()
        full = not self.engine.settings['compact'] and bool(self.tools)
        self.advice.set_visible(full)
        self.next.set_visible(full)
        self.reload.set_sensitive(not self.engine.busy)
        if not self.tools:
            return
        tools = logic.order(self.tools, self.engine.states, now)
        previous = None
        for tool in tools:
            card = self.cards[tool.key]
            if card.get_prev_sibling() is not previous:
                self.list.reorder_child_after(card, previous)
            previous = card
        first = tools[0] if logic.running(self.engine.states[tools[0].key], now) else None
        for tool in tools:
            self.cards[tool.key].show(tool is first, now)
        heading, reason = logic.advice(self.tools, self.engine.states, self.engine.settings, now)
        self.heading.set_text(heading)
        self.reason.set_text(reason)
        if int(now) % 15 == 0 or [t for t, _ in self.timeline.lanes] != tools or self.engine.busy:
            self.timeline.show(tools, now)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = self.tray = self.engine = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 600)
        self.engine = Engine(self.update, self.notify_user)
        for name, keys, call in (
                ('refresh', ['<Ctrl>r', 'F5'], lambda: self.engine.refresh()),
                ('settings', ['<Ctrl>comma'], lambda: self.dialog(Preferences)),
                ('activity', ['<Ctrl>h'], lambda: self.dialog(Activity)),
                ('about', ['F1'], lambda: self.dialog(about)),
                ('hide', ['<Ctrl>w', 'Escape'], lambda: self.window and self.window.close()),
                ('open', [], self.present),
                ('quit', ['<Ctrl>q'], self.quit)):
            action = Gio.SimpleAction(name=name)
            action.connect('activate', lambda _a, _p, c=call: c())
            self.add_action(action)
            self.set_accels_for_action(f'app.{name}', keys)
        compact = Gio.SimpleAction.new_stateful('compact', None, GLib.Variant('b', self.engine.settings['compact']))
        compact.connect('change-state', self.set_compact)
        self.add_action(compact)
        self.set_accels_for_action('app.compact', ['<Ctrl>m'])
        try:
            self.tray = Tray(self.toggle, [('Open AI Resets', self.present), ('Refresh', self.engine.refresh),
                                           ('Settings', lambda: self.dialog(Preferences)), None, ('Quit', self.quit)])
        except GLib.Error as exc:
            print('No tray icon:', exc.message)
        self.hold()  # keep timing resets while the window is closed
        GLib.timeout_add_seconds(1, self.tick)

    def do_command_line(self, line):
        if '--background' in line.get_arguments() and self.engine.settings['welcomed']:
            self.tick()
        else:
            self.present()
        return 0

    def tick(self):
        alive()
        try:
            self.engine.tick()
            self.update()
        except Exception as exc:  # one bad second must never stop the timer
            print('Tick failed:', type(exc).__name__, exc)
        return True

    def update(self):
        now, e = time.time(), self.engine
        if self.window and self.window.get_visible():
            self.window.show(now)
        if self.tray:
            rings, lines = [], []
            for tool in e.tools:
                state = e.states[tool.key]
                rings.append((tool.colour, (state['five']['reset'] - now) / SPAN if logic.running(state, now) else 0))
            for tool in logic.order(e.tools, e.states, now):
                state = e.states[tool.key]
                big, secs, _ = logic.describe(state, e.settings, now)
                left = logic.left_now(state, now)
                if secs:  # whole minutes, so the tooltip is not rebuilt every second
                    big = logic.short(state['five']['reset'] - now)
                lines.append(f'{tool.name}: {big}' + (f', {left}% left' if left is not None else ''))
            heading = logic.advice(e.tools, e.states, e.settings, now)[0] if e.tools else 'AI Resets'
            self.tray.update(rings or [('#8a8a8a', 0)] * 3, heading, '<br/>'.join(lines) or 'No tools to show')

    def set_compact(self, action, value):
        action.set_state(value)
        self.engine.settings['compact'] = value.get_boolean()
        if self.window:
            self.window.layout()
        self.engine.change()

    def present(self, token=None):
        if not self.window:
            self.window = Window(self)
        if token:
            self.window.set_startup_id(token)
        self.window.present()

    def toggle(self, token=None):
        if self.window and self.window.is_active():
            self.window.set_visible(False)
        else:
            self.present(token)

    def dialog(self, kind):
        self.present()
        if not self.window.welcome and not self.window.get_visible_dialog():
            kind(self.window).present(self.window)

    def notify_user(self, key, title, body):
        note = Gio.Notification.new(title)
        note.set_body(body)
        note.set_default_action('app.open')
        self.send_notification(key, note)

    def explain_background(self):
        if not self.engine.settings['explained']:
            self.engine.change(explained=True)
            where = 'in the tray' if self.tray and self.tray.present else 'in the background'
            self.notify_user('background', f'AI Resets is still running {where}', 'To stop it, choose Quit from its menu.')
