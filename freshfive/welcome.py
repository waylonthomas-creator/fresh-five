"""The welcome screen: what the app does, then which tools it found and may send an "Ok" to."""
from gi.repository import Adw, Gdk, Gtk

from . import logic

POINTS = (
    (('media-playback-start-symbolic',), 'Wait less for your next reset', 'A tiny “Ok” starts the next 5 hours as soon as a window ends.'),
    (('alarm-symbolic', 'preferences-system-time-symbolic'), 'See every reset', 'Your 5-hour and weekly limits in one place, with the best tool to use now.'),
    (('notifications-symbolic', 'preferences-desktop-notification-symbolic', 'notification-symbolic', 'mail-unread-symbolic'), 'Know before you run out', 'A notification when a limit runs low, and when it is back.'),
)


def icon_name(names):
    """The first of these the icon theme has. Themes differ in what they call things."""
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    return next((n for n in names if theme.has_icon(n)), 'dialog-information-symbolic')


def text(words, *css, **kw):
    return Gtk.Label(label=words, wrap=True, css_classes=list(css), **kw)


class Welcome(Adw.Bin):
    def __init__(self, engine, done):
        """done(auto, at_login) is called when the user finishes. auto: {key: wanted}."""
        super().__init__()
        self.engine, self.done, self.rows, self.tools = engine, done, {}, None
        self.auto = dict(engine.settings['auto'])
        self.pages = Adw.NavigationView()
        self.set_child(self.pages)
        self.pages.add(self.intro())
        self.pages.add(self.setup())

    def page(self, title, tag, content, button, action):
        go = Gtk.Button(label=button, css_classes=['suggested-action', 'pill'], halign=Gtk.Align.CENTER,
                        margin_top=12, margin_bottom=28, width_request=220)
        go.connect('clicked', action)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=Adw.Clamp(child=content, maximum_size=420), propagate_natural_height=True, max_content_height=640,
            hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        view.add_top_bar(Adw.HeaderBar(show_title=False))
        view.add_bottom_bar(go)
        return Adw.NavigationPage(title=title, tag=tag, child=view)

    def intro(self):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=12,
                          margin_start=28, margin_end=28)
        content.append(Gtk.Image(icon_name='io.github.waylonthomas_creator.FreshFive', pixel_size=112))
        content.append(text('Welcome to Fresh Five', 'title-1', justify=Gtk.Justification.CENTER, margin_top=8))
        content.append(text('Get more use out of your plan', 'soft', justify=Gtk.Justification.CENTER, margin_bottom=20))
        for icons, title, words in POINTS:
            row = Gtk.Box(spacing=18, margin_bottom=14)
            row.append(Gtk.Image(icon_name=icon_name(icons), pixel_size=28, css_classes=['accent'], valign=Gtk.Align.CENTER))
            both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            both.append(text(title, 'heading', xalign=0))
            both.append(text(words, 'soft', xalign=0))
            row.append(both)
            content.append(row)
        return self.page('Welcome', 'intro', content, 'Continue', lambda *_: self.pages.push_by_tag('setup'))

    def setup(self):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=4, margin_bottom=12,
                          margin_start=20, margin_end=20)
        content.append(text('Your tools', 'title-1'))
        self.choose = text('Choose which ones get an automatic Ok after each reset.', 'soft',
                           justify=Gtk.Justification.CENTER, margin_bottom=10)
        content.append(self.choose)
        self.list = Gtk.ListBox(css_classes=['boxed-list'], selection_mode=Gtk.SelectionMode.NONE)
        content.append(self.list)
        self.missing = text('', 'soft', 'small', justify=Gtk.Justification.CENTER, margin_top=4)
        content.append(self.missing)
        self.note = text('Each Ok is a real message from your own account and uses a tiny part of your limit. Companies have '
                         'rules about automatic messages, and some are unclear about this use, so check them first. '
                         'Nothing is sent until you press Get started, and you can turn any of these off.', 'soft', 'small', justify=Gtk.Justification.CENTER)
        content.append(self.note)
        self.login = Adw.SwitchRow(title='Start at login', subtitle='Runs quietly in the tray', active=True)
        general = Gtk.ListBox(css_classes=['boxed-list'], selection_mode=Gtk.SelectionMode.NONE, margin_top=8)
        general.append(self.login)
        content.append(general)
        return self.page('Your tools', 'setup', content, 'Get started', self.finish)

    def finish(self, *_):
        self.done({key: row.get_active() for key, (row, _) in self.rows.items()}, self.login.get_active())

    def build(self):
        from .app import tool_icon
        self.auto.update({key: row.get_active() for key, (row, _) in self.rows.items()})
        self.tools, self.rows = list(self.engine.tools), {}
        self.list.remove_all()
        for tool in self.tools:
            row = Adw.SwitchRow(title=tool.name, active=self.auto[tool.key])
            row.add_prefix(tool_icon(tool, 32))
            self.list.append(row)
            self.rows[tool.key] = row, tool
        for part in (self.list, self.choose, self.note):
            part.set_visible(bool(self.tools))
        from .tools import TOOLS
        absent = [t.name for t in TOOLS if t not in self.engine.installed]
        names = ' and '.join(filter(None, [', '.join(absent[:-1]), absent[-1]])) if absent else ''
        self.missing.set_text('No tools found yet. Install Claude Code, Antigravity or Codex, and it will show up by itself.'
                              if not self.tools else f'{names} not found. Install it later and it will show up by itself.')
        self.missing.set_visible(bool(absent))

    def show(self, now):
        if self.tools != self.engine.tools:
            self.build()
        for key, (row, tool) in self.rows.items():
            state = self.engine.states[key]
            left = logic.left_now(state, now)
            row.set_subtitle(f'Log in to {tool.name} to see its limits' if state.get('error') == 'is not logged in' else
                             logic.describe(state, self.engine.settings, now)[2] if left is None else f'{left}% left now')
