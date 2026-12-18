import os
from io import StringIO
from pathlib import Path

from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings

from apps.demo.services import DEMO_LOGINS
from apps.demo.tests.test_public_demo import INSTANCE
from e2e.browser.test_browser import BrowserTestCase, expect


class SchoolLandingBrowserTests(BrowserTestCase):
    def test_public_home_and_existing_school_login(self):
        self.context = self.browser.new_context(viewport={"width": 1440, "height": 1000})
        page = self.context.new_page()
        page.goto(self.live_server_url)
        expect(page.get_by_role("link", name="Sign In", exact=True).first).to_be_visible()
        directory = Path(os.getenv("EDUNEXA_SCREENSHOT_DIR", ".deploy/public-showcase/screenshots"))
        directory.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(directory / "landing-school-desktop.png"), full_page=True)
        page.get_by_role("link", name="Sign In", exact=True).first.click()
        expect(page.get_by_role("link", name="Back to Home", exact=False)).to_be_visible()
        expect(page.get_by_role("link", name="Explore Live Demo", exact=False)).to_be_visible()


@override_settings(
    PUBLIC_DEMO_ENABLED=True, DEMO_MODE=True, DEMO_INSTANCE_ID=INSTANCE, DEMO_SIZE="small"
)
class PublicShowcaseBrowserTests(BrowserTestCase):
    def setUp(self):
        self.problems = []
        self.context = None
        cache.clear()
        call_command("initialize_demo", stdout=StringIO())

    def open_public(self, width=1440):
        self.context = self.browser.new_context(viewport={"width": width, "height": 1000})
        page = self.context.new_page()
        page.on("pageerror", lambda error: self.problems.append(str(error)))
        page.on("console", lambda msg: msg.type == "error" and self.problems.append(msg.text))
        page.goto(self.live_server_url)
        return page

    def screenshot(self, page, name):
        directory = Path(os.getenv("EDUNEXA_SCREENSHOT_DIR", ".deploy/public-showcase/screenshots"))
        directory.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(directory / (name + ".png")), full_page=True)

    def test_seven_dashboards_and_role_switching(self):
        page = self.open_public()
        self.screenshot(page, "landing-desktop")
        page.get_by_role("link", name="Explore Live Demo", exact=True).first.click()
        self.screenshot(page, "demo-roles")
        for role, (label, _) in DEMO_LOGINS.items():
            page.get_by_role("button", name=f"Open dashboard for {label}", exact=True).click()
            expect(page.get_by_text(f"Demo Mode · {label}", exact=True)).to_be_visible()
            self.screenshot(page, "dashboard-" + role)
            page.get_by_role("link", name="Switch Demo Role").click()
        page.get_by_role("button", name="Open dashboard for Teacher", exact=True).click()
        page.get_by_role("link", name="Try a preview").click()
        page.get_by_label("Students present").fill("9")
        page.get_by_label("Students absent").fill("1")
        page.get_by_role("button", name="Preview attendance").click()
        expect(page.get_by_text("90.0% present", exact=True)).to_be_visible()
        page.get_by_role("button", name="Exit Demo", exact=True).click()
        expect(page.get_by_role("heading", level=1)).to_contain_text("A clearer view.")

    def test_responsive_layout_theme_and_keyboard(self):
        page = self.open_public(width=390)
        page.keyboard.press("Tab")
        expect(page.get_by_role("link", name="Skip to content")).to_be_focused()
        page.keyboard.press("Enter")
        for width in (390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            )
        page.set_viewport_size({"width": 390, "height": 844})
        self.screenshot(page, "landing-mobile")
        page.get_by_role("button", name="Dark mode", exact=True).click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        self.screenshot(page, "landing-dark")
        page.get_by_role("link", name="Explore Live Demo", exact=True).first.click()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        page.get_by_role("button", name="Open dashboard for Teacher", exact=True).focus()
        page.keyboard.press("Enter")
        expect(page.get_by_text("Demo Mode · Teacher", exact=True)).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
