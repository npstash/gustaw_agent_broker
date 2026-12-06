"""update.sh and prepare.sh: the logic of the host scripts, in a temporary git repository.

A fake ``docker`` records each call. No test calls the real Docker engine. The tests that run the
script without ``--dry-run`` use a local bare repository as origin and a fake ``docker``. HOME and the
XDG configuration folder are temporary folders.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from ruamel.yaml import YAML

PROJECT = Path(__file__).resolve().parents[3]
LOOKUP = Path("components/client/src/gustaw_agent_broker_client/dependencies.py")
SCRIPTS = ("update.sh", "prepare.sh", "compose.yaml", "compose.docker-socket.yaml", "components/broker_service/Dockerfile")
DEPENDENCIES = """[maya-agent-kit]
../maya
./maya

[vault-gustaw_agent_broker]
../vault-gustaw_agent_broker
./vault-gustaw_agent_broker
"""
# A fake docker. It records its arguments in the file named by FAKE_DOCKER_LOG.
# "docker image ls" prints the tags of FAKE_DOCKER_TAGS, one in each line. "docker image rm" of a tag in
# FAKE_DOCKER_USED fails, as for an image that a container uses. "docker image inspect" of the digests of an image
# prints one digest of the image.
FAKE_DOCKER = """#!/usr/bin/env bash
printf 'docker %s\\n' "$*" >> "$FAKE_DOCKER_LOG"
if [[ "$1 $2" == "image inspect" && "$*" == *RepoDigests* ]]; then ref="${@: -1}"; printf '%s@sha256:0123\\n' "${ref%:*}"; fi
if [[ "$1 $2" == "image ls" ]]; then printf '%s' "${FAKE_DOCKER_TAGS:-}"; fi
if [[ "$1 $2" == "image rm" && " ${FAKE_DOCKER_USED:-} " == *" ${3#*:} "* ]]; then exit 1; fi
exit 0
"""
# A fake id: prepare.sh stops if the user is not in the group docker. The other calls go to the real id.
FAKE_ID = """#!/usr/bin/env bash
if [[ "$*" == "-nG" ]]; then printf '%s docker\\n' "$(/usr/bin/id -nG)"; else exec /usr/bin/id "$@"; fi
"""


@pytest.fixture(autouse=True)
def no_autocrlf(monkeypatch: pytest.MonkeyPatch) -> None:
    """The user configuration of git can convert the line ends (core.autocrlf). A shell script needs LF."""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.autocrlf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "false")


def git(folder: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, env=env, check=True)
    return result.stdout.strip()


@dataclass
class Layout:
    base: Path
    project: Path
    docker_log: Path
    socket: Path
    bin: Path
    home: Path

    @property
    def config_dir(self) -> Path:
        return self.home / ".config" / "gustaw_agent_broker"

    @property
    def deploy_dir(self) -> Path:
        return self.home / "containers" / "gustaw_agent_broker"

    def run(self, *args: str, socket_from_env: bool = True, tags: str = "",
            used: str = "") -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "FAKE_DOCKER_LOG": str(self.docker_log),
               "HOME": str(self.home), "FAKE_DOCKER_TAGS": tags, "FAKE_DOCKER_USED": used}
        for name in ("GUSTAW_AGENT_BROKER_DOCKER_SOCKET", "XDG_CONFIG_HOME"):
            env.pop(name, None)
        if socket_from_env:
            env["GUSTAW_AGENT_BROKER_DOCKER_SOCKET"] = str(self.socket)
        return subprocess.run(["bash", str(self.project / "update.sh"), *args], capture_output=True, text=True, env=env)

    def docker_calls(self) -> list[str]:
        return self.docker_log.read_text().splitlines() if self.docker_log.exists() else []

    def env_lines(self) -> list[str]:
        return (self.deploy_dir / ".env").read_text().splitlines()


def make_repo(folder: Path, files: dict[str, str]) -> None:
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
        if name.endswith(".sh"):
            (folder / name).chmod(0o755)
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "First")


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    """A clone of the project with its own origin, the dependencies next to it, and a fake docker."""
    base = tmp_path / "work"
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    files = {"dependencies.txt": DEPENDENCIES, str(LOOKUP): (PROJECT / LOOKUP).read_text(),
             **{name: (PROJECT / name).read_text() for name in SCRIPTS}}
    make_repo(seed, files)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    base.mkdir()
    subprocess.run(["git", "clone", "-q", str(origin), str(base / "project")], check=True)
    make_repo(base / "maya", {"tools/auth/README.md": "tool", "other/x.txt": "x"})
    (base / "vault-gustaw_agent_broker").mkdir()
    (base / "vault-gustaw_agent_broker" / "README.md").write_text("vault")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    (bin_dir / "id").write_text(FAKE_ID)
    (bin_dir / "id").chmod(0o755)
    socket = tmp_path / "docker.sock"
    socket.write_text("")
    home = tmp_path / "home"
    home.mkdir()
    return Layout(base, base / "project", tmp_path / "docker.log", socket, bin_dir, home)


def steps(out: str) -> list[str]:
    return [line.split(": ", 2)[2] for line in out.splitlines() if line.startswith("update: step ")]


def test_script_syntax() -> None:
    for name in ("update.sh", "prepare.sh"):
        assert subprocess.run(["bash", "-n", str(PROJECT / name)]).returncode == 0
        assert os.access(PROJECT / name, os.X_OK)


def test_dry_run_gives_the_steps_in_order_and_runs_nothing(layout: Layout) -> None:
    result = layout.run("--dry-run")
    assert result.returncode == 0, result.stderr
    names = steps(result.stdout)
    assert [n.split()[0] for n in names] == ["check", "pull", "build", "pull", "prepare", "run", "done"]
    lines = result.stdout.splitlines()
    pull = lines.index("update: would run: git -C " + str(layout.project) + " pull --ff-only")
    build = next(i for i, line in enumerate(lines) if "docker build" in line)
    up = next(i for i, line in enumerate(lines) if line.endswith(" up -d"))
    assert pull < build < up
    # A dry run calls docker only to read: does the image of the last build exist.
    assert layout.docker_calls() == ["docker image inspect gustaw_agent_broker:latest"]
    assert not (layout.project / ".local_assets").exists()   # and writes nothing
    assert not layout.deploy_dir.exists() and not layout.config_dir.exists()


def test_dry_run_with_purge_prints_the_removal_of_the_old_images(layout: Layout) -> None:
    result = layout.run("--dry-run", "--purge")
    assert result.returncode == 0, result.stderr
    assert [n.split()[0] for n in steps(result.stdout)] == ["check", "pull", "build", "pull", "remove", "prepare", "run",
                                                            "done"]
    assert "update: would run: docker image rm of each gustaw_agent_broker:<commit> except latest and " in result.stdout
    assert layout.docker_calls() == ["docker image inspect gustaw_agent_broker:latest"]


def test_purge_removes_each_earlier_commit_image(layout: Layout) -> None:
    commit = git(layout.project, "rev-parse", "--short=12", "HEAD")
    result = layout.run("--no-up", "--purge", tags=f"latest\n{commit}\nold1\n<none>\nold2\nold3\n", used="old2")
    assert result.returncode == 0, result.stderr
    calls = layout.docker_calls()
    listed = calls.index("docker image ls gustaw_agent_broker --format {{.Tag}}")
    assert calls[listed - 1].startswith("docker build ")
    assert calls[listed + 1:] == [f"docker image rm gustaw_agent_broker:{name}" for name in ("old1", "old2", "old3")]
    assert "update: warning: a container uses gustaw_agent_broker:old2: it stays" in result.stderr


def test_no_up_does_all_steps_except_the_start(layout: Layout) -> None:
    result = layout.run("--dry-run", "--no-up")
    assert result.returncode == 0, result.stderr
    assert steps(result.stdout)[-1] == "skip docker compose up -d (--no-up)"
    assert not any(line.endswith(" up -d") for line in result.stdout.splitlines())


def test_dry_run_keeps_the_branch_and_pulls_the_current_one(layout: Layout) -> None:
    git(layout.project, "checkout", "-q", "-b", "release-1")
    result = layout.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert "update: branch release-1" in result.stdout
    assert git(layout.project, "symbolic-ref", "--short", "HEAD") == "release-1"
    assert "checkout" not in result.stdout and "switch" not in result.stdout


def test_detached_head_stops(layout: Layout) -> None:
    git(layout.project, "checkout", "-q", "--detach")
    result = layout.run("--dry-run")
    assert result.returncode != 0
    assert "HEAD is detached" in result.stderr
    assert steps(result.stdout) == [f"check the clone {layout.project}"]


def test_local_changes_stop(layout: Layout) -> None:
    (layout.project / "dependencies.txt").write_text(DEPENDENCIES + "# change\n")
    result = layout.run("--dry-run")
    assert result.returncode != 0
    assert "local changes" in result.stderr
    assert not any("pull" in line for line in result.stdout.splitlines())


def test_compose_variables_without_a_vault(layout: Layout) -> None:
    result = layout.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"  DOCKER_GID={layout.socket.stat().st_gid}" in result.stdout
    assert f"  HOST_UID={os.getuid()}" in result.stdout and f"  HOST_GID={os.getgid()}" in result.stdout
    assert f"  HOST_CONFIG_HOME={layout.home / '.config'}" in result.stdout
    assert "VAULT_DIR" not in result.stdout
    assert f"  COMPOSE_FILE={layout.deploy_dir}/compose.yaml:{layout.deploy_dir}/compose.docker-socket.yaml" in result.stdout
    assert "container control: the Docker socket" in result.stdout


def test_override_finds_the_vault_and_the_vault_tool(layout: Layout) -> None:
    override = layout.base / "override.yaml"
    override.write_text("services: {}\n")
    result = layout.run("--dry-run", "--override", str(override))
    assert result.returncode == 0, result.stderr
    assert f"  VAULT_DIR={(layout.base / 'vault-gustaw_agent_broker').resolve()}" in result.stdout
    assert f"  VAULT_TOOL_DIR={(layout.base / 'maya').resolve()}/tools/auth" in result.stdout


def test_override_with_a_nested_vault_works(layout: Layout) -> None:
    shutil.move(str(layout.base / "vault-gustaw_agent_broker"), str(layout.project / "vault-gustaw_agent_broker"))
    shutil.move(str(layout.base / "maya"), str(layout.project / "maya"))
    override = layout.base / "override.yaml"
    override.write_text("services: {}\n")
    result = layout.run("--dry-run", "--override", str(override))
    assert result.returncode == 0, result.stderr
    assert f"  VAULT_DIR={(layout.project / 'vault-gustaw_agent_broker').resolve()}" in result.stdout


def test_missing_override_file_stops(layout: Layout) -> None:
    result = layout.run("--dry-run", "--override", str(layout.base / "no-such-override.yaml"))
    assert result.returncode != 0
    assert "no-such-override.yaml does not exist" in result.stderr


def test_socket_comes_from_config_env_without_the_variable(layout: Layout) -> None:
    layout.config_dir.mkdir(parents=True)
    (layout.config_dir / "config.env").write_text(f"GUSTAW_AGENT_BROKER_DOCKER_SOCKET={layout.socket}\n")
    result = layout.run("--dry-run", socket_from_env=False)
    assert result.returncode == 0, result.stderr
    assert f"  GUSTAW_AGENT_BROKER_DOCKER_SOCKET={layout.socket}" in result.stdout


def test_variable_replaces_the_socket_of_config_env(layout: Layout) -> None:
    layout.config_dir.mkdir(parents=True)
    (layout.config_dir / "config.env").write_text("GUSTAW_AGENT_BROKER_DOCKER_SOCKET=/no/such/socket\n")
    result = layout.run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"  GUSTAW_AGENT_BROKER_DOCKER_SOCKET={layout.socket}" in result.stdout


def test_missing_docker_socket_stops(layout: Layout) -> None:
    layout.socket.unlink()
    result = layout.run("--dry-run")
    assert result.returncode != 0 and "Docker socket" in result.stderr


def test_unknown_option_is_a_usage_error(layout: Layout) -> None:
    result = layout.run("--other")
    assert result.returncode == 2 and "usage" in result.stderr


def test_real_run_pulls_builds_from_the_commit_and_starts(layout: Layout) -> None:
    # A new commit in origin: the script must pull it and build from it.
    other = layout.base.parent / "other"
    subprocess.run(["git", "clone", "-q", str(layout.base.parent / "origin.git"), str(other)], check=True)
    (other / "new.txt").write_text("from origin")
    git(other, "add", "new.txt")
    git(other, "commit", "-q", "-m", "New file")
    git(other, "push", "-q", "origin", "main")
    (layout.project / "untracked.txt").write_text("not committed")   # not in the image
    override = layout.base / "override.yaml"
    override.write_text("services: {}\n")
    result = layout.run("--override", str(override))
    assert result.returncode == 0, result.stderr
    context = layout.project / ".local_assets" / "build"
    project_files = context / "opt" / "gustaw_agent_broker"
    assert (project_files / "new.txt").read_text() == "from origin"
    assert not (project_files / "untracked.txt").exists()
    assert not (context / "opt" / "maya").exists()       # the image holds no part of maya-agent-kit
    commit = git(layout.project, "rev-parse", "--short=12", "HEAD")
    calls = layout.docker_calls()
    # Pull the base image and build from its digest; keep the last image as previous; no image is removed.
    assert calls[:4] == ["docker pull -q ubuntu:26.04", "docker image inspect --format {{range .RepoDigests}}{{println .}}{{end}} ubuntu:26.04",
                         "docker image inspect gustaw_agent_broker:latest",
                         "docker tag gustaw_agent_broker:latest gustaw_agent_broker:previous"]
    assert len(calls) == 6
    assert calls[4].startswith("docker build --build-arg BASE_IMAGE=ubuntu:26.04@sha256:0123 ")
    assert f" -t gustaw_agent_broker:{commit} -t gustaw_agent_broker:latest " in calls[4]
    assert calls[5] == f"docker compose --project-directory {layout.deploy_dir} up -d"
    assert layout.config_dir.is_dir()
    assert (layout.deploy_dir / "compose.yaml").read_text() == (PROJECT / "compose.yaml").read_text()
    assert (layout.deploy_dir / "compose.override.yaml").read_text() == "services: {}\n"
    env_lines = layout.env_lines()
    assert f"HOST_UID={os.getuid()}" in env_lines and f"HOST_GID={os.getgid()}" in env_lines
    assert f"DOCKER_GID={layout.socket.stat().st_gid}" in env_lines
    assert f"GUSTAW_AGENT_BROKER_DOCKER_SOCKET={layout.socket}" in env_lines
    assert f"VAULT_DIR={(layout.base / 'vault-gustaw_agent_broker').resolve()}" in env_lines
    assert (layout.deploy_dir / "compose.docker-socket.yaml").is_file()
    deploy = layout.deploy_dir
    assert f"COMPOSE_FILE={deploy}/compose.yaml:{deploy}/compose.docker-socket.yaml:{deploy}/compose.override.yaml" in env_lines


def test_real_run_without_override_removes_an_old_override(layout: Layout) -> None:
    layout.deploy_dir.mkdir(parents=True)
    (layout.deploy_dir / "compose.override.yaml").write_text("old")
    result = layout.run("--no-up")
    assert result.returncode == 0, result.stderr
    assert not (layout.deploy_dir / "compose.override.yaml").exists()
    assert [c.split()[1] for c in layout.docker_calls()] == ["pull", "image", "image", "tag", "build"]
    assert not any(line.startswith("VAULT_DIR=") for line in layout.env_lines())


def test_real_run_stops_at_the_first_error(layout: Layout) -> None:
    git(layout.project, "remote", "set-url", "origin", str(layout.base / "no-such-origin"))
    result = layout.run()
    assert result.returncode != 0
    assert layout.docker_calls() == []


def load_yaml(path: Path) -> dict[str, object]:
    data = YAML(typ="safe").load(path.read_text())
    assert isinstance(data, dict)
    return data


def broker_service(path: Path) -> dict[str, object]:
    services = load_yaml(path)["services"]
    assert isinstance(services, dict) and isinstance(services["broker"], dict)
    return services["broker"]


def test_compose_file_is_ready_for_hostops_and_vaultkeeper() -> None:
    broker = broker_service(PROJECT / "compose.yaml")
    assert broker["read_only"] is True and broker["security_opt"] == ["no-new-privileges:true"]
    tmpfs = broker["tmpfs"]
    assert isinstance(tmpfs, list) and any(str(t).startswith("/tmp:") for t in tmpfs)
    assert "group_add" not in broker
    text = (PROJECT / "compose.yaml").read_text()
    assert "docker.sock" not in text.replace("compose.docker-socket.yaml", "") and "DOCKER_GID" not in text
    variant = broker_service(PROJECT / "compose.docker-socket.yaml")
    assert variant["group_add"] == ["${DOCKER_GID:?run prepare.sh}"]
    volumes = variant["volumes"]
    assert isinstance(volumes, list) and [v["target"] for v in volumes] == ["/var/run/docker.sock"]


def hostops_override(layout: Layout, vaultkeeper_grants: str = 'get:\n  - {vault: vault-example, system: "Example 01"}\n') -> Path:
    """An override folder of a deployment project with the grants files of a host with hostops."""
    folder = layout.base / "deployment" / "svc"
    folder.mkdir(parents=True)
    (folder / "compose.override.yaml").write_text("services: {}\n")
    (folder / "hostops-grants.override.yaml").write_text(
        "list-containers: {}\nwatch-containers:\n  - {container: opencode}\n# config ${HOST_CONFIG_HOME}\n")
    (folder / "vaultkeeper-grants.override.yaml").write_text(vaultkeeper_grants)
    return folder / "compose.override.yaml"


def test_hostops_grants_give_no_docker_socket(layout: Layout) -> None:
    override = hostops_override(layout)
    layout.socket.unlink()                       # a host with hostops needs no Docker socket
    layout.deploy_dir.mkdir(parents=True)
    (layout.deploy_dir / "compose.docker-socket.yaml").write_text("old")
    result = layout.run("--no-up", "--override", str(override))
    assert result.returncode == 0, result.stderr
    assert "container control: hostops" in result.stdout
    env_lines = layout.env_lines()
    assert not any(line.split("=")[0] in ("DOCKER_GID", "GUSTAW_AGENT_BROKER_DOCKER_SOCKET", "COMPOSE_FILE") for line in env_lines)
    assert not (layout.deploy_dir / "compose.docker-socket.yaml").exists()
    hostops = layout.deploy_dir / "hostops-grants.override.yaml"
    assert hostops.read_text() == ("list-containers: {}\nwatch-containers:\n  - {container: opencode}\n"
                                   f"# config {layout.home / '.config'}\n")
    vaultkeeper = layout.deploy_dir / "vaultkeeper-grants.override.yaml"
    assert vaultkeeper.read_text() == 'get:\n  - {vault: vault-example, system: "Example 01"}\n'
    assert (hostops.stat().st_mode & 0o777, vaultkeeper.stat().st_mode & 0o777) == (0o644, 0o644)
    assert not (layout.deploy_dir / "hostops-grants.yaml").exists()


def test_only_the_override_of_the_host_selects_hostops(layout: Layout) -> None:
    """A hostops-grants.yaml of the project does not select hostops: the grants of the broker are host values."""
    (layout.project / "hostops-grants.yaml").write_text("list-containers: {}\n")
    result = layout.run("--no-up")
    assert result.returncode == 0, result.stderr
    assert "container control: hostops" not in result.stdout
    assert f"DOCKER_GID={layout.socket.stat().st_gid}" in layout.env_lines()
    assert (layout.deploy_dir / "compose.docker-socket.yaml").exists()


def test_old_grants_files_go_away_without_a_source(layout: Layout) -> None:
    layout.deploy_dir.mkdir(parents=True)
    (layout.deploy_dir / "hostops-grants.override.yaml").write_text("old")
    result = layout.run("--no-up")
    assert result.returncode == 0, result.stderr
    assert not (layout.deploy_dir / "hostops-grants.override.yaml").exists()


def test_grants_file_with_a_name_without_a_value_stops(layout: Layout) -> None:
    override = hostops_override(layout, "get: []\n# ${NO_SUCH_NAME}\n")
    result = layout.run("--dry-run", "--override", str(override))
    assert result.returncode != 0 and "NO_SUCH_NAME" in result.stderr


def test_missing_service_user_stops(layout: Layout) -> None:
    override = hostops_override(layout)
    (override.parent / "config").mkdir()
    (override.parent / "config" / "service.env").write_text("SERVICE_USER=no_such_user_x\n")
    result = layout.run("--dry-run", "--override", str(override))
    assert result.returncode != 0 and "the service user no_such_user_x does not exist" in result.stderr
    (override.parent / "config" / "service.env").write_text("SERVICE_USER=Bad User\n")
    result = layout.run("--dry-run", "--override", str(override))
    assert result.returncode != 0 and "not a valid user name" in result.stderr
