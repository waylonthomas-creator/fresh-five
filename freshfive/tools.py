"""Talking to Claude, Antigravity and Codex: reading usage and sending the "Ok".

Reading usage sends no message and costs no quota. Only send_ok() does.
"""
import datetime as dt
import glob
import json, os, pathlib, re, shutil, subprocess, threading, time
from zoneinfo import ZoneInfo

HOME = pathlib.Path.home()
STATE_DIR = pathlib.Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state') / 'fresh-five'
CONFIG_DIR = pathlib.Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config') / 'fresh-five'
WORK = STATE_DIR / 'empty'  # the tools run here, so they pick up no project files
SPAN = 5 * 3600


class ToolError(Exception):
    """A problem worth showing to the user in plain words."""


def search_path():
    """PATH plus the usual install folders, which a program started at login often doesn't have."""
    extra = ['.local/bin', '.npm-global/bin', '.bun/bin', '.volta/bin', '.local/share/pnpm', '.nvm/versions/node/*/bin']
    folders = [f for e in extra for f in sorted(glob.glob(str(HOME / e)), reverse=True)] + ['/usr/local/bin', '/usr/bin']
    return os.pathsep.join(dict.fromkeys(os.environ.get('PATH', '').split(os.pathsep) + folders))


def find(*names):
    for name in names:
        path = shutil.which(name, path=search_path())
        if path:
            return path
    raise ToolError('not installed')


def environment():
    # Drop inherited overrides so the tools use their normal logins, never an API key.
    keep = {k: v for k, v in os.environ.items() if not k.startswith(('CLAUDE', 'ANTHROPIC', 'OPENAI', 'CODEX'))}
    return {**keep, 'PATH': search_path()}


def run(cmd, timeout=60):
    WORK.mkdir(parents=True, exist_ok=True)
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=timeout, env=environment(), cwd=WORK)
    except subprocess.TimeoutExpired:
        raise ToolError('timed out') from None
    except OSError:
        raise ToolError('could not be started') from None


def parse_json(text):
    try:
        return json.loads(text[text.index('{'):])
    except ValueError:
        raise ToolError('gave no usable reply') from None


def window(used, reset):
    return {'left': max(0, min(100, round(100 - used))), 'reset': reset}


def started(five, now):
    """Antigravity and Codex report an unstarted window as untouched and always exactly five hours away."""
    if five['left'] == 100 and five['reset'] and abs(five['reset'] - now - SPAN) < 60:
        return {**five, 'reset': None}
    return five


def pick(models, choice, wanted, fallback):
    """The model to send an Ok to: the user's choice, else the first small one on offer, else `fallback`."""
    ids = [m[0] for m in models]
    if choice and (choice in ids or not ids):
        return choice
    if fallback in ids or not ids:
        return fallback
    return next((i for i in ids if wanted in i), ids[-1])


def offered(models):
    """The models a tool lists, or none if it cannot say. An Ok is still worth trying then."""
    try:
        return models()
    except ToolError:
        return []


# ---------- Claude ----------

def claude():
    return find(str(HOME / '.local/bin/claude'), 'claude')


def claude_time(text, zone, now):
    """Parse '12:30am', 'Dec 30, 12:30am' or 'Jan 3, 2027, 5am'."""
    m = re.fullmatch(r'(?:([A-Z][a-z]{2})[a-z]* (\d+)(?:, (\d{4}))?(?:,| at) )?(\d+)(?::(\d+))?\s*([ap]m)', text.strip())
    if not m:
        raise ToolError('reported a reset time this app cannot read')
    month, day, year, hour, minute, half = m.groups()
    tz = ZoneInfo(zone)
    here = dt.datetime.fromtimestamp(now, tz)
    clock = dict(hour=int(hour) % 12 + 12 * (half == 'pm'), minute=int(minute or 0), second=0, microsecond=0)
    if not month:
        when = here.replace(**clock)
        return (when if when > here else when + dt.timedelta(days=1)).timestamp()
    number = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split().index(month) + 1
    years = [int(year)] if year else [here.year - 1, here.year, here.year + 1]
    options = []
    for y in years:
        try:
            options.append(dt.datetime(y, number, int(day), clock['hour'], clock['minute'], tzinfo=tz).timestamp())
        except ValueError:
            pass  # Feb 29 outside a leap year
    return min(options, key=lambda t: abs(t - now))


def parse_claude(text, now):
    def read(label):
        m = re.search(label + r': (\d+)% used([^\n]*)', text)
        if not m:
            return None
        when = re.search(r'resets ([^(\n]+) \(([^)]+)\)', m[2])
        return window(int(m[1]), claude_time(when[1], when[2], now) if when else None)
    five, week = read('Current session'), read(r'Current week \(all models\)')
    if not five and not week:
        raise ToolError('is not logged in' if '/login' in text else 'gave a usage report this app cannot read')
    return {'five': five or window(0, None), 'week': week}


def read_claude():
    out = run([claude(), '-p', '/usage', '--safe-mode', '--tools', '', '--strict-mcp-config',
               '--no-session-persistence', '--output-format', 'json'])
    return parse_claude(parse_json(out.stdout).get('result') or '', time.time())


def models_claude():
    return [('haiku', 'Haiku'), ('sonnet', 'Sonnet'), ('opus', 'Opus')]  # always the latest of each


def ok_claude(model=''):
    out = run([claude(), '-p', 'Ok', '--model', pick(models_claude(), model, 'haiku', 'haiku'), '--safe-mode', '--tools', '', '--strict-mcp-config',
               '--no-session-persistence', '--system-prompt', 'Reply only with: Ok', '--output-format', 'json'], 120)
    reply = parse_json(out.stdout)
    if reply.get('is_error'):
        raise ToolError('is not logged in' if '/login' in str(reply.get('result')) else 'did not accept the message')


# ---------- Antigravity ----------

def agy():
    return find(str(HOME / '.local/bin/agy'), 'agy')


def parse_antigravity(data, now):
    try:
        buckets = {b['id']: b for g in data['command']['data']['groups'] for b in g['buckets']}

        def get(name):
            b = buckets[name]
            reset = b.get('reset_time')
            return window(100 - 100 * b['remaining_fraction'],
                          dt.datetime.fromisoformat(reset).timestamp() if reset else None)
        result = {'five': started(get('gemini-5h'), now), 'week': get('gemini-weekly')}
        if '3p-5h' in buckets:
            result['other'] = {'name': 'Claude and GPT models', **started(get('3p-5h'), now)}
        return result
    except (KeyError, TypeError, ValueError):
        raise ToolError('is not logged in' if data.get('error') else 'gave a usage report this app cannot read') from None


def read_antigravity():
    return parse_antigravity(parse_json(run([agy(), 'usage', '--json']).stdout), time.time())


def parse_agy_models(text):
    """Gemini models at their lowest effort. The Claude and GPT models there have a separate limit."""
    rows = [line.split('\t') for line in text.splitlines() if '\t' in line]
    return [(i.strip(), name.replace(' (Low)', '').strip()) for i, name in rows
            if i.startswith('gemini') and i.strip().endswith('-low')]


def models_antigravity():
    return parse_agy_models(run([agy(), 'models'], 30).stdout)


def ok_antigravity(model=''):
    model = pick(offered(models_antigravity), model, 'hydrogen', 'gemini-4-hydrogen-low')
    out = run([agy(), '-p', 'Reply with only: ok', '--model', model,
               '--output-format', 'json', '--print-timeout', '60s'], 120)
    if parse_json(out.stdout).get('status') != 'SUCCESS':
        raise ToolError('did not accept the message')


# ---------- Codex ----------

def codex():
    return find('/usr/lib/chatgpt/resources/codex', 'codex')


def parse_codex(data, now):
    limits = (data.get('rateLimitsByLimitId') or {}).get('codex') or data.get('rateLimits') or {}
    five, week = (window(w['usedPercent'], w.get('resetsAt')) if w else None
                  for w in (limits.get('primary'), limits.get('secondary')))
    if not five and not week:
        raise ToolError('gave a usage report this app cannot read')
    return {'five': started(five or window(0, None), now), 'week': week}


def ask_codex(method):
    """Put one question to Codex's own local server. No message is sent."""
    WORK.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.Popen([codex(), 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, env=environment(), cwd=WORK)
    except OSError:
        raise ToolError('could not be started') from None
    killer = threading.Timer(40, proc.kill)
    killer.start()
    try:
        def call(seq, method, params):
            proc.stdin.write(json.dumps({'id': seq, 'method': method, 'params': params}) + '\n')
            proc.stdin.flush()
            for line in proc.stdout:
                reply = json.loads(line)
                if reply.get('id') == seq:
                    if 'result' not in reply:
                        raise ToolError('is not logged in')
                    return reply['result']
            raise ToolError('gave no usable reply')
        call(1, 'initialize', {'clientInfo': {'name': 'fresh_five', 'version': '2'}})
        return call(2, method, {})
    except (OSError, ValueError):
        raise ToolError('gave no usable reply') from None
    finally:
        killer.cancel()
        proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def read_codex():
    return parse_codex(ask_codex('account/rateLimits/read'), time.time())


def models_codex():
    return [(m['model'], m.get('displayName') or m['model'])
            for m in ask_codex('model/list').get('data', []) if not m.get('hidden')]


def ok_codex(model=''):
    model = pick(offered(models_codex), model, 'luna', 'gpt-6-luna')
    out = run([codex(), 'exec', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only',
               '--ignore-user-config', '--no-read-memories', '--no-subagents', '--web-search', 'disabled',
               '--model', model, '--effort', 'low', 'Reply only with OK.'], 120)
    if out.returncode or not out.stdout.strip():
        raise ToolError('did not accept the message')


class Tool:
    def __init__(self, key, name, colour, icon, launcher, locate, read, ok, models, timers):
        self.key, self.name, self.colour, self.icon, self.launcher = key, name, colour, icon, launcher
        self.locate, self.read, self.send_ok, self.models, self.timers = locate, read, ok, models, timers

    def installed(self):
        try:
            return bool(self.locate())
        except ToolError:
            return False


# timers: other systemd units on this computer that send an "Ok" to the same tool
TOOLS = [
    Tool('claude', 'Claude', '#d97757', 'claude-desktop', 'com.anthropic.Claude', claude, read_claude, ok_claude, models_claude,
         ['claude-window.service', 'reset-pulse-primer.timer']),
    Tool('antigravity', 'Antigravity', '#4c8df6', 'antigravity', 'antigravity', agy, read_antigravity, ok_antigravity, models_antigravity,
         ['agy-window-primer.timer', 'reset-pulse-primer.timer']),
    Tool('codex', 'Codex', '#19a987', 'chatgpt', 'chatgpt', codex, read_codex, ok_codex, models_codex,
         ['codex-window.service', 'reset-pulse-primer.timer']),
]
TIMERS = {
    'claude-window.service': 'Claude window timer',
    'codex-window.service': 'Codex window timer',
    'agy-window-primer.timer': 'Antigravity window primer',
    'reset-pulse-primer.timer': 'Reset Pulse',
}


def active_timers():
    """Which of the other timers exist, and whether each is running: {unit: bool}."""
    try:
        out = subprocess.run(['systemctl', '--user', 'show', '-p', 'Id,LoadState,ActiveState', *TIMERS],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for block in out.split('\n\n'):
        unit = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if unit.get('LoadState') == 'loaded' and unit.get('Id') in TIMERS:
            found[unit['Id']] = unit['ActiveState'] in ('active', 'activating')
    return found
