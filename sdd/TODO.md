# TODO — Agent Broker

Open work and open issues. Check an item when its work is committed.

## Step 1: broker with the agent API

- [x] 1a. Schema file `messages.schema.json` and its tests (DESIGN, section 8.2).
- [x] 1b. Broker service: API, provider `agent_api`, event proxy, heartbeat, container control (DESIGN, sections 5.1, 6.1.1, 6.1.2).
- [x] 1c. Client library: broker client and session client (DESIGN, sections 5.2, 6.1.3).
- [x] 1d. Project files, `certtool`, new certificate with CERT_NAMES (DESIGN, sections 6.1.4, 8.3, 8.4).
- [x] 1e. `compose.yaml` and `update.sh` (DESIGN, section 9).

## Step 7: OpenCode

- [x] 6a. Provider `opencode` with the language detection (DESIGN, section 6.2.1).

## Vault `vault-gustaw_agent_broker`

- After the broker runs on the target host with vaultkeeper: unenrol the old clone of the broker from the vault, and delete its key file (flow 7.6 of the design of gustaw_vaultkeeper).

## Open issues

The open issues are in [DESIGN.md](DESIGN.md), section 11.

## Session states and failures (DESIGN, section 6.1.1)

- Provider `opencode`: the keys `logging.levels.<component>` and the `log` events; the reply to an unknown slash command. OpenCode has no such events.
