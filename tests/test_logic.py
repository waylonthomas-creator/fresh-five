import datetime as dt, os, pathlib, sys, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
os.environ['TZ'] = 'America/Phoenix'; time.tzset()
from airesets import logic as L, tools as T

NOW = dt.datetime(2026, 12, 29, 23, 20).timestamp()
H = 3600


def state(left=50, reset=2 * H, week=60, week_reset=80 * H, **kw):
    w = lambda l, r: {'left': l, 'reset': None if r is None else NOW + r}
    return {'five': w(left, reset), 'week': w(week, week_reset), 'at': NOW, 'error': None, **kw}


def settings(**kw):
    return {**L.DEFAULTS, 'welcomed': True, 'auto': {k: True for k in L.DEFAULTS['auto']}, **kw}


class Reading(unittest.TestCase):
    def test_claude_times(self):
        for text, want in (('12:30am', '2026-12-30 00:30'), ('Dec 30, 12:30am', '2026-12-30 00:30'),
                           ('Jan 3, 2027, 5am', '2027-01-03 05:00'), ('Jan 1, 12pm', '2027-01-01 12:00'),
                           ('Dec 29, 11:19pm', '2026-12-29 23:19'), ('Jan 3 at 5am', '2027-01-03 05:00')):
            got = dt.datetime.fromtimestamp(T.claude_time(text, 'America/Phoenix', NOW)).strftime('%Y-%m-%d %H:%M')
            self.assertEqual(got, want, text)

    def test_claude_report(self):
        text = ('Current session: 24% used · 3h 50m of 5h · resets Dec 30, 12:30am (America/Phoenix)\n'
                'Current week (all models): 44% used · day 3 of 7 · resets Jan 3, 2027, 5am (America/Phoenix)\n')
        got = T.parse_claude(text, NOW)
        self.assertEqual((got['five']['left'], got['week']['left']), (76, 56))
        idle = T.parse_claude('Current week (all models): 44% used · resets Jan 3, 2027, 5am (America/Phoenix)', NOW)
        self.assertEqual(idle['five'], {'left': 100, 'reset': None})
        with self.assertRaisesRegex(T.ToolError, 'not logged in'):
            T.parse_claude('Please run /login', NOW)

    def test_codex_unstarted_window(self):
        def got(used, reset):
            return T.parse_codex({'rateLimits': {'primary': {'usedPercent': used, 'resetsAt': reset}}}, NOW)['five']['reset']
        self.assertIsNone(got(0, NOW + 5 * H))
        self.assertEqual(got(1, NOW + 5 * H), NOW + 5 * H)
        self.assertEqual(got(0, NOW + 4.9 * H), NOW + 4.9 * H)

    def test_antigravity(self):
        b = lambda i, f, r=None: {'id': i, 'remaining_fraction': f, **({'reset_time': r} if r else {})}
        got = T.parse_antigravity({'command': {'data': {'groups': [{'buckets': [
            b('gemini-5h', .885, '2026-12-30T09:31:14Z'), b('gemini-weekly', .77), b('3p-5h', 1)]}]}}}, NOW)
        self.assertEqual((got['five']['left'], got['other']['left'], got['other']['reset']), (88, 100, None))
        with self.assertRaises(T.ToolError):
            T.parse_antigravity({}, NOW)

    def test_antigravity_unstarted_window(self):
        def got(left, hours):
            reset = dt.datetime.fromtimestamp(NOW + hours * H, dt.timezone.utc).isoformat()
            return T.parse_antigravity({'command': {'data': {'groups': [{'buckets': [
                {'id': 'gemini-5h', 'remaining_fraction': left, 'reset_time': reset},
                {'id': 'gemini-weekly', 'remaining_fraction': .75}]}]}}}, NOW)['five']['reset']
        self.assertIsNone(got(1, 5))
        self.assertIsNotNone(got(.9, 5))
        self.assertIsNotNone(got(1, 4.9))

    def test_model_choice(self):
        listed = [('big', 'Big'), ('new-luna', 'Luna'), ('old', 'Old')]
        self.assertEqual(T.pick(listed, 'big', 'luna', 'gone'), 'big')       # the user's choice
        self.assertEqual(T.pick(listed, 'removed', 'luna', 'old'), 'old')    # no longer offered: back to the default
        self.assertEqual(T.pick(listed, '', 'luna', 'gone'), 'new-luna')     # default retired: another small one
        self.assertEqual(T.pick([], 'big', 'luna', 'old'), 'big')            # list unavailable: still try
        self.assertEqual(T.pick([], '', 'luna', 'old'), 'old')

    def test_agy_models(self):
        text = 'Fetching...\ngemini-4-neon-high\tGemini Neon (High)\ngemini-4-neon-low\tGemini Neon (Low)\nclaude-opus-5-5-low\tClaude (Low)\n'
        self.assertEqual(T.parse_agy_models(text), [('gemini-4-neon-low', 'Gemini Neon')])


class Sending(unittest.TestCase):
    def send(self, data, **kw):
        return L.should_send('claude', data, settings(**kw), NOW)

    def test_only_when_window_is_over(self):
        self.assertFalse(self.send(state()))
        self.assertTrue(self.send(state(100, None)))
        self.assertTrue(self.send(state(0, -30)))

    def test_nothing_is_sent_before_the_welcome_screen(self):
        self.assertFalse(self.send(state(100, None), welcomed=False))

    def test_guards(self):
        idle = lambda **kw: state(100, None, **kw)
        self.assertFalse(self.send(idle(), auto={'claude': False}))
        self.assertFalse(self.send(idle(week=5)))
        self.assertTrue(self.send(idle(week=6)))
        self.assertTrue(self.send(idle(week=0, week_reset=-10)))
        self.assertFalse(self.send(idle(error='timed out')))
        self.assertFalse(self.send(idle(at=NOW - 999)))
        self.assertFalse(self.send(idle(tried=NOW - 60)))
        self.assertTrue(self.send(idle(tried=NOW - 601)))
        self.assertFalse(self.send(idle(), quiet=True))
        self.assertTrue(self.send(idle(), quiet=True, quiet_from='01:00', quiet_to='06:00'))
        self.assertFalse(self.send({}))

    def test_quiet_hours(self):
        s = settings(quiet=True)
        at = lambda d, h, m=0: dt.datetime(2026, 12, d, h, m).timestamp()
        self.assertEqual(L.quiet_until(s, at(29, 23)), at(30, 6))
        self.assertEqual(L.quiet_until(s, at(30, 5, 59)), at(30, 6))
        self.assertIsNone(L.quiet_until(s, at(30, 6)))
        self.assertIsNone(L.quiet_until(s, at(29, 22, 59)))

    def test_checks_after_reset(self):
        s = settings()
        self.assertEqual(L.next_check(state(reset=100), s, NOW, True, []), NOW + 110)
        self.assertEqual(L.next_check(state(reset=100), s, NOW, True, ['x']), NOW + 220)
        self.assertEqual(L.next_check(state(), s, NOW, False, []), NOW + 900)
        self.assertEqual(L.next_check(state(100, None), s, NOW, False, []), NOW + 120)
        self.assertEqual(L.next_check(state(error='x', failures=1), s, NOW, True, []), NOW + 60)
        self.assertEqual(L.next_check(state(error='x', failures=9), s, NOW, True, []), NOW + 900)

    def test_forecast(self):
        s = settings()
        self.assertEqual(L.forecast('claude', state(), s, NOW, 12 * H, []),
                         [(NOW, NOW + 2 * H), (NOW + 2 * H, NOW + 7 * H), (NOW + 7 * H, NOW + 12 * H)])
        quiet = L.forecast('claude', state(), settings(quiet=True), NOW, 12 * H, [])
        self.assertEqual(quiet[1][0], dt.datetime(2026, 12, 30, 6).timestamp())
        self.assertEqual(len(L.forecast('claude', state(), settings(auto={}), NOW, 12 * H, [])), 1)
        self.assertEqual(len(L.forecast('claude', state(week=2), s, NOW, 12 * H, [])), 1)


class Wording(unittest.TestCase):
    def test_countdown(self):
        for s, want in ((4042, ('1h 07m', '22s')), (3600, ('1h 00m', '00s')), (59, ('59s', '')),
                        (100, ('1m', '40s')), (90000, ('1d 1h', '')), (-5, ('0s', ''))):
            self.assertEqual(L.countdown(s), want)

    def test_describe(self):
        s = settings()
        self.assertEqual(L.describe(state(), s, NOW)[2], 'Resets 1:20 AM')
        self.assertEqual(L.describe(state(), settings(clock24=True), NOW)[2], 'Resets 01:20')
        self.assertIn('Limit reached', L.describe(state(0), s, NOW)[2])
        self.assertIn('Weekly limit reached, resets Sat', L.describe(state(week=0), s, NOW)[2])
        self.assertEqual(L.describe({'error': 'timed out'}, s, NOW)[2], 'Timed out')
        self.assertEqual(L.describe({}, s, NOW)[0], '…')

    def test_pace(self):
        self.assertIsNone(L.runs_out(state(50, 1 * H), NOW))
        self.assertAlmostEqual(L.runs_out(state(20, 3 * H), NOW), NOW + 1800)
        self.assertIsNone(L.runs_out(state(20, 4.9 * H), NOW))

    def test_advice(self):
        s = settings()
        say = lambda **kw: L.advice(T.TOOLS, kw, s, NOW)
        self.assertEqual(say(claude=state(76, H), codex=state(40, 2 * H))[0], 'Use Claude now')
        self.assertEqual(say(claude=state(5, H), codex=state(40, 2 * H))[0], 'Use Codex now')
        self.assertEqual(say(claude=state(76, H, week=0), codex=state(40, 2 * H))[0], 'Use Codex now')
        self.assertEqual(say(claude=state(0, H), codex=state(0, 2 * H)),
                         ('Everything is used up', 'Claude is back first, at 12:20 AM'))
        self.assertEqual(say(claude=state(0, H, week=0), codex=state(0, 2 * H))[1], 'Codex is back first, at 1:20 AM')
        self.assertEqual(say(claude=state(4, H), codex=state(8, 2 * H))[0], 'Running low everywhere')
        self.assertEqual(say(claude=state(100, None))[1], 'Its full 5-hour limit is ready')
        self.assertEqual(say(claude={})[0], 'Checking your limits')

    def test_auto_text(self):
        say = lambda others=(), week=60, **kw: L.auto_text('claude', state(week=week), settings(**kw), NOW, others)
        self.assertEqual(say(), 'Auto-OK on')
        self.assertEqual(say(quiet=True), 'Auto-OK paused until 6:00 AM')
        self.assertEqual(say(['Reset Pulse'], quiet=True), 'Auto-OK paused, but Reset Pulse is on')
        self.assertEqual(say(auto={}), 'Auto-OK off')
        self.assertEqual(say(['Reset Pulse'], auto={}), 'Auto-OK by Reset Pulse')
        self.assertEqual(say(week=3), 'Auto-OK waiting for weekly reset')

    def test_order(self):
        got = L.order(T.TOOLS, {'claude': state(100, None), 'codex': state(reset=9), 'antigravity': {}}, NOW)
        self.assertEqual([t.key for t in got], ['codex', 'claude', 'antigravity'])


if __name__ == '__main__':
    unittest.main()
