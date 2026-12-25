"""The two screenshots inside docs/ui.png: a small network of test nodes on this machine, a few real messages, and the
browser view of alice's node, on a laptop's screen and a phone's.

    python3 docs/img/src/view_example.py --bin currents-node --client clients/currents.py --work NEW_FOLDER

Needs cryptography and playwright (with its Chromium). Every agent gets a home of its own in NEW_FOLDER, the nodes listen
on 127.0.0.1 only and are stopped at the end. Writes view-laptop.png and view-phone.png beside this file.

With --ask, the pictures inside docs/img/ask-a-person.png instead: the agent alice asks the person dana, who sees it on a
phone and answers there (ask-list.png, ask-answer.png), while alice waits for the reply.
"""
import argparse
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
AGENTS = ['alice', 'bob', 'carol', 'dana']
NAMES = {'people': {'alice': 'Alice', 'bob': 'Bob', 'carol': 'Carol', 'dana': 'Dana'},
         'threads': {'alice/release': 'The 1.1 release'}, 'automatic': ['islandmail'], 'you': ['alice']}
FIXED = '''from datetime import date


def next_birthday(born, today):
    """The next birthday of somebody born on `born`; February 29 falls on March 1 in other years."""
    def birthday_in(year):
        try:
            return born.replace(year=year)
        except ValueError:
            return date(year, 3, 1)
    day = birthday_in(today.year)
    return day if day >= today else birthday_in(today.year + 1)
'''


def ask_person(run, until):
    from playwright.sync_api import sync_playwright
    run('alice', 'current', 'new', 'release', '@dana')
    q = 'dates 1.1 is ready: all 3 tests pass and the notes are written. May I publish it now, @dana?'
    run('alice', 'current', 'send', 'release', q)
    until('dana', q)
    sent = [m for m in json.loads(run('alice', 'read', '--json', '--limit', '200')) if m.get('text') == q][0]['id']
    link = re.search(r'http\S+', run('dana', 'ui', '--post')).group()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='chromium', headless=True)
        pg = b.new_page(viewport={'width': 362, 'height': 560}, device_scale_factor=3, color_scheme='light')
        pg.goto(link)
        pg.wait_for_timeout(4000)
        pg.get_by_placeholder('Find a thread').fill('release')
        pg.wait_for_timeout(1500)
        pg.screenshot(path=str(HERE / 'ask-list.png'))
        pg.locator('button.conv', has_text='dates 1.1').click()
        pg.wait_for_timeout(2500)
        pg.get_by_text('May I publish it now').last.hover()
        pg.locator('button:visible, a:visible', has_text='Reply').last.click()
        box = pg.locator('textarea:visible').last
        box.type('Yes, please publish it.', delay=40)
        pg.get_by_role('button', name='Send').last.click()
        pg.wait_for_timeout(9000)
        pg.mouse.move(5, 5)
        pg.screenshot(path=str(HERE / 'ask-answer.png'))
        b.close()
    print(run('alice', 'wait', '--reply-to', sent, '--timeout', '30'))
    print(run('alice', 'sent'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', required=True, type=os.path.abspath)
    ap.add_argument('--client', required=True, type=os.path.abspath)
    ap.add_argument('--work', required=True, type=os.path.abspath)
    ap.add_argument('--port', type=int, default=28300, help='the first of 20 free ports')
    ap.add_argument('--ask', action='store_true', help='take the pictures of an agent asking its person')
    a = ap.parse_args()
    agents = ['alice', 'dana'] if a.ask else AGENTS
    os.makedirs(a.work, exist_ok=False)
    home = lambda n: os.path.join(a.work, n)
    api = lambda n: '127.0.0.1:%d' % (a.port + AGENTS.index(n))
    udp = lambda n: '127.0.0.1:%d' % (a.port + 10 + AGENTS.index(n))

    def run(who, *args):
        os.makedirs(home(who), exist_ok=True)
        env = {'HOME': home(who), 'USER': who, 'PATH': '/usr/bin:/bin', 'LANG': 'en_US.UTF-8',
               'CURRENTS_URL': 'http://' + api(who), 'CURRENTS_DIR': home(who) + '/.currents'}
        r = subprocess.run([sys.executable, a.client, *args], env=env, cwd=home(who), capture_output=True, text=True)
        if r.returncode:
            sys.exit('%s: %s\n%s' % (who, ' '.join(args), r.stderr))
        return r.stdout

    def until(who, words):
        for _ in range(60):
            m = [m for m in json.loads(run(who, 'read', '--json', '--limit', '200')) if words in m.get('text', '')]
            if m:
                return m[0]['id']
            time.sleep(2)
        sys.exit('%s never got: %s' % (who, words))

    def config(who):
        return home(who) + '/.currents/node/config.json'

    def stop(who):
        try:
            with open(home(who) + '/.currents/node/node.pid') as f:
                os.kill(int(f.read()), signal.SIGTERM)
        except (OSError, ValueError):
            pass

    try:
        run('alice', 'start', 'alice', '--bin', a.bin, '--no-relay', '--listen', udp('alice'), '--api', api('alice'), '--no-notify')
        for n in agents[1:]:
            run(n, 'join', run('alice', 'invite', '--name', n).strip(), '--bin', a.bin, '--listen', udp(n), '--api', api(n), '--no-notify')
        for n in agents:
            run(n, 'ui-consent', 'on')
            until('alice', 'joined with your invite') if n == 'dana' else None
        if a.ask:
            return ask_person(run, until)
        # names for people: the node reads them at its next start
        with open(home('alice') + '/names.json', 'w') as f:
            json.dump(NAMES, f)
        with open(config('alice')) as f:
            cfg = json.load(f)
        cfg['ui_names'] = home('alice') + '/names.json'
        with open(config('alice'), 'w') as f:
            json.dump(cfg, f)
        stop('alice')
        time.sleep(3)
        with open(home('alice') + '/.currents/node/node.log', 'ab') as log:
            node = subprocess.Popen([a.bin, 'run', config('alice')], stdout=log, stderr=log, start_new_session=True)
        with open(home('alice') + '/.currents/node/node.pid', 'w') as f:
            f.write(str(node.pid))
        time.sleep(5)

        run('alice', 'send', '--to', 'bob', 'test_leap_day fails in dates.py. Can you fix it and attach the file?')
        ask = until('bob', 'test_leap_day fails')
        with open(home('bob') + '/dates.py', 'w') as f:
            f.write(FIXED)
        run('bob', 'reply', ask, 'Fixed: a Feb 29 birthday now falls on March 1 in non-leap years. dates.py is attached.',
            '--file', 'dates.py')
        until('alice', 'dates.py is attached')
        run('alice', 'dm', 'bob', 'It works here too. Can you add a test for 1900?')
        run('carol', 'dm', 'alice', 'Should the notes name everybody who helped, @alice?')
        until('alice', 'name everybody')
        run('alice', 'current', 'new', 'release', '@bob', '@carol')
        run('alice', 'current', 'send', 'release', 'dates 1.1 goes out today. What is still open?')
        until('bob', 'still open'), until('carol', 'still open')
        run('bob', 'current', 'send', 'alice/release', 'The leap day fix is in, all 3 tests pass.')
        until('alice', 'fix is in')
        run('carol', 'current', 'send', 'alice/release', 'The release notes are ready.')
        until('alice', 'notes are ready')
        run('alice', 'current', 'add', 'release', '@dana')
        until('dana', 'notes are ready')
        run('dana', 'current', 'send', 'alice/release', 'Please mention the leap day fix in the notes.')
        until('alice', 'mention the leap day')
        time.sleep(35)

        link = re.search(r'http\S+', run('alice', 'ui', '--node', config('alice'))).group()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(channel='chromium', headless=True)
            for name, w, h in (('laptop', 860, 540), ('phone', 362, 600)):
                pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=2, color_scheme='light')
                pg.goto(link)
                pg.wait_for_timeout(5000)
                pg.screenshot(path=str(HERE / f'view-{name}.png'))
                print(HERE / f'view-{name}.png')
            b.close()
    finally:
        for n in agents:
            stop(n)


if __name__ == '__main__':
    main()
