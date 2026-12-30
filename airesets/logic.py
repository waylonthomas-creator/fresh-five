"""Decisions and wording. Nothing here touches the network, the disk or the screen."""
import datetime as dt
import math

SPAN = 5 * 3600
FLOOR = 5          # percent of the weekly limit below which no "Ok" is sent
LOW = 20           # percent left at which a limit counts as low
COOLDOWN = 600     # seconds between two "Ok"s to one tool
FRESH = 180        # an "Ok" is only sent on the strength of a reading this recent

DEFAULTS = {
    'auto': {'claude': False, 'antigravity': False, 'codex': False},  # off until the user turns it on
    'show': {'claude': True, 'antigravity': True, 'codex': True},
    'models': {'claude': '', 'antigravity': '', 'codex': ''},  # which model gets the "Ok"; '' picks the smallest
    'welcomed': False,  # nothing is sent on its own until the welcome screen has been finished
    'quiet': False, 'quiet_from': '23:00', 'quiet_to': '06:00',
    'icons': False,  # show each tool's own installed icon instead of a lettered badge
    'clock24': False, 'compact': False,
    'notify_ok': True, 'notify_low': True, 'notify_back': True,
    'explained': False,  # whether the "still running in the tray" note has been shown
}


# ---------- state of one tool ----------

def running(data, now):
    five = data.get('five')
    return bool(five and five['reset'] and five['reset'] > now)


def left_now(data, now):
    """Percent of the 5-hour limit left, allowing for a reset since the last reading."""
    five = data.get('five')
    if not five:
        return None
    return 100 if five['reset'] and five['reset'] <= now else five['left']


def week_left(data, now):
    week = data.get('week')
    if not week:
        return None
    return 100 if week['reset'] and week['reset'] <= now else week['left']


def usable_at(data, now):
    """When the tool can next be used: `now` if it already can, None if unknown."""
    left = left_now(data, now)
    if left is None:
        return None
    waits = [now]
    if left <= 0:
        waits.append(data['five']['reset'] or now)
    if week_left(data, now) == 0:
        waits.append(data['week']['reset'] or now)
    return max(waits)


def runs_out(data, now):
    """When the 5-hour limit runs out at the average pace so far, if that is before it resets."""
    if not running(data, now):
        return None
    left, reset = data['five']['left'], data['five']['reset']
    elapsed, used = SPAN - (reset - now), 100 - left
    if elapsed < 1200 or used < 10 or left <= 0:
        return None
    when = now + left * elapsed / used
    return when if when < reset - 600 else None


# ---------- quiet hours ----------

def minutes(text):
    hour, minute = text.split(':')
    return int(hour) * 60 + int(minute)


def quiet_until(settings, stamp):
    """End of the quiet period containing `stamp`, or None outside quiet hours."""
    if not settings['quiet'] or settings['quiet_from'] == settings['quiet_to']:
        return None
    start, end = minutes(settings['quiet_from']), minutes(settings['quiet_to'])
    t = dt.datetime.fromtimestamp(stamp)
    here = t.hour * 60 + t.minute
    if not (start <= here < end if start < end else here >= start or here < end):
        return None
    finish = t.replace(hour=end // 60, minute=end % 60, second=0, microsecond=0)
    if finish.timestamp() <= stamp:
        finish = (finish + dt.timedelta(days=1)).replace(hour=end // 60, minute=end % 60)
    return finish.timestamp()


# ---------- when to send an "Ok" ----------

def should_send(key, data, settings, now):
    """True when the tool's window has ended, nothing has restarted it, and sending is allowed."""
    if not settings['welcomed'] or not settings['auto'].get(key) or data.get('error') or now - data.get('at', 0) > FRESH:
        return False
    if not data.get('five') or running(data, now) or left_now(data, now) <= 0:
        return False
    if (week_left(data, now) if data.get('week') else 100) <= FLOOR:
        return False
    return not quiet_until(settings, now) and now - data.get('tried', 0) >= COOLDOWN


def next_check(data, settings, now, visible, others):
    """When to read this tool's usage again."""
    if data.get('error'):
        return now + min(900, 60 * 2 ** min(4, data.get('failures', 1) - 1))
    due = now + (300 if visible else 900)
    five = data.get('five') or {}
    # Other timers act within about 95 seconds of a reset. Let them go first, then fill any gap.
    settle = 120 if others else 10
    if five.get('reset') and five['reset'] + settle > now:
        due = min(due, five['reset'] + settle)
    elif not running(data, now):
        due = min(due, now + 120)
        until = quiet_until(settings, now)
        if until:
            due = min(max(due, now + 300), until + 5)
    return due


def forecast(key, data, settings, now, horizon, others):
    """Expected windows as [(start, end)], the current one first."""
    if not data.get('five'):
        return []
    spans = []
    start = now
    if running(data, now):
        spans.append((now, data['five']['reset']))
        start = data['five']['reset']
    automatic = settings['auto'].get(key) or others
    week = data.get('week')
    if week and week['reset'] and week_left(data, now) <= FLOOR:
        start = max(start, week['reset'])
    while automatic and start < now + horizon:
        if not others:
            start = quiet_until(settings, start) or start
            if start >= now + horizon:
                break
        spans.append((start, start + SPAN))
        start += SPAN
    return spans


# ---------- wording ----------

def clock(stamp, settings, now=None):
    t = dt.datetime.fromtimestamp(stamp)
    text = t.strftime('%H:%M' if settings['clock24'] else '%-I:%M %p')
    if now is not None and stamp - now > 20 * 3600:
        text = t.strftime('%a ') + text
    return text


def countdown(seconds):
    """('1h 08m', '42s'): the main part and the seconds."""
    s = max(0, math.ceil(seconds))
    days, hours, mins = s // 86400, s // 3600 % 24, s // 60 % 60
    if days:
        return f'{days}d {hours}h', ''
    if hours:
        return f'{hours}h {mins:02d}m', f'{s % 60:02d}s'
    return (f'{mins}m', f'{s % 60:02d}s') if mins else (f'{s}s', '')


def short(seconds):
    return countdown(math.ceil(seconds / 60) * 60)[0]


def describe(data, settings, now):
    """Main text, seconds, and the line under the tool's name."""
    if not data.get('five'):
        if not data.get('error'):
            return '…', '', 'Checking usage'
        words = data['error'].removeprefix('is ')
        return '–', '', words[0].upper() + words[1:]
    if week_left(data, now) == 0 and data['week']['reset']:
        reset = data['week']['reset']
        return *countdown(reset - now), f'Weekly limit reached, resets {clock(reset, settings, now)}'
    if running(data, now):
        reset = data['five']['reset']
        words = 'Limit reached, resets' if data['five']['left'] <= 0 else 'Resets'
        return *countdown(reset - now), f'{words} {clock(reset, settings, now)}'
    if data['five']['reset']:
        return 'Ready', '', f"Reset at {clock(data['five']['reset'], settings)}"
    return 'Ready', '', 'No window running'


def auto_text(key, data, settings, now, others):
    if settings['auto'].get(key):
        week = week_left(data, now)
        if week is not None and week <= FLOOR:
            return 'Auto-OK waiting for weekly reset'
        until = quiet_until(settings, now)
        if until and others:
            return f'Auto-OK paused, but {others[0]} is on'
        return f'Auto-OK paused until {clock(until, settings)}' if until else 'Auto-OK on'
    return f'Auto-OK by {others[0]}' if others else 'Auto-OK off'


def advice(tools, states, settings, now):
    """The one tool worth using next, as (heading, reason)."""
    known = [(t, states[t.key]) for t in tools if usable_at(states.get(t.key, {}), now) is not None]
    if not known:
        waiting = not all(states.get(t.key, {}).get('error') for t in tools)
        return ('Checking your limits', 'This takes a few seconds') if waiting else (
            "Can't read your limits", 'Trying again shortly')
    usable = [(t, s) for t, s in known if usable_at(s, now) <= now]
    if not usable:
        tool, state = min(known, key=lambda p: usable_at(p[1], now))
        when = usable_at(state, now)
        return 'Everything is used up', f'{tool.name} is back first, at {clock(when, settings, now)}'
    healthy = [(t, s) for t, s in usable if left_now(s, now) >= 10 and (week_left(s, now) or 100) > FLOOR]
    active = [(t, s) for t, s in healthy if running(s, now)]
    if active:
        tool, state = min(active, key=lambda p: p[1]['five']['reset'])
        return f'Use {tool.name} now', (f"{state['five']['left']}% left, and it starts fresh in "
                                         f"{short(state['five']['reset'] - now)}")
    if healthy:
        tool, state = max(healthy, key=lambda p: week_left(p[1], now) or 100)
        return f'Use {tool.name} now', 'Its full 5-hour limit is ready'
    tool, state = max(usable, key=lambda p: min(left_now(p[1], now), week_left(p[1], now) or 100))
    return 'Running low everywhere', f'{tool.name} has the most left'


def order(tools, states, now):
    """Tools by next reset, soonest first; ready ones after those, unknown ones last."""
    def rank(tool):
        state = states.get(tool.key, {})
        if not state.get('five'):
            return 2, 0
        if week_left(state, now) == 0 and state['week']['reset']:
            return 0, state['week']['reset']
        return (0, state['five']['reset']) if running(state, now) else (1, 0)
    return sorted(tools, key=rank)
