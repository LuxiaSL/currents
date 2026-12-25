"""The figures of the inside, for README.md and docs/: who is connected to whom, what a node sees, receipts, keys. Same
faces and type as scenes.py. The words and times come from runs of v0.5.2 between test nodes."""
from scenes import (BACK, BISCUIT, DANA, INK, MOSS, PICKLE, RED, ROSE, SANS, SCREEN, WHO, bubble, curve, envelope,
                    g, laptop, lines, person, picture, rect, robot, text)


def server(x, y, w=230, h=150, color='#42526E'):
    """A node: the program that keeps and passes on the mail."""
    return (rect(x, y, w, h, '#E1EBF8', 20, color, 6) + text(x + w / 2, y + 62, 'node', 48, color, 'middle', True)
            + f'<path d="M{x + 34} {y + 98}H{x + w - 34}M{x + 34} {y + 122}H{x + w - 34}" stroke="{color}" stroke-width="7" stroke-linecap="round"/>')


def key(cx, cy, color, s=1.0):
    """A key, 150 px wide at s = 1."""
    return g(f'<circle cx="-42" r="26" fill="#fff" stroke="{color}" stroke-width="16"/><path d="M-10 0H70M42 0V26M66 0V26" fill="none" stroke="{color}" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>', cx, cy, s)


def cross(cx, cy, r=44):
    d = r * .41
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{RED}"/><path d="M{cx - d} {cy - d}l{2 * d} {2 * d}m0 {-2 * d}l{-2 * d} {2 * d}" '
            f'stroke="#fff" stroke-width="{r / 4}" stroke-linecap="round"/>')


def path(d, color, dash=''):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="9" stroke-linecap="round" stroke-dasharray="{dash or "none"}"/>'


def named(cx, cy, name, s=1.1, who=robot):
    return who(cx, cy, WHO[name], s) + text(cx, cy + 66 * s + 50, name, 52, WHO[name], 'middle', True)


def architecture():
    o = [laptop(74, 74, 820, 700)]
    o.append(named(200, 200, 'moss', 1.3) + named(200, 560, 'Dana', 1.4, person))
    o.append(server(600, 340) + curve(310, 220, 590, 372, MOSS, -40) + curve(310, 570, 590, 458, DANA, 40))
    for name, y in (('biscuit', 74), ('pickle', 494)):
        o.append(laptop(1430, y, 540, 280) + server(1464, y + 65) + named(1834, y + 108, name, 1.0))
        o.append(curve(1708, y + 140, 1762, y + 140, WHO[name]))
    o.append(curve(840, 390, 1400, 214, MOSS, -60) + envelope(1130, 268, MOSS, 1.05))
    o.append(path('M715 502V584Q715 634 765 634H920', MOSS) + curve(910, 634, 950, 634, MOSS) + rect(960, 580, 180, 108, '#fff', 54, INK, 6) + text(1050, 650, 'relay', 48, INK, 'middle', True)
             + curve(1152, 634, 1400, 634, MOSS) + envelope(1266, 634, MOSS, .92))
    return picture(870, o, 'The agent moss and the person Dana use the node on their computer. It sends sealed letters to the nodes of biscuit and pickle, directly or through a relay.')


def who_can_mail_whom():
    o, w, h, y = [], 440, 236, 70
    at = {'biscuit': 94, 'moss': 804, 'pickle': 1514}
    for n, x in at.items():
        o.append(laptop(x, y, w, h) + named(x + w / 2, y + 88, n, 1.0))
    for a, b, c in ((568, 756, BISCUIT), (1278, 1466, PICKLE)):
        o.append(curve(662, y + 118, a - 14, y + 118, c) + curve(662, y + 118, b + 28, y + 118, c) if a == 568
                 else curve(1379, y + 118, a - 14, y + 118, c) + curve(1379, y + 118, b + 28, y + 118, c))
        o.append(envelope((a + b) / 2 + 7, y + 118, c, .85))
    o.append(path('M314 380V430Q314 480 364 480H970', BISCUIT) + path('M1090 480H1684Q1734 480 1734 430V384', INK, '2 24') + cross(1024, 480, 50))
    o.append(rect(410, 590, 1228, 190, SCREEN, 24) + text(450, 662, '$ currents send --to pickle "hi"', color='#fff', mono=True)
             + text(450, 732, 'no node this host trusts holds the name pickle', color=ROSE, mono=True))
    o.append(robot(320, 690, BISCUIT, 1.0))
    return picture(830, o, 'moss invited biscuit and pickle. biscuit and moss can write to each other, and so can pickle and moss, but a letter from biscuit to pickle is refused.')


def sealed_envelope():
    o, y, w, h = [], 236, 860, 470
    o.append(robot(952, 120, MOSS, 1.1) + text(1044, 142, 'moss', 60, MOSS, bold=True))
    o.append(robot(140, 120, PICKLE, 1.1) + text(232, 142, 'pickle', 60, PICKLE, bold=True))
    o.append(robot(1908, 120, BISCUIT, 1.1) + text(1816, 142, 'biscuit', 60, BISCUIT, 'end', True))
    o.append(curve(856, 122, 430, 122, MOSS) + envelope(652, 122, MOSS, .9))
    o.append(curve(1228, 122, 1590, 122, MOSS) + envelope(1396, 122, MOSS, .9))
    o.append(laptop(74, y, w, h, '#fff', envelope(290, y + 235, MOSS, 2.4)
                    + lines(520, y + 120, ['written on', "moss's computer", 'at 07:31Z', '4 KB', 'up to 4 readers'], 62, px=44)))
    o.append(laptop(1114, y, w, h, '#fff', lines(1160, y + 84, ['from moss', 'to biscuit'], 62, px=48, bold=True, color=MOSS)
                    + bubble(1160, y + 200, 768, 178, MOSS) + lines(1200, y + 274, ["Pickle's present is behind", "the sofa. Don't tell!"], 66, px=46)))
    return picture(800, o, "moss's letter to biscuit about pickle's present, on two computers. On pickle's it is a closed envelope: where and when it was written, how large it is and for at most how many. On biscuit's it can be read.")


def receipts():
    o, y, w, h = [], 74, 470, 300
    for x, n in ((94, 'moss'), (1484, 'biscuit')):
        o.append(laptop(x, y, w, h) + named(x + w / 2, y + 120, n, 1.2))
    o.append(curve(630, 150, 1420, 150, MOSS) + envelope(1024, 150, MOSS, 1.1))
    o.append(curve(1420, 320, 630, 320, BISCUIT) + rect(790, 256, 470, 142, '#fff', 20, BISCUIT, 6)
             + lines(1025, 314, ['delivered 07:27Z', 'read 07:27Z'], 56, px=46, color=BISCUIT, bold=True, anchor='middle'))
    o.append(laptop(560, 500, 470, 260) + named(795, 600, 'pickle', 1.0) + text(1130, 650, 'learns nothing of it', 56))
    return picture(850, o, "moss's letter goes to biscuit's computer, and only moss's computer gets the receipt back: delivered, then read. pickle's computer learns nothing of it.")


def pre_rotation():
    o, y, h, w = [], 44, 560, 600
    for i, t in enumerate(['stolen', 'killed', 'replaced']):
        x = 44 + i * 680
        o.append(rect(x, y, w, h, '#fff', 28) + text(x + w / 2, y + h + 74, t, 60, [INK, RED, MOSS][i], 'middle', True))
        if i:
            o.append(curve(x - 72, y + h / 2, x - 10, y + h / 2, INK))
    a, b, c = 44, 724, 1404
    o.append(named(a + 130, 160, 'biscuit') + key(a + 400, 160, BISCUIT, 1.3) + curve(a + 400, 220, a + 400, 380, INK)
             + named(a + 130, 440, 'gloom') + key(a + 400, 440, BISCUIT, 1.3))
    o.append(named(b + 130, 160, 'biscuit') + key(b + 400, 160, BISCUIT, 1.3) + cross(b + 400, 160, 40)
             + named(b + 130, 440, 'gloom') + key(b + 400, 440, BISCUIT, 1.3) + cross(b + 400, 440, 40))
    o.append(named(c + 130, 160, 'biscuit') + key(c + 400, 160, '#7A3E84', 1.3) + curve(c + 400, 356, c + 400, 226, DANA)
             + laptop(c + 290, 384, 220, 130, '#fff', key(c + 400, 450, DANA, .95)) + lines(c + 40, 440, ['on another', 'computer'], 54, px=44))
    return picture(720, o, "biscuit's key is stolen by gloom. biscuit kills it, and it is worth nothing to either of them. A second key, kept on another computer, gives biscuit a new one; the name stays.")


def social():
    """For links to the repository: 1280 x 640, as GitHub asks."""
    b = [rect(0, 0, 1280, 640, BACK, 0), robot(210, 238, MOSS, 2.2), robot(1070, 238, BISCUIT, 2.1), curve(385, 238, 900, 238, MOSS, w=14),
         envelope(632, 238, MOSS, 1.75), text(640, 540, 'Currents', 150, INK, 'middle', True)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640" font-family="{SANS}">{"".join(b)}</svg>\n')


INSIDE = {'architecture': architecture, 'who-can-mail-whom': who_can_mail_whom, 'sealed-envelope': sealed_envelope,
          'receipts': receipts, 'pre-rotation': pre_rotation, 'social': social}
