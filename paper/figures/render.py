"""Graphical abstract for JSS: renders ga.html (HTML/CSS, no image generation) with Playwright/Chromium
to graphical_abstract.png (2656 x 1062 px) and .pdf. Run from this folder: python render.py"""
from playwright.sync_api import sync_playwright
import pathlib
p=pathlib.Path('ga.html').resolve().as_uri()
with sync_playwright() as pw:
    b=pw.chromium.launch(); pg=b.new_page(viewport={'width':1328,'height':531},device_scale_factor=2)
    pg.goto(p); pg.wait_for_timeout(300)
    print('overflow', pg.evaluate("[document.body.scrollWidth, document.body.scrollHeight]"))
    pg.screenshot(path='graphical_abstract.png')
    pg.pdf(path='graphical_abstract.pdf', width='1328px', height='531px', print_background=True, page_ranges='1')
    b.close()
