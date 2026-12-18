"""Dedicated loopback public demo for Windows/Docker rehearsal only."""

from config.demo import configure

from .dev import *  # noqa: F403

configure(globals(), local=True)
