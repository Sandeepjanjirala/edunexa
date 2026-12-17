#!/usr/bin/env bash
# Explicit host preparation, separate from deploy.sh. Never touches app stacks.
set -Eeuo pipefail
die() { printf '[FAIL] %s\n' "$*" >&2; exit 1; }
log() { printf '[OK] %s\n' "$*"; }
[[ $# == 0 || ( $# == 1 && $1 == --install ) ]] || die 'Usage: bash scripts/bootstrap_ubuntu.sh [--install]'
install=${1:-}
[[ $(uname -s) == Linux ]] || die 'Run on Ubuntu 22.04 or newer.'
# shellcheck disable=SC1091
source /etc/os-release
[[ $ID == ubuntu && ${VERSION_ID%%.*} -ge 22 ]] || die 'Run on Ubuntu 22.04 or newer.'

missing=()
for item in git:git python3:python3 curl:curl nginx:nginx certbot:certbot openssl:openssl flock:util-linux ss:iproute2; do
    command -v "${item%%:*}" >/dev/null || missing+=("${item#*:}")
done
dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null | grep -qx 'install ok installed' || missing+=(ca-certificates)
if ! command -v nginx >/dev/null && command -v ss >/dev/null &&
   [[ -n $(ss -H -ltn '( sport = :80 or sport = :443 )') ]]; then
    die 'Ports 80/443 already have a listener and Nginx is absent. Review the existing proxy before installing Nginx.'
fi

# Existing Docker (including a different packaging method) is never replaced/upgraded.
new_docker=0
if ! command -v docker >/dev/null; then
    new_docker=1
    for package in docker.io docker-compose docker-compose-v2 docker-compose-plugin docker-buildx docker-buildx-plugin docker-ce docker-ce-cli containerd containerd.io runc podman-docker; do
        if dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -qx 'install ok installed'; then
            die "Existing $package installation found without a usable Docker CLI. Repair it through host maintenance; nothing was removed."
        fi
    done
    # Do not add a second Docker apt source or overwrite an administrator's source/key.
    if grep -rqs 'download.docker.com' /etc/apt/sources.list /etc/apt/sources.list.d 2>/dev/null ||
       [[ -e /etc/apt/sources.list.d/docker.sources || -e /etc/apt/keyrings/docker.asc ]]; then
        die 'Existing Docker apt configuration found. Finish that installation manually; it was not overwritten.'
    fi
fi

if (( ${#missing[@]} || new_docker )); then
    log "Missing host packages: ${missing[*]:-none}; fresh Docker installation needed: $new_docker"
    [[ $install == --install ]] || die 'Review the missing dependencies, then run sudo bash scripts/bootstrap_ubuntu.sh --install.'
    [[ $EUID == 0 ]] || die '--install needs sudo only when packages are missing.'
    # needrestart must not automatically restart unrelated running services.
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    if (( ${#missing[@]} )); then
        apt-get update
        apt-get install -y --no-upgrade --no-install-recommends "${missing[@]}"
    fi
    if (( new_docker )); then
        install -m 0755 -d /etc/apt/keyrings
        curl --fail --silent --show-error --location https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
        chmod a+r /etc/apt/keyrings/docker.asc
        cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
        apt-get update
        # This target requests Compose v2. Do not silently choose a new major on
        # a fresh host; existing compatible newer installations remain untouched.
        compose_version=$(apt-cache madison docker-compose-plugin | awk '$3 ~ /^([0-9]+:)?2\./ && !found {print $3; found=1}')
        [[ -n "$compose_version" ]] || die 'No Compose v2 package available in this Docker repository. Review available versions before completing installation.'
        apt-get install -y --no-upgrade --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin "docker-compose-plugin=$compose_version"
    fi
fi

docker compose version
docker compose up --help | grep -q -- --wait-timeout || die 'Existing Compose lacks --wait-timeout. Upgrade it in a planned host maintenance window.'
docker buildx version >/dev/null 2>&1 || die 'Docker Buildx is missing. Install the compatible plugin through host maintenance; the existing Docker installation was not replaced.'
docker info >/dev/null 2>&1 || die 'Docker daemon/access unavailable. Check its status and your Docker group membership; no shared service was restarted.'
log 'Host tools and Docker/Compose are available. Existing Nginx sites, Docker daemon settings, swap and user groups were not changed.'
