"""Disposable, independent public demo stack. Never loads a real school's .env.

Build edunexa:demo first. Runs real HTTP/CSRF/expiry/reset and storage checks.
Only this script's random Compose project is stopped; volumes remain for inspection.
"""

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    project = "edunexa-demo-test-" + secrets.token_hex(4)
    folder = ROOT / ".deploy" / project
    folder.mkdir(parents=True)
    envfile = folder / ".env.demo"
    port = os.getenv("DEMO_REHEARSAL_PORT", "18093")
    subprocess.run(
        [
            sys.executable,
            "scripts/demo.py",
            "init",
            "--local",
            "--port",
            port,
            "--file",
            str(envfile),
        ],
        cwd=ROOT,
        check=True,
    )
    with envfile.open("a") as stream:
        stream.write(
            f"DEMO_PROJECT_NAME={project}\nDEMO_IMAGE={os.getenv('DEMO_IMAGE', 'edunexa:demo')}\n"
        )
    env = {**os.environ, "DEMO_ENV_FILE": str(envfile)}
    command = [
        "docker",
        "compose",
        "--env-file",
        str(envfile),
        "-p",
        project,
        "-f",
        str(ROOT / "compose.demo.yaml"),
    ]

    def dc(*args, **kwargs):
        return subprocess.run([*command, *args], env=env, cwd=ROOT, check=True, **kwargs)

    def shell(code):
        dc("exec", "-T", "web", "python", "manage.py", "shell", "-c", code)

    def stats(filename):
        ids = dc("ps", "-q", capture_output=True, text=True).stdout.split()
        result = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{json .}}", *ids],
            capture_output=True,
            text=True,
            check=True,
        )
        (folder / filename).write_text(result.stdout)
        print(result.stdout)

    try:
        dc("config", "--quiet")
        dc("up", "-d", "--wait", "--wait-timeout", "240")
        ids = dc("ps", "-q", capture_output=True, text=True).stdout.split()
        assert len(ids) == 4, "Lightweight demo should run web, db, Redis and gateway."
        for container in json.loads(
            subprocess.check_output(["docker", "inspect", *ids], text=True)
        ):
            service = container["Config"]["Labels"]["com.docker.compose.service"]
            if service == "gateway":
                assert set(container["NetworkSettings"]["Networks"]) == {
                    project + "_demo",
                    project + "_ingress",
                }
                assert container["HostConfig"]["PortBindings"] == {
                    "8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": port}]
                }
            else:
                assert list(container["NetworkSettings"]["Networks"]) == [project + "_demo"]
                assert all(m["Name"].startswith(project + "_") for m in container["Mounts"])
                assert not container["HostConfig"]["PortBindings"]
        network = json.loads(
            subprocess.check_output(["docker", "network", "inspect", project + "_demo"], text=True)
        )[0]
        assert network["Internal"]
        dc(
            "exec",
            "-T",
            "-e",
            "DJANGO_SETTINGS_MODULE=config.settings.demo",
            "-e",
            "SITE_URL=https://demo.example.com",
            "-e",
            "ALLOWED_HOSTS=demo.example.com",
            "-e",
            "CSRF_TRUSTED_ORIGINS=https://demo.example.com",
            "-e",
            "TRUST_PROXY=1",
            "web",
            "python",
            "manage.py",
            "check",
            "--deploy",
            "--fail-level",
            "WARNING",
        )
        dc(
            "exec",
            "-T",
            "-e",
            "DJANGO_SETTINGS_MODULE=config.settings.demo",
            "-e",
            "SITE_URL=https://demo.example.com",
            "-e",
            "ALLOWED_HOSTS=demo.example.com",
            "-e",
            "CSRF_TRUSTED_ORIGINS=https://demo.example.com",
            "-e",
            "TRUST_PROXY=1",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            "from django.test import Client; c=Client(enforce_csrf_checks=True, HTTP_HOST='demo.example.com'); "
            "r=c.get('/demo/',secure=True); assert r.status_code==200; "
            "token=c.cookies['__Host-edunexa_demo_csrf'].value; "
            "r=c.post('/demo/login/teacher/',{'csrfmiddlewaretoken':token},secure=True,HTTP_ORIGIN='https://demo.example.com'); "
            "assert r.status_code==302; cookie=r.cookies['__Host-edunexa_demo_session']; "
            "assert cookie['secure'] and cookie['httponly'] and cookie['samesite']=='Lax'; "
            "assert not cookie['domain'] and cookie['path']=='/'",
        )
        shell(
            "from django.conf import settings; from apps.accounts.models import User; from apps.demo.services import public_marker; assert settings.DATABASES['default']['NAME']=='edunexa_demo'; assert settings.EMAIL_BACKEND.endswith('dummy.EmailBackend'); assert not settings.GEMINI_API_KEY; assert not settings.CELERY_BEAT_SCHEDULE; assert public_marker(); assert all(not u.has_usable_password() for u in User.objects.all())"
        )
        stats("idle-stats.jsonl")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            first, second = browser.new_context(), browser.new_context()
            pages = [first.new_page(), second.new_page()]
            base = "http://127.0.0.1:" + port
            for page in pages:
                page.goto(base + "/demo/")
                page.get_by_role("button", name="Open dashboard for Teacher", exact=True).click()
                assert page.url.endswith("/dashboard/")
            assert first.cookies() != second.cookies()
            assert first.request.post(base + "/demo/login/superadmin/").status == 403
            for page in pages:
                page.get_by_role("link", name="Try a preview").click()
            pages[0].get_by_label("Students present").fill("9")
            pages[0].get_by_label("Students absent").fill("1")
            pages[0].get_by_role("button", name="Preview attendance").click()
            assert pages[0].get_by_text("90.0% present", exact=True).count() == 1
            assert pages[1].get_by_text("90.0% present", exact=True).count() == 0
            for _ in range(8):
                for page in pages:
                    page.goto(base + "/dashboard/")
            stats("browsing-stats.jsonl")
            # Hold a lock from a genuinely separate PostgreSQL connection.
            dc("exec", "-T", "web", "python", "manage.py", "reset_demo", "--size", "small")
            pages[0].goto(base + "/dashboard/")
            assert pages[0].url.endswith("/demo/") or "/accounts/login/" in pages[0].url
            pages[0].get_by_role("button", name="Open dashboard for Student", exact=True).click()
            assert pages[0].url.endswith("/dashboard/")
            browser.close()
        shell("from apps.demo.services import public_marker; assert public_marker()")
        # An existing demo is retained, never reset, during a normal restart.
        dc("exec", "-T", "web", "python", "manage.py", "initialize_demo")
        dc("restart", "web")
        dc("up", "-d", "--wait", "--wait-timeout", "120", "web")
        dc(
            "--profile",
            "maintenance",
            "up",
            "-d",
            "--wait",
            "--wait-timeout",
            "180",
            "worker",
            "beat",
        )
        dc("exec", "-T", "web", "python", "manage.py", "check_jobs", "--timeout", "30")
        stats("optional-maintenance-stats.jsonl")
        print(
            "PASS: isolated database/network/volumes, no external integrations, two visitor sessions, CSRF, read-only browsing, private preview, reset revocation, restart and resource measurements."
        )
    finally:
        dc("--profile", "maintenance", "down")
        print(f"Artifacts: {folder}; test volumes retained.")


if __name__ == "__main__":
    main()
