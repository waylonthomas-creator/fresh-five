import os, pathlib, sys, tempfile, time, unittest
HOME = tempfile.mkdtemp()
import warnings; warnings.simplefilter("ignore")
os.environ.update(XDG_STATE_HOME=HOME + '/s', XDG_CONFIG_HOME=HOME + '/c')
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from gi.repository import GLib
from airesets import engine as E, tools as T
T.STATE_DIR, T.CONFIG_DIR = pathlib.Path(HOME, 's'), pathlib.Path(HOME, 'c')
E.SETTINGS, E.STATE = pathlib.Path(HOME, 'c/settings.json'), pathlib.Path(HOME, 's/state.json')
E.time.sleep = lambda s: None  # skip the pause between sending and reading
W = lambda left, reset: {'left': left, 'reset': reset}


class Fake:
    """A tool whose window starts when an Ok is sent."""
    def __init__(self, key, five, week=60, fail=False):
        self.key, self.name, self.timers = key, key.title(), ['u']
        self.five, self.week, self.fail, self.sent, self.reads = five, week, fail, 0, 0
        self.here, self.model = True, None

    def installed(self):
        return self.here

    def read(self):
        self.reads += 1
        return {'five': dict(self.five), 'week': W(self.week, time.time() + 9e4)}

    def send_ok(self, model=''):
        self.sent, self.model = self.sent + 1, model
        if self.fail:
            raise T.ToolError('did not accept the message')
        self.five = W(100, time.time() + 18000)


class EngineTest(unittest.TestCase):
    def go(self, *fakes, timers=None, before=None, settings=None, ticks=6):
        for path in (E.SETTINGS, E.STATE):
            path.unlink(missing_ok=True)
        E.TOOLS[:] = fakes
        E.TIMERS.update(u='Other')
        E.active_timers = lambda: timers or {}
        self.notes = []
        engine = E.Engine(lambda: None, lambda *a: self.notes.append(a))
        engine.timers = timers or {}
        engine.settings['auto'].update({f.key: True for f in fakes})
        engine.settings['welcomed'] = True
        engine.settings.update(settings or {})
        engine.states.update(before or {})
        context = GLib.MainContext.default()
        for _ in range(ticks):
            engine.tick()
            end = time.time() + .08
            while time.time() < end:
                context.iteration(False)
            engine.due = {k: 0 for k in engine.due}  # force another reading every tick
        return engine

    def test_sends_once(self):
        f = Fake('claude', W(100, None))
        engine = self.go(f)
        self.assertEqual(f.sent, 1)
        self.assertEqual([n[1] for n in self.notes], ["Claude's 5-hour window has started"])
        self.assertEqual([h['text'] for h in engine.history], ['Sent Ok, new window started'])

    def test_unstarted_window_with_a_sliding_reset(self):
        # Antigravity's report after a reset: untouched, and always five hours from now.
        class Sliding(Fake):
            def read(self):
                got = super().read()
                if not self.sent:
                    got['five'] = T.started(W(100, time.time() + 18000), time.time())
                return got
        f = Sliding('antigravity', W(100, None))
        engine = self.go(f, before={'antigravity': {'five': W(100, time.time() - 10), 'at': 1}})
        self.assertEqual(f.sent, 1)
        self.assertEqual([h['text'] for h in engine.history], ['Sent Ok, new window started'])

    def test_running_window_is_left_alone(self):
        f = Fake('claude', W(40, time.time() + 900))
        self.go(f)
        self.assertEqual((f.sent, self.notes), (0, []))

    def test_usage_report_that_lags_behind_an_ok(self):
        class Slow(Fake):
            def send_ok(self, model=''):
                self.sent += 1  # accepted, but read() still says no window is running
        f = Slow('claude', W(100, None))
        engine = self.go(f)
        self.assertEqual(f.sent, 1)
        self.assertAlmostEqual(engine.states['claude']['five']['reset'], time.time() + 18000, delta=5)
        self.assertEqual([h['text'] for h in engine.history], ['Sent Ok, new window started'])
        engine.states['claude']['sent'] -= 700  # still nothing after ten minutes: it did not count
        engine.due['claude'] = 0
        engine.tick()
        end = time.time() + .08
        while time.time() < end:
            GLib.MainContext.default().iteration(False)
        self.assertIsNone(engine.states['claude']['five']['reset'])

    def test_failure_is_reported_once_and_not_hammered(self):
        f = Fake('claude', W(100, None), fail=True)
        self.go(f)
        self.assertEqual((f.sent, len(self.notes)), (1, 1))

    def test_other_timer_goes_first(self):
        now = time.time()
        f = Fake('claude', W(100, now - 5))
        self.go(f, timers={'u': True})
        self.assertEqual(f.sent, 0)
        f = Fake('claude', W(100, now - 130))
        self.go(f, timers={'u': True})
        self.assertEqual(f.sent, 1)

    def test_low_warning_names_another_tool(self):
        a, b = Fake('claude', W(18, time.time() + 900)), Fake('codex', W(70, time.time() + 900))
        self.go(a, b)
        self.assertEqual(len(self.notes), 1)
        self.assertEqual(self.notes[0][1], 'Claude has 18% left')
        self.assertIn('Codex has 70% left.', self.notes[0][2])

    def test_back_after_empty(self):
        before = {'claude': {'five': W(0, time.time() - 60), 'empty': True, 'low': True, 'at': 1}}
        self.go(Fake('claude', W(100, time.time() + 17900)), before=before)
        self.assertEqual([n[1] for n in self.notes], ['Claude is available again'])

    def test_only_installed_and_shown_tools_are_used(self):
        a, b, c = (Fake(k, W(100, None)) for k in ('claude', 'codex', 'antigravity'))
        b.here = False
        engine = self.go(a, b, c, settings={'show': {'claude': True, 'codex': True, 'antigravity': False}})
        self.assertEqual((b.reads, b.sent, c.sent), (0, 0, 0))
        self.assertEqual(engine.tools, [a])
        b.here = True  # installed later
        engine.refresh()
        self.assertEqual(engine.tools, [a, b])

    def test_chosen_model_is_used(self):
        f = Fake('codex', W(100, None))
        self.go(f, settings={'models': {'claude': '', 'codex': 'big', 'antigravity': ''}})
        self.assertEqual(f.model, 'big')

    def test_first_run_waits_for_the_welcome_screen(self):
        a, b = Fake('claude', W(100, None)), Fake('codex', W(100, None))
        engine = self.go(a, b, settings={'welcomed': False})
        self.assertEqual((a.sent, b.sent), (0, 0))
        self.assertGreater(a.reads, 0)
        engine.welcome_done({'claude': True})  # Codex was left off
        for _ in range(6):
            engine.tick()
            end = time.time() + .08
            while time.time() < end:
                GLib.MainContext.default().iteration(False)
        self.assertEqual((a.sent, b.sent), (1, 0))
        self.assertTrue(E.load_settings()['welcomed'])

    def test_earlier_users_skip_the_welcome_screen(self):
        E.SETTINGS.unlink(missing_ok=True)
        self.assertFalse(E.load_settings()['welcomed'])
        self.assertFalse(any(E.load_settings()['auto'].values()))  # Auto-OK is opt-in
        E.save(E.SETTINGS, {'auto': {'claude': True}, 'explained': True})
        self.assertTrue(E.load_settings()['welcomed'])

    def test_off(self):
        f = Fake('claude', W(100, None))
        self.go(f, settings={'auto': {'claude': False}})
        self.assertEqual(f.sent, 0)

    def test_broken_settings_file(self):
        E.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        E.SETTINGS.write_text('{"quiet_from": "99:x", "auto": 3, "clock24": "yes", "quiet_to": "7:05"}')
        s = E.load_settings()
        self.assertEqual((s['quiet_from'], s['clock24'], s['quiet_to']), ('23:00', False, '07:05'))


if __name__ == '__main__':
    unittest.main()
