import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "env.py"
spec = importlib.util.spec_from_file_location("deployment_env", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_init_preserves_existing_bytes(tmp_path):
    path = tmp_path / ".env"
    command = [sys.executable, str(SCRIPT), "init", str(path), "--demo"]
    subprocess.run(command, check=True, capture_output=True)
    original = path.read_bytes()
    result = subprocess.run(command, capture_output=True)
    assert result.returncode != 0
    assert path.read_bytes() == original
    module.validate(module.read_env(path))


@pytest.mark.parametrize("content", ["A=$(touch pwned)", "A=1\nA=2", "source bad.sh", "a=1"])
def test_rejects_shell_code_and_duplicates(tmp_path, content):
    path = tmp_path / ".env"
    path.write_text(content)
    with pytest.raises(ValueError):
        module.read_env(path)


def test_missing_secrets_fail_without_values_in_error():
    with pytest.raises(ValueError, match="DJANGO_SECRET_KEY"):
        module.validate({})


def test_shared_small_is_fresh_production_and_preserves_credentials_on_retry(tmp_path):
    path = tmp_path / ".env"
    command = [sys.executable, str(SCRIPT), "init", str(path), "--profile", "shared-small"]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    values = module.read_env(path)
    assert values["DEMO_MODE"] == "0"
    assert values["COMPOSE_PROJECT_NAME"] == "edunexa"
    assert values["PORT"] == "8002"
    for key, value in module.SHARED_SMALL.items():
        assert values[key] == value
    for key in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD"):
        assert values[key] not in result.stdout + result.stderr
    with pytest.raises(ValueError, match="EMAIL_HOST"):
        module.validate(values)
    module.validate(values | {"EMAIL_HOST": "smtp.example.invalid"})
    original = path.read_bytes()
    retry = subprocess.run(command, capture_output=True, text=True)
    assert retry.returncode != 0
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("WEB_CONCURRENCY", "0"),
        ("WEB_THREADS", "-1"),
        ("WORKER_CONCURRENCY", "auto"),
        ("POSTGRES_MAX_CONNECTIONS", "0"),
        ("POSTGRES_SHARED_BUFFERS", "64MB -c log_statement=all"),
        ("POSTGRES_WORK_MEM", "0MB"),
        ("POSTGRES_MAINTENANCE_WORK_MEM", "invalid"),
    ],
)
def test_rejects_invalid_resource_settings(tmp_path, key, value):
    path = tmp_path / ".env"
    subprocess.run(
        [sys.executable, str(SCRIPT), "init", str(path), "--demo"],
        check=True,
        capture_output=True,
    )
    with pytest.raises(ValueError, match=key):
        module.validate(module.read_env(path) | {key: value})
