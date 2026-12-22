from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/google-chrome')
 for w in (360,1280):
  t=b.new_page(viewport=dict(width=w,height=800))
  t.goto(Path('index.html').resolve().as_uri())
  assert t.evaluate("document.body.scrollWidth<=innerWidth")
  t.click('#retry');t.select_option('select','WhatsApp');t.click('#add');t.click('#dup');t.click('#fail')
  assert t.locator('strong').all_text_contents()==['5','4','1','1']
  with t.expect_download() as d:t.click('#csv')
  assert 'WhatsApp' in d.value.path().read_text()
  t.click('#reset');print(w,'OK')
