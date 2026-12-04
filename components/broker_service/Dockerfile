# Image of the broker service.
# The build context is .local_assets/build/ of the project: update.sh fills it with git archive of this project
# into opt/gustaw_agent_broker/. The image holds no secret, no vault and no part of maya-agent-kit.
# A host mounts the socket folder /run/gustaw of vaultkeeper and hostops, or the vault and the vault tool beside
# the code (compose.override.yaml of the host).
# The digest pins the base image, and APT_SNAPSHOT pins the apt packages to a snapshot of the Ubuntu archive.
# Fixes of OS packages: set APT_SNAPSHOT to a newer time in UTC. A new base image: set its digest in BASE_IMAGE.
# Commit, then deploy. The label gustaw.base.image records BASE_IMAGE in the image.
ARG BASE_IMAGE=ubuntu:26.04@sha256:d66b366dac61b575bee2aef07e9c26e8070096fbe84a3d4d3eb0da069b5d76db
FROM ${BASE_IMAGE}
ARG BASE_IMAGE
LABEL gustaw.base.image=${BASE_IMAGE}

ARG APT_SNAPSHOT=20261128T000000Z

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH=/opt/venv/bin:$PATH

# Python 3.14 in a venv.
# ca-certificates from the live archive first: apt needs it for the HTTPS snapshot. Then the snapshot is an apt setting:
# with the option --snapshot on one command only, apt installs from the live archive. A failed snapshot stops the build.
# /usr/bin/pebble of the base image is not used: the removal removes its findings.
# The snapshot server can fail to deliver an index file: apt retries each download.
RUN printf 'Acquire::Retries "10";\nAcquire::http::Timeout "120";\nAcquire::https::Timeout "120";\n' > /etc/apt/apt.conf.d/80-retries \
    && apt-get update -q \
    && apt-get install -y -q --no-install-recommends ca-certificates \
    && printf 'APT::Snapshot "%s";\n' "$APT_SNAPSHOT" > /etc/apt/apt.conf.d/90-snapshot \
    && apt-get update -q --error-on=any \
    && apt-get upgrade -y -q \
    && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -f /usr/bin/pebble \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/venv

COPY opt /opt
WORKDIR /opt/gustaw_agent_broker/components/broker_service
# requirements.txt has the editable installs of the component client and of this component.
# The service finds config/ from its source folder, so it must stay an editable install.
# The vault tool (maya/tools/auth), if a host mounts it, needs cryptography and keyring: the component client installs them.
# The service does not use pip at run time: the removal removes pip and its vendored copies from the image.
RUN pip install -r requirements.txt \
    && python -m pip uninstall -y -q pip

# compose.yaml sets the user of the container and its HOME, a tmpfs.

# Declared here, not at the top: each RUN after an ARG depends on its value, and a new commit would rebuild each layer.
ARG GUSTAW_AGENT_BROKER_COMMIT=unknown
ARG GUSTAW_AGENT_BROKER_COMMIT_DATE=
ARG GUSTAW_AGENT_BROKER_COMMIT_SUBJECT=
ENV GUSTAW_AGENT_BROKER_COMMIT=${GUSTAW_AGENT_BROKER_COMMIT}
ENV GUSTAW_AGENT_BROKER_COMMIT_DATE="${GUSTAW_AGENT_BROKER_COMMIT_DATE}" \
    GUSTAW_AGENT_BROKER_COMMIT_SUBJECT="${GUSTAW_AGENT_BROKER_COMMIT_SUBJECT}"
ENTRYPOINT ["python", "-m", "gustaw_agent_broker_service"]
