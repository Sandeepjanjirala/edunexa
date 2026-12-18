"""Generate a separate demo configuration without touching the school environment."""

import argparse
import secrets
import uuid
from pathlib import Path
from urllib.parse import urlparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init"])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local", action="store_true")
    mode.add_argument("--domain")
    parser.add_argument("--file", type=Path, default=Path(".env.demo"))
    parser.add_argument("--port", type=int, default=8003)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a port between 1024 and 65535.")
    if args.domain:
        parsed = urlparse("https://" + args.domain)
        if parsed.hostname != args.domain or not all(c.isalnum() or c in ".-" for c in args.domain):
            parser.error("Use a DNS hostname only, such as demo.example.com.")
    host = "127.0.0.1" if args.local else args.domain
    origin = f"http://{host}:{args.port}" if args.local else f"https://{host}"
    values = {
        "PUBLIC_DEMO_ENABLED": "1",
        "DEMO_MODE": "1",
        "DEMO_INSTANCE_ID": str(uuid.uuid4()),
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(60),
        "DEMO_POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "DEMO_SETTINGS_MODULE": "config.settings.demo_local"
        if args.local
        else "config.settings.demo",
        "DEMO_PROJECT_NAME": "edunexa-demo",
        "DEMO_PORT": str(args.port),
        "SITE_URL": origin,
        "ALLOWED_HOSTS": "localhost,127.0.0.1" if args.local else host,
        "CSRF_TRUSTED_ORIGINS": origin,
        "TRUST_PROXY": "0" if args.local else "1",
        "DEMO_SIZE": "small",
        "DEMO_SESSION_SECONDS": "1800",
        "DEMO_RESET_HOURS": "0",
        "EMAIL_HOST": "",
        "EMAIL_HOST_USER": "",
        "EMAIL_HOST_PASSWORD": "",
        "GEMINI_API_KEY": "",
        "RAZORPAY_KEY_ID": "",
        "RAZORPAY_KEY_SECRET": "",
        "RAZORPAY_WEBHOOK_SECRET": "",
    }
    try:
        with args.file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write("# Separate public-demo configuration. Never reuse school credentials.\n")
            stream.writelines(f"{key}={value}\n" for key, value in values.items())
        args.file.chmod(0o600)
    except FileExistsError:
        parser.error(f"{args.file} already exists; keeping it unchanged.")
    print(f"Created {args.file}. Secrets were not printed. Demo URL: {origin}")


if __name__ == "__main__":
    main()
