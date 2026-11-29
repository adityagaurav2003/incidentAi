"""Real browser demo lifecycle. Uses installed Edge; no browser download needed."""
import io
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright


def verify_browser():
    base = os.environ.get('BASE_URL', 'http://127.0.0.1:8010')
    artifacts = Path('artifacts')
    artifacts.mkdir(exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base, wait_until='networkidle')
        assert page.request.get(base + '/api/v1/config').json()['demo_mode'], 'Run browser smoke checks in demo mode only'
        expect(page.locator('#workspace')).to_be_visible()
        assert page.locator('#auth-form, #logout').count() == 0
        page.screenshot(path=str(artifacts / 'workspace-desktop.png'), full_page=True)
        incident_title = 'Orders API timeouts ' + secrets.token_hex(4)
        image = Image.new('RGB', (1200, 140), 'white')
        ImageDraw.Draw(image).text((30, 40), 'ERROR connection timeout', font=ImageFont.load_default(size=40), fill='black')
        output = io.BytesIO()
        image.save(output, format='PNG')
        page.locator('#screenshot').set_input_files({'name': 'synthetic.png', 'mimeType': 'image/png', 'buffer': output.getvalue()})
        expect(page.locator('#logs')).to_have_value(__import__('re').compile('.*connection timeout.*'))
        page.locator('[name=title]').fill(incident_title)
        page.locator('[name=service]').fill('orders-api')
        page.locator('textarea[name=description]').fill('Synthetic browser verification with local OCR')
        page.locator('#logs').fill(page.locator('#logs').input_value() + '\n<img src=x onerror=alert(1)>')
        page.get_by_role('button', name='Save incident', exact=True).click()
        expect(page.locator('#incident-detail')).to_be_visible()
        assert page.locator('#incident-logs img').count() == 0
        page.locator('#investigate').click()
        expect(page.locator('#investigation-status')).to_have_text('Awaiting review', timeout=30000)
        expect(page.locator('#report-content')).to_contain_text('PRECOMPUTED DEMO REPORT')
        page.locator('#review-notes').fill('Check connection metrics before deciding.')
        page.locator('[data-review=request_revision]').click()
        expect(page.locator('#investigation-history')).to_contain_text('revision 1', timeout=30000)
        expect(page.locator('#investigation-status')).to_have_text('Awaiting review', timeout=30000)
        page.locator('[data-review=approve]').click()
        expect(page.locator('#investigation-status')).to_have_text('Approved', timeout=30000)
        page.evaluate('window.scrollTo(0, 0)')
        page.screenshot(path=str(artifacts / 'report-desktop.png'), full_page=True)
        page.set_viewport_size({'width': 390, 'height': 844})
        page.screenshot(path=str(artifacts / 'report-mobile.png'), full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile horizontal overflow'
        page.set_viewport_size({'width': 1440, 'height': 1000})
        page.locator('#new-incident').click()
        page.locator('[name=title]').fill('Synthetic rate limit')
        page.locator('[name=service]').fill('payments-api')
        page.locator('#logs').fill('HTTP 429 Too Many Requests')
        page.get_by_role('button', name='Save incident', exact=True).click()
        expect(page.locator('#incident-detail')).to_be_visible()
        page.locator('#investigate').click()
        expect(page.locator('#investigation-status')).to_have_text('Awaiting review', timeout=30000)
        page.locator('[data-review=reject]').click()
        expect(page.locator('#investigation-status')).to_have_text('Rejected', timeout=30000)
        page.locator('.incident-item', has_text=incident_title).click()
        expect(page.locator('#investigation-status')).to_have_text('Approved')
        page.reload(wait_until='networkidle')
        expect(page.locator('#workspace')).to_be_visible()
        expect(page.locator('#incidents')).to_contain_text(incident_title)
        assert errors == [], errors
        browser.close()
    print('Browser verification passed: direct workspace without login, OCR preview, safe text rendering, investigation, revision, approval, rejection, persistent history after reload, mobile layout; no JavaScript errors.')


if __name__ == '__main__':
    verify_browser()
