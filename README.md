# Agent Broker

One API for several coding agents. A client selects an agent and a session in each call.

Status: the broker with the agent API and the providers `agent_api` and `opencode` is implemented ([GitHub issues](https://github.com/npstash/gustaw_agent_broker/issues)).

## SDD

The project follows the [SDD workflow](https://github.com/npstash/maya-agent-kit/blob/main/tools/sdd-templates/workflow.md).

- Design: [sdd/DESIGN.md](sdd/DESIGN.md)
- Decision log: [sdd/ADL.md](sdd/ADL.md)
- Open issues: [GitHub issues](https://github.com/npstash/gustaw_agent_broker/issues)

## Components

| Component | Contents |
| --- | --- |
| [components/broker_service](components/broker_service/README.md) | The broker service and `certtool`. Package `gustaw_agent_broker_service`. |
| [components/client](components/client/README.md) | The client library, `messages.schema.json` and the contract suite. Wheel `gustaw-agent-broker-client`. |

A client project installs only the wheel of the client from a release. See the README of the client.

## Run

- Each component has `run.sh`. See the README of the component.
- CI: [.github/workflows/tests.yml](.github/workflows/tests.yml) runs `run.sh test` in each component.

## Releases

| Tag | Workflow | Result |
| --- | --- | --- |
| `gustaw-agent-broker-client-vX.Y.Z` | [release-client.yml](.github/workflows/release-client.yml) | The tests of the client, then a release with the wheel and `SHA256SUMS`. |
| `gustaw_agent_broker-vX.Y.Z` | [release-image.yml](.github/workflows/release-image.yml) | The tests of each component, then the image `ghcr.io/npstash/gustaw_agent_broker:X.Y.Z` and `:latest`, and a release with `gustaw_agent_broker-deploy-X.Y.Z.tar.gz` and `SHA256SUMS`. |

The tag version must be the version of `pyproject.toml` of the component. The image is built only from the files of the tag.

## Deployment

The broker runs as one Docker container on the host. For the design, see [sdd/DESIGN.md](sdd/DESIGN.md), section 9.

The deploy bundle of a release holds `compose.yaml` with the image of its version, `compose.docker-socket.yaml`,
`prepare.sh`, [local.example.yaml](local.example.yaml) and [gustaw_agent_broker.env.example](gustaw_agent_broker.env.example).
`deploy.sh` of the deployment project of the host downloads the bundle, checks `SHA256SUMS` and runs `prepare.sh`.

First start:

1. Give the secrets (see "Secrets").
2. Make the certificate: `components/broker_service/run.sh cert --config FILE`. FILE gives `cert.names` and `cert.file` of the host. Put the key into the vault with the printed command, then delete `key.pem`. Copy the certificate as `server.crt` into the configuration folder.
3. Deploy the release with `deploy.sh` of the deployment project.

`prepare.sh` makes the configuration folder, copies `compose.yaml` into the deploy folder `${HOME}/containers/gustaw_agent_broker/` and writes `.env` beside it.
With `--override FILE`, it also copies the file as `compose.override.yaml`.
Run it as the user that deploys, not as root.

- Service user: `SERVICE_USER` of `config/service.env` in the folder of the override file. The container then runs as the service user, and the configuration folder is the folder of the service user. `prepare.sh` makes it with `sudo -u`. The deploy folder stays in the home of the user that deploys.
- Grants files: `prepare.sh` copies `hostops-grants.yaml` and `maya-auth-vaultkeeper-daemon-grants.yaml` of the project, and each `.override.yaml` of the folder of the override file, into the deploy folder. It replaces each `${NAME}` with its value in `.env`. The project has no grants file of its own: the grants are host values.
- Container control: with `hostops-grants.override.yaml` beside the override file, the host operation service hostops controls the agent containers. The container gets no Docker socket. Set `docker.hostops` in `local.yaml`, and mount `/run/gustaw` read-only with the override file. Only this override file selects hostops. Without it, `prepare.sh` adds `compose.docker-socket.yaml`: the Docker socket and its group.
- The container has a read-only rootfs and `no-new-privileges`. `HOME` and `/tmp` are tmpfs.

Local configuration: write `local.yaml` into `${XDG_CONFIG_HOME:-$HOME/.config}/gustaw_agent_broker/`. Start from [local.example.yaml](local.example.yaml). Restart the container to apply it.
`config.env` in the same folder gives the operator values of `prepare.sh` (`GUSTAW_AGENT_BROKER_DOCKER_SOCKET`, without hostops).

## Secrets

The service gets its secrets from the credential store of maya-auth.

Without a vault, give the secrets in `gustaw_agent_broker.env` of the configuration folder, mode 600. Start from [gustaw_agent_broker.env.example](gustaw_agent_broker.env.example).
An env file cannot hold a value of more than one line. Thus put the private key (PEM) into a file of the configuration folder, mode 600, and give its path in `GUSTAW_AGENT_BROKER_TLS_PRIVATE_KEY_FILE`.

With a vault, set `credentials.vault` and `credentials.socket` in `local.yaml`. Give the vault entry of each secret in `local.yaml` too.
The project names no vault entry:

```yaml
credentials:
  vault: vault-example
  socket: /run/gustaw/maya-auth-vaultkeeper-daemon.sock
  secrets:
    tls_private_key: {entry: "<vault entry of the TLS key>"}
    api_username: {entry: "<vault entry of the API login>"}
    api_password: {entry: "<vault entry of the API login>"}
```

- The credential daemon of the host gives the secrets through its socket. Mount `/run/gustaw` read-only with the override file. Grant the vault in `maya-auth-vaultkeeper-daemon-grants.override.yaml` beside the override file, e.g. `secrets.get: [{vault: vault-example}]`.
- The container has no vault and no vault tool.

## License

[MIT](LICENSE)
