"""Dedicated HTTPS public demo. Never select this for a real school's deployment."""

from config.demo import configure

from .prod import *  # noqa: F403

configure(globals())
