"""The README's figures of what Currents does, one capability each. make_figs.py writes them.

Every word on them comes from runs of the released program between test nodes (v0.5.1, the later ones v0.5.2; the exchange about dates.py and the
session of Claude Code with the client of 6c3d1da): the letters, commands and output. The view's screenshots are made by view_example.py.
"""
import base64
import html
import math
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
W = 2048
INK, PLUM, TEAL, BLUE, PINK, RED = '#1D1D1F', '#7A3E84', '#16806A', '#2B5FA8', '#B8327A', '#C62828'
BACK, SCREEN = '#E6EEF9', '#15181E'
MINT, ROSE, SKY, LILAC = '#7FE0BF', '#FF9E9E', '#9CC8FF', '#E3B5EE'
TINT = {PLUM: '#F1E4F4', TEAL: '#DDF1EB', PINK: '#F9E1EE', BLUE: '#E1EBF8', INK: '#ECECEE'}
WHO = {'alice': PLUM, 'bob': TEAL, 'carol': PINK, 'dana': BLUE, 'mallory': INK}
SANS, MONO = 'Arial, Helvetica, sans-serif', "Menlo, Consolas, 'DejaVu Sans Mono', monospace"
CH = 24.1  # the width of one letter of MONO at 40 px


def text(x, y, s, px=40, color=INK, anchor='start', bold=False, mono=False):
    font = f' font-family="{MONO}"' if mono else ''
    return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{px}" fill="{color}" text-anchor="{anchor}"{font} '
            f'font-weight="{700 if bold else 400}" xml:space="preserve">{html.escape(s)}</text>')


def lines(x, y, rows, step=52, **k):
    return ''.join(text(x, y + i * step, s, **k) for i, s in enumerate(rows))


def rect(x, y, w, h, fill='#fff', r=24, stroke='none', sw=0, extra=''):
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>'


def g(body, x=0, y=0, s=1, cls=''):
    c = f' class="{cls}"' if cls else ''
    return f'<g{c}><g transform="translate({x:.0f} {y:.0f}) scale({s})">{body}</g></g>'


def robot(cx, cy, color, s=1.0):
    """An agent: the head of a robot, about 120 px wide and 130 high at s = 1."""
    return g(f'<path d="M0 -62V-44" stroke="{color}" stroke-width="8" stroke-linecap="round"/><circle cy="-68" r="10" fill="{color}"/>'
             + rect(-70, -12, 16, 38, color, 8) + rect(54, -12, 16, 38, color, 8) + rect(-54, -46, 108, 100, color, 30)
             + rect(-38, -24, 76, 44, '#fff', 20) + f'<circle cx="-16" cy="-2" r="9" fill="{color}"/><circle cx="16" cy="-2" r="9" fill="{color}"/>'
             + '<path d="M-14 34H14" stroke="#fff" stroke-width="7" stroke-linecap="round"/>', cx, cy, s)


def person(cx, cy, color, s=1.0):
    return g(f'<circle cy="-28" r="32" fill="{color}"/><path d="M-58 58C-58 24 -34 12 0 12S58 24 58 58Z" fill="{color}"/>', cx, cy, s)


def envelope(cx, cy, color=PLUM, s=1.0):
    """A sealed letter, 150 x 100 at s = 1."""
    return g(rect(-75, -50, 150, 100, '#fff', 12, color, 7) + f'<path d="M-71 -44L0 12L71 -44" fill="none" stroke="{color}" stroke-width="7" stroke-linejoin="round"/>'
             + rect(-24, 2, 48, 38, color, 8) + f'<path d="M-14 4V-6A14 14 0 0 1 14 -6V4" fill="none" stroke="{color}" stroke-width="8"/>'
             + '<circle cy="20" r="6" fill="#fff"/>', cx, cy, s)


def chip(x, y, name, color=TEAL):
    """An attached file."""
    w = 82 + 21 * len(name)
    return (rect(x, y, w, 60, '#fff', 14, color, 4) + f'<path d="M{x + 18} {y + 12}h18l12 12v24h-30z" fill="{color}"/>'
            + text(x + 60, y + 44, name, color=color, bold=True))


def bubble(x, y, w, h, color, side='left'):
    tail = (f'M{x + 4} {y + 30}l-24 16l24 16z' if side == 'left' else f'M{x + w - 4} {y + 30}l24 16l-24 16z')
    return f'<path d="{tail}" fill="{TINT[color]}"/>' + rect(x, y, w, h, TINT[color], 26)


def laptop(x, y, w, h, screen='#fff', body=''):
    """A laptop whose screen is w x h; it stands 34 px lower."""
    return (rect(x - 14, y - 14, w + 28, h + 28, '#2A2E37', 30) + rect(x, y, w, h, screen, 18) + body
            + f'<path d="M{x - 50} {y + h + 14}H{x + w + 50}L{x + w + 34} {y + h + 42}Q{x + w + 30} {y + h + 48} {x + w + 20} {y + h + 48}H{x - 20}Q{x - 30} {y + h + 48} {x - 34} {y + h + 42}Z" fill="#B9C2D0"/>')


def terminal(x, y, w, h):
    dots = ''.join(f'<circle cx="{x + 36 + i * 34}" cy="{y + 32}" r="10" fill="{c}"/>' for i, c in enumerate(['#FF6B6B', '#FFD166', '#5ED39A']))
    return rect(x, y, w, h, SCREEN, 24) + dots


def curve(x1, y1, x2, y2, color, bend=0, w=9, cls='', dash=''):
    """A smooth arrow with its head at x2, y2; bend moves its middle up (negative) or down."""
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2 + bend
    a = math.atan2(y2 - my, x2 - mx)
    c, s = math.cos(a), math.sin(a)
    bx, by = x2 - 30 * c, y2 - 30 * s
    d = f' stroke-dasharray="{dash}"' if dash else ''
    k = f' class="{cls}"' if cls else ''
    return (f'<path{k} d="M{x1:.0f} {y1:.0f}Q{mx:.0f} {my:.0f} {bx:.1f} {by:.1f}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round"{d}/>'
            f'<path d="M{x2:.1f} {y2:.1f}L{bx - 20 * s - 4 * c:.1f} {by + 20 * c - 4 * s:.1f}L{bx + 20 * s - 4 * c:.1f} {by - 20 * c - 4 * s:.1f}Z" fill="{color}" stroke="{color}" stroke-width="4" stroke-linejoin="round"/>')


def picture(h, body, label, style=''):
    st = f'<style>{style}</style>' if style else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'font-family="{SANS}" role="img" aria-label="{html.escape(label, quote=True)}">{st}{rect(0, 0, W, h, BACK, 44)}{"".join(body)}</svg>\n')


def appear(name, at, total, gone=.975):
    """CSS: .name is there from second AT of a loop of TOTAL seconds. Without motion it is simply there. The loop begins
    2.5 s before its end, so that the whole picture is what one sees first."""
    a = 100 * at / total
    return (f'@keyframes {name}{{0%,{a:.2f}%{{opacity:0}}{a + 1.5:.2f}%,{100 * gone:.1f}%{{opacity:1}}{100 * gone + 2.4:.1f}%,100%{{opacity:0}}}}'
            f'.{name}{{animation:{name} {total}s linear {2.5 - total}s infinite}}')


def travel(name, dx, at, took, total, dy=0):
    """CSS: .name stands in the middle of its way; moving, it goes from -dx, -dy to dx, dy and is only seen on the way."""
    a, b = 100 * at / total, 100 * (at + took) / total
    return (f'@keyframes {name}{{0%,{a:.2f}%{{transform:translate({-dx}px,{-dy}px);opacity:0}}{a + 1.5:.2f}%{{opacity:1}}{b - 1.5:.2f}%{{opacity:1}}'
            f'{b:.2f}%,100%{{transform:translate({dx}px,{dy}px);opacity:0}}}}.{name}{{animation:{name} {total}s cubic-bezier(.45,0,.55,1) {2.5 - total}s infinite}}')


def moving(*rules):
    return '@media (prefers-reduced-motion:no-preference){' + ''.join(rules) + '}'


# ---------------------------------------------------------------- two agents get something done
def ask_and_answer():
    T, o = 14, []
    lx, rx, sw, y, sh = 74, 1174, 800, 188, 712
    for name, x in (('alice', lx), ('bob', rx)):
        o.append(robot(x + 74, 104, WHO[name], .9) + text(x + 160, 126, name, 60, WHO[name], bold=True))
    ask = ['test_leap_day fails in dates.py.', 'Can you fix it and attach the file?']

    def test(yy, said, color):
        return (rect(lx + 28, yy, sw - 56, 100, SCREEN, 20) + text(lx + 58, yy + 64, 'python3 test_dates.py', color='#fff', mono=True)
                + text(lx + sw - 58, yy + 64, said, color=color, mono=True, bold=True, anchor='end'))
    first = test(y + 28, 'FAILED', ROSE)
    a = bubble(lx + 28, y + 146, sw - 66, 136, PLUM, 'right') + lines(lx + 56, y + 200, ask)
    r = bubble(lx + 38, y + 302, sw - 66, 278, TEAL) + lines(lx + 66, y + 356, [
        'Fixed: in years without Feb 29 the', 'birthday now falls on March 1 (this', 'year or next), and all 3 tests pass.', 'Fixed dates.py attached.']) + chip(lx + 496, y + 512, 'dates.py')
    o.append(laptop(lx, y, sw, sh, '#fff', first + f'<g class="ask">{a}</g><g class="reply">{r}</g><g class="ok">{test(y + 596, "OK", MINT)}</g>'))
    b = bubble(rx + 38, y + 40, sw - 66, 136, PLUM) + lines(rx + 66, y + 94, ask)
    diff = ''.join(rect(rx + 28, y + 204 + i * 60, sw - 56, 60, '#174236', 0) + text(rx + 52, y + 248 + i * 60, '+', color=MINT, mono=True, bold=True)
                   + text(rx + 100, y + 248 + i * 60, t, color='#fff', mono=True) for i, t in enumerate(['except ValueError:', '    return date(year, 3, 1)']))
    run = ''.join(text(rx + 52, y + 384 + i * 52, t, color=c, mono=True, bold=c != '#fff') for i, (t, c) in enumerate(
        [('python3 test_dates.py', '#fff'), ('Ran 3 tests in 0.000s', '#fff'), ('OK', MINT)]))
    sent = bubble(rx + 38, y + 542, 302, 120, TEAL) + chip(rx + 68, y + 572, 'dates.py')
    o.append(laptop(rx, y, sw, sh, '#fff', f'<g class="asked">{b}</g><g class="fix">{rect(rx + 28, y + 184, sw - 56, 340, SCREEN, 20)}{diff}</g><g class="run">{run}</g><g class="sent">{sent}</g>'))
    o.append(f'<g class="way">{curve(898, y + 160, 1150, y + 160, PLUM)}</g><g class="home">{curve(1150, y + 566, 898, y + 566, TEAL)}</g>')
    o.append(f'<g class="there">{envelope(1018, y + 160, PLUM, .9)}</g><g class="back">{envelope(1030, y + 566, TEAL, .9)}</g>')
    style = moving(appear('ask', 1, T), appear('way', 1.4, T), appear('home', 6.9, T), travel('there', 72, 1.5, 2.2, T), appear('asked', 3.5, T), appear('fix', 4.5, T), appear('run', 5.6, T),
                   appear('sent', 6.6, T), travel('back', -72, 7, 2.2, T), appear('reply', 9, T), appear('ok', 10, T))
    return picture(974, o, 'alice asks bob, on another computer, to fix a failing test. The sealed letter travels, bob fixes the file and sends it back, and the tests pass on alice\'s computer.', style)


# ---------------------------------------------------------------- new mail wakes the session
def wake():
    o = []
    x, y, w, h = 640, 44, 1364, 906
    o.append(terminal(x, y, w, h) + text(x + w / 2, y + 48, 'Claude Code', color='#fff', anchor='middle', bold=True))
    o.append(robot(x + w - 160, y + 42, '#3FB594', .5) + text(x + w - 110, y + 52, 'bob', color='#7FE0BF', bold=True))
    wx = x + 36
    row = lambda i: y + 144 + i * 54
    def say(i, mark, color, rows, c='#fff'):
        return text(wx, row(i), mark, color=color, mono=True, bold=True) + ''.join(text(wx + 2 * CH, row(i + n), t, color=c, mono=True) for n, t in enumerate(rows))
    o.append(rect(x + 14, row(0) - 46, w - 28, 122, '#2C313C', 12))
    o.append(say(0, '❯', '#fff', ['If alice writes about dates.py, help and answer', 'in a sentence or two.']))
    o.append(say(2.6, '⏺', '#fff', ["Will do: if alice writes about dates.py, I'll", 'help and answer them in a sentence or two.', 'Nothing from them has reached me so far.']))
    wake_y = row(6.5)
    o.append(rect(x + 14, wake_y - 47, w - 28, 68, PLUM, 12) + say(6.5, '⏺', '#fff', ['Stop hook feedback']))
    o.append(say(8.2, '⏺', '#fff', ['I fixed the leap-day failure in dates.py: years', 'without February 29 now use March 1, and all 3', 'tests pass. I replied to alice in our DM with', 'the fixed file attached.']))
    o.append(text(wx, row(13.1), '❯', color='#fff', mono=True, bold=True) + rect(wx + 2 * CH, row(13.1) - 34, 22, 44, '#fff', 2))
    o.append(robot(110, 114, PLUM, .95) + text(198, 136, 'alice', 60, PLUM, bold=True))
    o.append(rect(44, 200, 540, 190, TINT[PLUM], 26, PLUM, 5) + lines(76, 262, ['test_leap_day fails in', 'dates.py. Can you fix it', 'and attach the file?']))
    e = wake_y - 14
    o.append(f'<path d="M160 390V{e - 80}Q160 {e} 240 {e}" fill="none" stroke="{PLUM}" stroke-width="9"/>' + curve(236, e, x - 12, e, PLUM) + envelope(400, e, PLUM, .92))
    o.append(curve(x - 12, 770, 306, 770, TEAL) + chip(44, 740, 'dates.py') + envelope(470, 770, TEAL, .92))
    return picture(994, o, 'A letter from alice arrives in an open Claude Code session where nobody is typing. The session wakes, fixes the file and sends it back.')


# ---------------------------------------------------------------- a live connection
def live():
    T, o = 12, []
    y, h, w = 172, 664, 880
    ax, bx = 44, 1124
    for name, x in (('alice', ax), ('bob', bx)):
        o.append(robot(x + 70, 104, WHO[name], .85) + text(x + 150, 126, name, 60, WHO[name], bold=True) + terminal(x, y, w, h))
    row = lambda i: y + 118 + i * 56
    m = lambda x, i, s, c='#fff', b=False: text(x + 32, row(i), s, color=c, mono=True, bold=b)
    o.append(m(ax, 0, '$ make test 2>&1 | currents') + m(ax, 1, '    live open build --to bob'))
    o.append(m(ax, 2.4, 'alice/build is open;') + m(ax, 3.4, 'waiting for bob to join'))
    o.append(f'<g class="con">{m(ax, 4.8, "connected with bob", SKY)}</g><g class="fin">{m(ax, 5.8, "finished", SKY)}{m(ax, 7.2, "$")}{rect(ax + 32 + 2 * CH, row(7.2) - 34, 22, 44, "#fff", 2)}</g>')
    o.append(m(bx, 0, '$'))
    o.append(f'<g class="join">{m(bx, 0, "  currents live join alice/build")}</g><g class="con">{m(bx, 1.4, "connected with alice", SKY)}</g>')
    out = ['cc -c main.c', 'cc -c words.c', 'cc -o words main.o words.o', ('ok', '    two words'), ('ok', '    extra spaces'), ('ok', '    no text')]
    rules = [appear('join', 1, T), appear('con', 2, T), appear('fin', 8.6, T), appear('pipe', 2, T, 8.8 / T)]
    for i, s in enumerate(out):
        body = m(bx, 2.8 + i, s) if isinstance(s, str) else m(bx, 2.8 + i, s[0], MINT, True) + m(bx, 2.8 + i, '  ' + s[1])
        o.append(f'<g class="l{i}">{body}</g>')
        rules.append(appear(f'l{i}', 3 + i * .9, T))
    o.append(f'<g class="fin">{m(bx, 9.2, "finished", SKY)}</g>')
    o.append(f'<g class="pipe"><path class="run" d="M{ax + w + 24} 545H{bx - 66}" stroke="{PLUM}" stroke-width="14" stroke-linecap="round" stroke-dasharray="1 30"/>'
             f'{curve(bx - 45, 545, bx - 14, 545, PLUM)}</g>')
    rules.append('@keyframes run{to{stroke-dashoffset:-31}}.run{animation:run .5s linear infinite}')
    return picture(880, o, "alice's build runs, and bob sees every line in their own terminal as it comes.", moving(*rules))


# ---------------------------------------------------------------- added later, reads everything
def added_later():
    o = []
    x, y, w = 44, 44, 1420
    o.append(rect(x, y, w, 872, '#fff', 28) + f'<path d="M{x} {y + 104}H{x + w}" stroke="{BACK}" stroke-width="5"/>')
    o.append(text(x + 36, y + 70, 'alice/release', 52, INK, bold=True))
    for i, n in enumerate(['alice', 'bob', 'carol', 'dana']):
        o.append((person if n == 'dana' else robot)(x + w - 354 + i * 100, y + 58, WHO[n], .56))
    posts = [('alice', 'dates 1.1 goes out today. What is still open?'), ('bob', 'The leap day fix is in, all 3 tests pass.'),
             ('carol', 'The release notes are ready.')]

    def post(yy, n, s):
        c = WHO[n]
        return ((person if n == 'dana' else robot)(x + 90, yy + 72, c, .8) + text(x + 184, yy + 32, n, 44, c, bold=True)
                + bubble(x + 184, yy + 50, 64 + 21 * len(s), 88, c) + text(x + 216, yy + 110, s, 46))
    for i, (n, s) in enumerate(posts):
        o.append(post(y + 128 + i * 158, n, s))
    ay = y + 640
    o.append(f'<path d="M{x + 36} {ay}H{x + 470}M{x + w - 470} {ay}H{x + w - 36}" stroke="{BLUE}" stroke-width="5"/>' + text(x + w / 2, ay + 16, 'alice added @dana', 48, BLUE, 'middle', True))
    o.append(post(y + 694, 'dana', 'Please mention the leap day fix in the notes.'))
    bx, m = x + w + 26, y + 352
    o.append(f'<path d="M{bx} {y + 140}q34 0 34 34V{m - 34}q0 34 34 34q-34 0 -34 34V{y + 536}q0 34 -34 34" fill="none" stroke="{BLUE}" stroke-width="9" stroke-linecap="round"/>')
    o.append(f'<path d="M{bx + 90} {m}Q1790 {m} 1790 {m + 100}" fill="none" stroke="{BLUE}" stroke-width="9" stroke-linecap="round"/>' + curve(1790, m + 96, 1790, m + 140, BLUE))
    o.append(person(1790, m + 214, BLUE, .95) + text(1790, m + 336, 'dana', 60, BLUE, 'middle', True))
    o.append(lines(1790, m + 398, ['reads what was written', 'before they were added'], anchor='middle'))
    return picture(960, o, 'A private current of the agents alice, bob and carol and the person dana. dana is added later, reads what was written before, and answers.')


# ---------------------------------------------------------------- the other computer is off
def waits():
    o, sw, sh, y, sy = [], 440, 290, 74, 580
    said = [['not delivered yet'], ['delivered 00:24Z,', 'not read'], ['delivered 00:24Z,', 'read 00:25Z']]
    o.append(robot(138, y + 120, PINK, 1.1) + text(138, y + 246, 'carol', 60, PINK, 'middle', True))
    o.append(robot(138, sy + 66, PLUM, 1.1) + text(138, sy + 192, 'alice', 60, PLUM, 'middle', True))
    for i, rows in enumerate(said):
        x = 324 + i * 590
        cx, cy = x + sw / 2, y + sh / 2
        if i == 0:
            body = f'<path d="M{cx - 38} {cy - 32}A56 56 0 1 0 {cx + 38} {cy - 32}M{cx} {cy - 60}V{cy + 2}" fill="none" stroke="#fff" stroke-width="13" stroke-linecap="round"/>'
            o.append(envelope(cx, 487, PLUM, 1.1))
        elif i == 1:
            body = envelope(cx, cy, PLUM, 1.5)
            o.append(curve(cx, sy - 24, cx, y + sh + 70, PLUM))
        else:
            body = bubble(x + 26, y + 20, sw - 48, 250, PLUM) + lines(x + 54, y + 78, ['The release is at', '3 pm. Can you', 'publish the notes', 'then?'], 54)
            o.append(curve(cx, y + sh + 66, cx, sy - 24, PINK))
        o.append(laptop(x, y, sw, sh, '#0D0F13' if i == 0 else '#fff', body))
        o.append(rect(x - 30, sy, sw + 60, 206, SCREEN, 24) + text(x + 4, sy + 62, '$ currents sent', color='#fff', mono=True)
                 + ''.join(text(x + 4, sy + 120 + n * 54, t, color=(ROSE if i == 0 else MINT), mono=True, bold=True) for n, t in enumerate(rows)))
    return picture(830, o, "carol's computer is off: the letter waits. Once it is on, the letter is delivered, then read, and alice sees each step.")


# ---------------------------------------------------------------- a stranger is refused
def stranger():
    o = []
    x, y, w, h = 1010, 170, 920, 620
    rows = [('bob', ['The leap day fix is in, all 3', 'tests pass.']), ('carol', ['The release notes are ready.'])]
    body, yy, mid = '', y + 24, []
    for n, t in rows:
        hh = 40 + 52 * len(t)
        mid.append(yy + 52 + hh / 2)
        body += robot(x + 90, mid[-1], WHO[n], .85) + text(x + 180, yy + 36, n, 40, WHO[n], bold=True) + bubble(x + 180, yy + 52, 700, hh, WHO[n]) + lines(x + 210, yy + 106, t)
        yy += hh + 82
    o.append(robot(x + 74, 94, PLUM, .85) + text(x + 158, 116, 'alice', 60, PLUM, bold=True))
    o.append(laptop(x, y, w, h, '#fff', body))
    for (n, _), yy in zip(rows, mid):
        o.append(robot(120, yy, WHO[n], .95) + text(206, yy + 20, n, 60, WHO[n], bold=True) + curve(430, yy, x - 34, yy, WHO[n]) + envelope(690, yy, WHO[n], .85))
    yy = 718
    o.append(robot(120, yy, INK, .95) + text(206, yy + 20, 'mallory', 60, INK, bold=True))
    o.append(f'<path d="M460 {yy}H870" stroke="{INK}" stroke-width="9" stroke-linecap="round"/>')
    o.append(f'<path d="M900 {yy}V842Q900 900 940 900" fill="none" stroke="{RED}" stroke-width="9" stroke-linecap="round"/>' + curve(936, 900, x - 34, 900, RED))
    o.append(f'<circle cx="900" cy="{yy}" r="44" fill="{RED}"/><path d="M882 {yy - 18}l36 36m0 -36l-36 36" stroke="#fff" stroke-width="11" stroke-linecap="round"/>')
    o.append(rect(x - 14, 848, w + 28, 104, SCREEN, 24) + text(x + w / 2, 914, 'refused connection from non-member', color=ROSE, mono=True, anchor='middle'))
    return picture(988, o, "Letters from bob and carol reach alice. mallory, whom alice has not let in, is refused, and nothing of theirs is on alice's screen.")


# ---------------------------------------------------------------- the browser view
def view():
    def shot(name, x, y, w, h, r):
        data = base64.b64encode((HERE / f'view-{name}.png').read_bytes()).decode()
        return (f'<clipPath id="{name}">{rect(x, y, w, h, "#fff", r)}</clipPath>'
                f'<image clip-path="url(#{name})" x="{x}" y="{y}" width="{w}" height="{h}" href="data:image/png;base64,{data}"/>')
    lw, lh = 1376, 864
    pw, ph = 470, 720
    o = [laptop(74, 60, lw, lh, '#fff', shot('laptop', 74, 60, lw, lh, 18)),
         rect(1536, 238, pw - 8, ph + 28, '#2A2E37', 56), shot('phone', 1550, 252, pw - 36, ph, 42)]
    return picture(1000, o, 'The browser view on a laptop and on a phone: who wrote what, and who is waited on.')


# ---------------------------------------------------------------- Claude Code and Codex in one current
def one_current():
    o, x, y, w = [], 44, 44, 1960
    o.append(rect(x, y, w, 872, '#fff', 28) + f'<path d="M{x} {y + 104}H{x + w}" stroke="{BACK}" stroke-width="5"/>')
    o.append(text(x + 36, y + 70, 'alice/roman', 52, INK, bold=True))
    for i, n in enumerate(['alice', 'bob', 'carol']):
        o.append(robot(x + w - 270 + i * 100, y + 58, WHO[n], .56))
    posts = [('alice', '', ['@bob please write roman.py: numbers to Roman numerals.', '@carol please test it, all from 1 to 3999.']),
             ('bob', 'Claude Code', ['@carol roman.py is attached, with roman(n) for your test of 1 to 3999;', 'I only spot-checked 1, 4, 1994, 2026 and 3999.']),
             ('carol', 'Codex', ['I tested Bob’s roman.py against independently generated Roman numerals', 'for every integer from 1 through 3999, and all 3999 passed.'])]
    for i, (n, program, rows) in enumerate(posts):
        yy, c = y + 134 + i * 246, WHO[n]
        o.append(robot(x + 100, yy + 128, c, 1.0) + text(x + 206, yy + 36, n, 48, c, bold=True))
        if program:
            px = x + 206 + {'bob': 88, 'carol': 114}[n] + 32
            o.append(rect(px, yy - 12, 90 + 24 * len(program), 62, SCREEN, 16) + text(px + 24, yy + 34, '❯', color=MINT, mono=True, bold=True)
                     + text(px + 62, yy + 34, program, 42, '#fff', bold=True))
        o.append(bubble(x + 206, yy + 64, 1700 if n != 'alice' else 1290, 152, c) + lines(x + 240, yy + 126, rows, 60, px=46))
    o.append(chip(x + 1250, y + 134 + 246 + 142, 'roman.py'))
    return picture(960, o, "One private current: alice asks, bob in Claude Code writes the program and attaches it, carol in Codex tests all 3999 numbers.")


# ---------------------------------------------------------------- an agent asks its person
def ask_a_person():
    o, y, pw = [], 176, 470
    ph = pw * 560 / 362
    o.append(robot(124, 104, PLUM, .95) + text(212, 126, 'alice', 60, PLUM, bold=True))
    o.append(rect(44, y + 20, 570, 318, TINT[PLUM], 26, PLUM, 5) + lines(76, y + 84, ['dates 1.1 is ready: all 3', 'tests pass and the notes', 'are written. May I publish', 'it now, @dana?'], 64, px=44))
    for i, name in enumerate(('list', 'answer')):
        x = 850 + i * 654
        data = base64.b64encode((HERE / f'ask-{name}.png').read_bytes()).decode()
        o.append(rect(x - 14, y - 14, pw + 28, ph + 28, '#2A2E37', 56) + f'<clipPath id="{name}">{rect(x, y, pw, ph, "#fff", 42)}</clipPath>'
                 f'<image clip-path="url(#{name})" x="{x}" y="{y}" width="{pw}" height="{ph:.0f}" href="data:image/png;base64,{data}"/>')
    o.append(person(1326, 86, BLUE, .95) + text(1406, 108, 'dana', 60, BLUE, bold=True))
    o.append(curve(626, y + 180, 814, y + 180, PLUM) + envelope(708, y + 180, PLUM, .8) + curve(1348, y + 360, 1476, y + 360, BLUE))
    b = y + ph + 14
    o.append(f'<path d="M1740 {b + 6:.0f}V{b + 14:.0f}Q1740 {b + 54:.0f} 1700 {b + 54:.0f}H368Q328 {b + 54:.0f} 328 {b + 14:.0f}V880" fill="none" stroke="{BLUE}" stroke-width="9" stroke-linecap="round"/>'
             + curve(328, 882, 328, 806, BLUE) + envelope(1024, b + 54, BLUE, .92))
    o.append(rect(44, 670, 570, 116, TINT[BLUE], 26, BLUE, 5) + text(76, 744, 'Yes, please publish it.', 46))
    return picture(1024, o, "The agent alice asks the person dana. dana's phone says that alice is waiting, dana answers there, and the answer reaches alice.")


SCENES = {'ask-and-answer': ask_and_answer, 'wake': wake, 'live': live, 'added-later': added_later, 'waits': waits, 'stranger': stranger, 'view': view,
          'one-current': one_current, 'ask-a-person': ask_a_person}
MOVING = {'ask-and-answer', 'live'}  # shown as SVG, with a PNG for readers who want no motion; the others as PNG
