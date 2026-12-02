import pytest
from pydantic import ValidationError

from app import cli
from app.config import Settings
from insurance_common.auth import DEFAULT_DEV_SECRET
from tests.support import TEST_ITERATIONS

pytestmark = pytest.mark.unit

STRONG = "x" * 40


def test_cs_tc_30_prod_refuses_default_jwt_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(env="prod", jwt_secret=DEFAULT_DEV_SECRET)


def test_prod_refuses_short_secret_and_low_iterations():
    with pytest.raises(ValidationError):
        Settings(env="prod", jwt_secret="short")
    with pytest.raises(ValidationError, match="ITERATIONS"):
        Settings(env="prod", jwt_secret=STRONG, password_hash_iterations=1000)


def test_prod_accepts_strong_config():
    assert Settings(env="prod", jwt_secret=STRONG).env == "prod"


@pytest.fixture
def cli_settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'cli.db'}", password_hash_iterations=TEST_ITERATIONS
    )


def test_cs_tc_29_cli_creates_staff(cli_settings, monkeypatch, capsys):
    monkeypatch.setenv("STAFF_PASSWORD", "Adjuster123")
    argv = ["create-staff", "--email", "adj@insurer.in", "--full-name", "Ada", "--role", "ADJUSTER"]
    assert cli.main(argv, settings=cli_settings) == 0
    assert "created ADJUSTER account" in capsys.readouterr().out
    # second run hits the uniqueness rule
    assert cli.main(argv, settings=cli_settings) == 1
    assert "EMAIL_ALREADY_REGISTERED" in capsys.readouterr().err


def test_cli_requires_password_env(cli_settings, monkeypatch):
    monkeypatch.delenv("STAFF_PASSWORD", raising=False)
    argv = ["create-staff", "--email", "a@b.in", "--full-name", "A", "--role", "ADMIN"]
    assert cli.main(argv, settings=cli_settings) == 2
