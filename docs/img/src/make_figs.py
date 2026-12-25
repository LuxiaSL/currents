"""Figures for the README and docs (docs/img/*.svg, *.png, docs/ui.png). One idea per figure. What Currents does is in
scenes.py, the inside in inside.py.

    python3 docs/img/src/make_figs.py            # writes the SVGs (the moving ones and the inside)
    python3 docs/img/src/make_figs.py --png      # also renders PNGs (needs playwright + a Chrome/Chromium)

--only NAME makes one figure, --out FOLDER writes somewhere else.
"""
import pathlib

import inside
import scenes

OUT = pathlib.Path(__file__).resolve().parent.parent

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--png', action='store_true')
    ap.add_argument('--chrome', help='the browser to render with (default: the Chromium of playwright)')
    ap.add_argument('--only')
    ap.add_argument('--out', type=pathlib.Path, default=OUT)
    a = ap.parse_args()
    both = {**scenes.SCENES, **inside.INSIDE}
    names = [a.only] if a.only else list(both)
    made = {n: both[n]() for n in names}
    for name in names:
        if name in scenes.MOVING or (name in inside.INSIDE and name != 'social'):
            (a.out / f'{name}.svg').write_text(made[name])
            print(a.out / f'{name}.svg')
    if a.png:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(**({'executable_path': a.chrome} if a.chrome else {'channel': 'chromium'}), headless=True)
            for name in names:
                w, h = (int(made[name].split(f' {k}="')[1].split('"')[0]) for k in ('width', 'height'))
                pg = b.new_page(viewport={'width': w, 'height': h}, device_scale_factor=1, reduced_motion='reduce')
                pg.set_content(f'<body style="margin:0;background:transparent"><style>svg{{display:block}}</style>{made[name]}')
                pg.wait_for_timeout(500)
                png = OUT.parent / 'ui.png' if name == 'view' and a.out == OUT else a.out / f'{name}.png'
                pg.screenshot(path=str(png), omit_background=True)
                pg.close()
                print(png)
            b.close()
