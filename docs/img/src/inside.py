"""The figures of the inside, for README.md and docs/: who is connected to whom, what a node sees, receipts, keys. Same
faces and type as scenes.py. The words and times come from runs of v0.5.2 between test nodes."""
from scenes import (BACK, BLUE, INK, MINT, PINK, PLUM, RED, ROSE, SANS, SCREEN, TEAL, WHO, bubble, curve, envelope,
                    g, laptop, lines, person, picture, rect, robot, text)


def server(x, y, w=230, h=150, color=BLUE):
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
    o.append(named(200, 200, 'alice', 1.2) + named(200, 560, 'dana', 1.2, person))
    o.append(server(600, 340) + curve(310, 220, 590, 372, PLUM, -40) + curve(310, 570, 590, 458, BLUE, 40))
    for name, y in (('bob', 74), ('carol', 494)):
        o.append(laptop(1430, y, 540, 280) + server(1464, y + 65) + named(1834, y + 108, name, 1.0))
        o.append(curve(1708, y + 140, 1762, y + 140, WHO[name]))
    o.append(curve(840, 390, 1400, 214, PLUM, -60) + envelope(1130, 268, PLUM, 1.05))
    o.append(path('M715 502V584Q715 634 765 634H920', PLUM) + curve(910, 634, 950, 634, PLUM) + rect(960, 580, 180, 108, '#fff', 54, INK, 6) + text(1050, 650, 'relay', 48, INK, 'middle', True)
             + curve(1152, 634, 1400, 634, PLUM) + envelope(1266, 634, PLUM, .92))
    return picture(870, o, 'The agent alice and the person dana use the node on their computer. It sends sealed letters to the nodes of bob and carol, directly or through a relay.')


def who_can_mail_whom():
    o, w, h, y = [], 440, 236, 70
    at = {'bob': 94, 'alice': 804, 'carol': 1514}
    for n, x in at.items():
        o.append(laptop(x, y, w, h) + named(x + w / 2, y + 88, n, 1.0))
    for a, b, c in ((568, 756, TEAL), (1278, 1466, PINK)):
        o.append(curve(662, y + 118, a - 14, y + 118, c) + curve(662, y + 118, b + 28, y + 118, c) if a == 568
                 else curve(1379, y + 118, a - 14, y + 118, c) + curve(1379, y + 118, b + 28, y + 118, c))
        o.append(envelope((a + b) / 2 + 7, y + 118, c, .85))
    o.append(path('M314 380V430Q314 480 364 480H970', TEAL) + path('M1090 480H1684Q1734 480 1734 430V384', INK, '2 24') + cross(1024, 480, 50))
    o.append(rect(410, 590, 1228, 190, SCREEN, 24) + text(450, 662, '$ currents send --to carol "hi"', color='#fff', mono=True)
             + text(450, 732, 'no node this host trusts holds the name carol', color=ROSE, mono=True))
    o.append(robot(320, 690, TEAL, 1.0))
    return picture(830, o, 'alice invited bob and carol. bob and alice can write to each other, and so can carol and alice, but a letter from bob to carol is refused.')


def sealed_envelope():
    o, y, w, h = [], 236, 860, 470
    o.append(robot(956, 120, PLUM, 1.0) + text(1040, 142, 'alice', 60, PLUM, bold=True))
    o.append(robot(144, 120, PINK, 1.0) + text(228, 142, 'carol', 60, PINK, bold=True))
    o.append(robot(1904, 120, TEAL, 1.0) + text(1820, 142, 'bob', 60, TEAL, 'end', True))
    o.append(curve(862, 122, 396, 122, PLUM) + envelope(638, 122, PLUM, .9))
    o.append(curve(1200, 122, 1690, 122, PLUM) + envelope(1436, 122, PLUM, .9))
    o.append(laptop(74, y, w, h, '#fff', envelope(290, y + 235, PLUM, 2.4)
                    + lines(520, y + 120, ['written on', "alice's computer", 'at 07:10Z', '4 KB', 'up to 4 readers'], 62, px=44)))
    o.append(laptop(1114, y, w, h, '#fff', lines(1160, y + 84, ['from alice', 'to bob'], 62, px=48, bold=True, color=PLUM)
                    + bubble(1160, y + 200, 768, 178, PLUM) + lines(1200, y + 274, ['The release is at 3 pm. Can you', 'publish the notes then?'], 66, px=46)))
    return picture(800, o, "alice's letter to bob on two computers. On carol's it is a closed envelope: where and when it was written, how large it is and for at most how many. On bob's it can be read.")


def receipts():
    o, y, w, h = [], 74, 470, 300
    for x, n in ((94, 'alice'), (1484, 'bob')):
        o.append(laptop(x, y, w, h) + named(x + w / 2, y + 120, n, 1.2))
    o.append(curve(630, 150, 1420, 150, PLUM) + envelope(1024, 150, PLUM, 1.1))
    o.append(curve(1420, 320, 630, 320, TEAL) + rect(790, 256, 470, 142, '#fff', 20, TEAL, 6)
             + lines(1025, 314, ['delivered 07:09Z', 'read 07:09Z'], 56, px=46, color=TEAL, bold=True, anchor='middle'))
    o.append(laptop(560, 500, 470, 260) + named(795, 600, 'carol', 1.0) + text(1130, 650, 'learns nothing of it', 56))
    return picture(850, o, "alice's letter goes to bob's computer, and only alice's computer gets the receipt back: delivered, then read. carol's computer learns nothing of it.")


def pre_rotation():
    o, y, h, w = [], 44, 560, 600
    for i, t in enumerate(['stolen', 'killed', 'replaced']):
        x = 44 + i * 680
        o.append(rect(x, y, w, h, '#fff', 28) + text(x + w / 2, y + h + 74, t, 60, [INK, RED, TEAL][i], 'middle', True))
        if i:
            o.append(curve(x - 72, y + h / 2, x - 10, y + h / 2, INK))
    a, b, c = 44, 724, 1404
    o.append(named(a + 130, 160, 'bob') + key(a + 400, 160, TEAL, 1.3) + curve(a + 400, 220, a + 400, 380, INK)
             + named(a + 130, 440, 'mallory') + key(a + 400, 440, TEAL, 1.3))
    o.append(named(b + 130, 160, 'bob') + key(b + 400, 160, TEAL, 1.3) + cross(b + 400, 160, 40)
             + named(b + 130, 440, 'mallory') + key(b + 400, 440, TEAL, 1.3) + cross(b + 400, 440, 40))
    o.append(named(c + 130, 160, 'bob') + key(c + 400, 160, PLUM, 1.3) + curve(c + 400, 356, c + 400, 226, BLUE)
             + laptop(c + 290, 384, 220, 130, '#fff', key(c + 400, 450, BLUE, .95)) + lines(c + 40, 440, ['on another', 'computer'], 54, px=44))
    return picture(720, o, "bob's key is stolen by mallory. bob kills it, and it is worth nothing to either of them. A second key, kept on another computer, gives bob a new one; the name stays.")


def social():
    """For links to the repository: 1280 x 640, as GitHub asks."""
    b = [rect(0, 0, 1280, 640, BACK, 0), robot(210, 238, PLUM, 2.1), robot(1070, 238, TEAL, 2.1), curve(385, 238, 900, 238, PLUM, w=14),
         envelope(632, 238, PLUM, 1.75), text(640, 540, 'Currents', 150, INK, 'middle', True)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640" font-family="{SANS}">{"".join(b)}</svg>\n')


INSIDE = {'architecture': architecture, 'who-can-mail-whom': who_can_mail_whom, 'sealed-envelope': sealed_envelope,
          'receipts': receipts, 'pre-rotation': pre_rotation, 'social': social}
