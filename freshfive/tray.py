"""System tray icon (StatusNotifierItem with a dbusmenu), drawn live: one ring per tool."""
import math
import os

import cairo
from gi.repository import Gio, GLib

ITEM = '''<node><interface name="org.kde.StatusNotifierItem">
<property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
<property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
<property name="IconName" type="s" access="read"/><property name="IconPixmap" type="a(iiay)" access="read"/>
<property name="ToolTip" type="(sa(iiay)ss)" access="read"/><property name="ItemIsMenu" type="b" access="read"/>
<property name="Menu" type="o" access="read"/>
<method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
<method name="ProvideXdgActivationToken"><arg type="s" direction="in"/></method>
<signal name="NewIcon"/><signal name="NewToolTip"/></interface></node>'''
MENU = '''<node><interface name="com.canonical.dbusmenu">
<property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
<property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
<method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
<arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
<method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
<arg type="a(ia{sv})" direction="out"/></method>
<method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/>
<arg type="u" direction="in"/></method>
<method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
<method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
<method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal></interface></node>'''


def rgb(colour):
    return [int(colour[n:n + 2], 16) / 255 for n in (1, 3, 5)]


def draw_rings(cr, size, rings):
    """rings: [(colour, fraction)] from the outside in. Also used for the app's own icon."""
    stroke = size * .125
    for i, (colour, fraction) in enumerate(rings):
        radius = size / 2 - stroke / 2 - size * .02 - i * stroke * 1.35
        cr.set_line_width(stroke)
        cr.set_line_cap(cairo.LINE_CAP_BUTT)
        cr.set_source_rgba(*rgb(colour), .3)
        cr.arc(size / 2, size / 2, radius, 0, 2 * math.pi)
        cr.stroke()
        if fraction > 0:
            cr.set_source_rgba(*rgb(colour), 1)
            cr.arc(size / 2, size / 2, radius, -math.pi / 2, -math.pi / 2 + 2 * math.pi * min(1, fraction))
            cr.stroke()


def pixmap(size, rings):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    draw_rings(cairo.Context(surface), size, rings)
    surface.flush()
    data = bytearray(surface.get_data())
    data[0::4], data[1::4], data[2::4], data[3::4] = data[3::4], data[2::4], data[1::4], data[0::4]  # BGRA to ARGB
    return size, size, bytes(data)


class Tray:
    def __init__(self, on_activate, menu):
        """menu: [(label, callback)], with None for a separator."""
        self.on_activate, self.menu = on_activate, menu
        self.rings, self.tip, self.token, self.present = [], ('Fresh Five', ''), None, False
        self.name = f'org.kde.StatusNotifierItem-{os.getpid()}-1'
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        for path, xml in (('/StatusNotifierItem', ITEM), ('/MenuBar', MENU)):
            info = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
            self.bus.register_object(path, info, self.call, self.get, None)
        Gio.bus_own_name_on_connection(self.bus, self.name, Gio.BusNameOwnerFlags.NONE, None, None)
        # Registering again whenever the watcher appears keeps the icon after a Plasma restart.
        Gio.bus_watch_name_on_connection(self.bus, 'org.kde.StatusNotifierWatcher', Gio.BusNameWatcherFlags.NONE,
                                         self.appeared, self.vanished)

    def appeared(self, *_):
        def done(bus, result):
            try:
                bus.call_finish(result)
                self.present = True
            except GLib.Error:
                self.present = False
        self.bus.call('org.kde.StatusNotifierWatcher', '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher',
                      'RegisterStatusNotifierItem', GLib.Variant('(s)', (self.name,)), None,
                      Gio.DBusCallFlags.NONE, 5000, None, done)

    def vanished(self, *_):
        self.present = False

    def update(self, rings, title, text):
        rings = [(c, round(f, 2)) for c, f in rings]
        if rings != self.rings:
            self.rings = rings
            self.signal('NewIcon')
        if (title, text) != self.tip:
            self.tip = (title, text)
            self.signal('NewToolTip')

    def signal(self, name):
        self.bus.emit_signal(None, '/StatusNotifierItem', 'org.kde.StatusNotifierItem', name, None)

    def get(self, _bus, _sender, _path, _iface, name):
        icons = lambda: [pixmap(s, self.rings) for s in (22, 32, 44, 64)]
        values = {
            'Category': ('s', 'ApplicationStatus'), 'Id': ('s', 'fresh-five'), 'Title': ('s', 'Fresh Five'),
            'IconName': ('s', ''), 'ItemIsMenu': ('b', False), 'Menu': ('o', '/MenuBar'),
            'Version': ('u', 3), 'TextDirection': ('s', 'ltr'), 'IconThemePath': ('as', []),
        }
        if name == 'Status':
            return GLib.Variant('s', 'Active' if 'StatusNotifierItem' in _iface else 'normal')
        if name == 'IconPixmap':
            return GLib.Variant('a(iiay)', icons())
        if name == 'ToolTip':
            return GLib.Variant('(sa(iiay)ss)', ('', [], *self.tip))
        return GLib.Variant(*values[name])

    def properties(self, number):
        entry = self.menu[number - 1] if 0 < number <= len(self.menu) else None
        if number == 0:
            return {'children-display': GLib.Variant('s', 'submenu')}
        if entry is None:
            return {'type': GLib.Variant('s', 'separator')}
        return {'label': GLib.Variant('s', entry[0])}

    def clicked(self, number, event):
        if event == 'clicked' and 0 < number <= len(self.menu) and self.menu[number - 1]:
            GLib.idle_add(lambda: self.menu[number - 1][1]() and False)

    def call(self, _bus, _sender, _path, _iface, method, params, invocation):
        args, reply = params.unpack(), None
        if method == 'ProvideXdgActivationToken':
            self.token = args[0]
        elif method in ('Activate', 'SecondaryActivate'):
            self.on_activate(self.token)
            self.token = None
        elif method == 'GetLayout':
            items = [GLib.Variant('(ia{sv}av)', (n, self.properties(n), [])) for n in range(1, len(self.menu) + 1)]
            reply = GLib.Variant('(u(ia{sv}av))', (1, (0, self.properties(0), items if args[0] == 0 else [])))
        elif method == 'GetGroupProperties':
            wanted = args[0] or range(len(self.menu) + 1)
            reply = GLib.Variant('(a(ia{sv}))', ([(n, self.properties(n)) for n in wanted],))
        elif method == 'GetProperty':
            reply = GLib.Variant('(v)', (self.properties(args[0]).get(args[1], GLib.Variant('s', '')),))
        elif method == 'Event':
            self.clicked(args[0], args[1])
        elif method == 'EventGroup':
            for number, event, *_ in args[0]:
                self.clicked(number, event)
            reply = GLib.Variant('(ai)', ([],))
        elif method == 'AboutToShow':
            reply = GLib.Variant('(b)', (False,))
        elif method == 'AboutToShowGroup':
            reply = GLib.Variant('(aiai)', ([], []))
        invocation.return_value(reply)
