"""Run via uv run --no-project --with playwright python tests/check_browser.py."""
import os
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright


def check():
    python = Path(".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    server = subprocess.Popen([str(python), "tests/test_web.py"], env=dict(os.environ, PYTHONPATH="src"),
                              stdout=subprocess.PIPE, text=True)
    try:
        port = int(server.stdout.readline())
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(channel="chrome", headless=True)
            for width in (375, 1280):
                page = browser.new_page(viewport={"width": width, "height": 840})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_default_timeout(8000)
                page.goto(f"http://127.0.0.1:{port}")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.check("[name=consent]")
                page.check("[name=voice]")
                page.evaluate("window.SpeechRecognition = window.webkitSpeechRecognition = undefined")
                page.click("#preferences button")
                page.click("#mic")
                page.locator("#status", has_text="unavailable").wait_for()
                page.reload()
                page.wait_for_selector("#mic")
                page.evaluate("""() => {
                  window.SpeechRecognition = class {
                    start() { window.micStub = this; }
                    stop() { this.onend(); }
                    abort() { this.onend(); }
                  };
                }""")
                page.click("#mic")
                page.evaluate("micStub.onerror({error:'not-allowed'}); micStub.onend()")
                page.locator("#status", has_text="microphone access").wait_for()
                page.click("#mic")
                page.evaluate("micStub.onend()")
                assert not page.input_value("#answer")
                page.click("#mic")
                page.evaluate("""() => {
                  const result = [{transcript:"A misheard word"}];
                  result.isFinal = true;
                  micStub.onresult({resultIndex:0,results:[result]});
                }""")
                page.click("#mic")
                assert page.input_value("#answer") == "A misheard word"
                page.fill("#answer", "A corrected example.")
                page.route("**/answer", lambda route: route.abort(), times=1)
                page.get_by_text("Send answer", exact=False).click()
                page.locator("#status", has_text="Connection lost").wait_for()
                assert page.input_value("#answer") == "A corrected example."
                for index in range(8):
                    if index:
                        page.fill("#answer", "A sample response to the question.")
                    page.get_by_text("Send answer", exact=False).click()
                    page.locator("#reply button:enabled").first.wait_for(state="attached")
                page.wait_for_selector("#card article")
                assert page.locator("#card article meter").count() == 6
                assert page.pdf(format="A4").startswith(b"%PDF-")
                with page.expect_download() as download:
                    page.click("#download")
                assert download.value.suggested_filename.endswith(".json")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                with page.expect_response("**/delete") as deletion:
                    page.once("dialog", lambda dialog: dialog.accept())
                    page.click("#delete")
                assert deletion.value.ok
                page.wait_for_selector("#preferences")
                assert not errors, errors
                print(f"Browser journey passed at {width}px")
                page.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    check()
