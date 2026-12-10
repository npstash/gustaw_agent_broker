"""The secrets of the broker: the credentials section of local.yaml and the credential store of maya-auth.

The system names are invented. The fake store of maya-auth stands for the credential daemon and the vault.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from maya_auth import CredentialStore, CredentialStoreFactory, FakeSecret, SecretNotFoundError

from gustaw_agent_broker_service import app, settings
from gustaw_agent_broker_service import config as cfg
from gustaw_agent_broker_service.settings import Credentials, SecretName, SecretRef

VAULT = "vault-example"
SOCKET = "/run/example/maya-auth-vaultkeeper-daemon.sock"
LOCAL = f"""\
credentials:
  vault: {VAULT}
  socket: {SOCKET}
  secrets:
    tls_private_key: {{entry: "Example TLS 01"}}
    api_username: {{entry: "Example API 01"}}
    api_password: {{entry: "Example API 01"}}
    opencode_password: {{entry: "Example OpenCode 01"}}
docker:
  hostops: /run/example/hostops.sock
"""
OPENCODE_ENABLED = "agents:\n  opencode:\n    enabled: true\n"
FAKE_SECRETS = [
    FakeSecret(vault=VAULT, system="Example TLS 01", key="private_key", value="key-from-store"),
    FakeSecret(vault=VAULT, system="Example API 01", key="username", value="user-from-store"),
    FakeSecret(vault=VAULT, system="Example API 01", key="password", value="password-from-store"),
    FakeSecret(vault=VAULT, system="Example OpenCode 01", key="password", value="opencode-from-store"),
]


def write_local(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "local.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def credentials_of(tmp_path: Path, text: str) -> Credentials:
    return settings.from_config(settings.load(local_path=write_local(tmp_path, text))).credentials


class FakeDefault:
    """Stands for CredentialStoreFactory.default: records the socket and gives a fake store."""

    def __init__(self, secrets: list[FakeSecret]) -> None:
        self.secrets = secrets
        self.sockets: list[str | None] = []

    def __call__(self, socket: str | None = None) -> CredentialStore:
        self.sockets.append(socket)
        return CredentialStoreFactory.fake(secrets=self.secrets)


@pytest.fixture
def fake_default(monkeypatch: pytest.MonkeyPatch) -> FakeDefault:
    fake = FakeDefault(list(FAKE_SECRETS))
    monkeypatch.setattr(CredentialStoreFactory, "default", fake)
    return fake


def test_local_file_gives_the_vault_entries_and_the_sockets(tmp_path: Path) -> None:
    conf = settings.load(local_path=write_local(tmp_path, LOCAL))
    assert conf.unknown_keys == []
    values = settings.from_config(conf)
    assert values.hostops_socket == "/run/example/hostops.sock"
    assert values.credentials == Credentials(vault=VAULT, socket=SOCKET, secrets={
        SecretName.TLS_PRIVATE_KEY: SecretRef("Example TLS 01", "private_key", "GUSTAW_AGENT_BROKER_TLS_PRIVATE_KEY"),
        SecretName.API_USERNAME: SecretRef("Example API 01", "username", "GUSTAW_AGENT_BROKER_API_USERNAME"),
        SecretName.API_PASSWORD: SecretRef("Example API 01", "password", "GUSTAW_AGENT_BROKER_API_PASSWORD"),
    })


@pytest.mark.parametrize("key", ["docker.hostops", "credentials.socket"])
def test_sockets_must_be_absolute_paths(tmp_path: Path, key: str) -> None:
    section, name = key.split(".")
    with pytest.raises(cfg.ConfigError, match="absolute socket path"):
        settings.load(local_path=write_local(tmp_path, f"{section}:\n  {name}: relative.sock\n"))


def test_opencode_password_is_a_start_secret_only_when_opencode_is_enabled(tmp_path: Path) -> None:
    assert SecretName.OPENCODE_PASSWORD not in credentials_of(tmp_path, LOCAL).secrets
    creds = credentials_of(tmp_path, LOCAL + OPENCODE_ENABLED)
    assert creds.secrets[SecretName.OPENCODE_PASSWORD].entry == "Example OpenCode 01"


def test_vault_without_the_entry_of_a_secret_fails(tmp_path: Path) -> None:
    text = LOCAL.replace('    api_username: {entry: "Example API 01"}\n', "")
    with pytest.raises(cfg.ConfigError, match="api_username.entry"):
        credentials_of(tmp_path, text)


def test_broker_preloads_its_secrets_from_the_store(tmp_path: Path, fake_default: FakeDefault) -> None:
    creds = credentials_of(tmp_path, LOCAL)
    store = app.open_store(creds)
    assert fake_default.sockets == [SOCKET]
    fake_default.secrets.clear()          # each later read gives the preloaded value
    assert app.read_secret(store, creds, SecretName.TLS_PRIVATE_KEY) == "key-from-store"
    assert app.read_secret(store, creds, SecretName.API_PASSWORD) == "password-from-store"


def test_opencode_password_comes_from_the_store_when_opencode_is_enabled(
        tmp_path: Path, fake_default: FakeDefault) -> None:
    creds = credentials_of(tmp_path, LOCAL + OPENCODE_ENABLED)
    store = app.open_store(creds)
    assert app.read_secret(store, creds, SecretName.OPENCODE_PASSWORD) == "opencode-from-store"


def test_start_fails_when_the_store_has_no_secret(tmp_path: Path, fake_default: FakeDefault) -> None:
    fake_default.secrets[:] = [s for s in FAKE_SECRETS if s.key != "username"]
    with pytest.raises(SecretNotFoundError):
        app.open_store(credentials_of(tmp_path, LOCAL))


def test_without_a_vault_the_secrets_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTH_TRANSPORT_SOCKET", raising=False)
    monkeypatch.setenv("GUSTAW_AGENT_BROKER_TLS_PRIVATE_KEY", "key-from-env")
    monkeypatch.setenv("GUSTAW_AGENT_BROKER_API_USERNAME", "user-from-env")
    monkeypatch.setenv("GUSTAW_AGENT_BROKER_API_PASSWORD", "password-from-env")
    creds = settings.from_config(settings.load(local_path=None)).credentials
    assert creds.vault == "" and set(creds.secrets) == set(settings.START_SECRETS)
    store = app.open_store(creds)
    assert app.read_secret(store, creds, SecretName.API_USERNAME) == "user-from-env"
    # The preload removes the variables: the child processes do not get the secrets.
    assert "GUSTAW_AGENT_BROKER_API_USERNAME" not in os.environ
