#!/usr/bin/env bash
# Run only in a disposable container. Package managers/services are mocked.
set -Eeuo pipefail
[[ -f /.dockerenv && ${1:-} == --isolated-test-container ]] || exit 2
workspace=$(mktemp -d)
mkdir -p "$workspace/bin" /etc/nginx/sites-available /etc/docker
cp scripts/bootstrap_ubuntu.sh "$workspace/bootstrap.sh"
printf 'ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n' > /etc/os-release
printf 'unrelated vhost\n' > /etc/nginx/sites-available/unrelated.conf
printf '{}\n' > /etc/docker/daemon.json
export PATH="$workspace/bin:$PATH" CALLS="$workspace/calls" MOCK_BIN="$workspace/bin"
: > "$CALLS"
for tool in git python3 curl nginx openssl flock ss; do
    printf '#!/bin/bash\nexit 0\n' > "$workspace/bin/$tool"
done
cat > "$workspace/docker-stub" <<'EOF'
#!/bin/bash
case "$*" in
    'compose version') echo 'Docker Compose version v2.40.3' ;;
    'compose up --help') [[ ${OLD_COMPOSE:-0} == 1 ]] || echo '--wait-timeout' ;;
    'buildx version') [[ ${NO_BUILDX:-0} != 1 ]] ;;
    info) exit 0 ;;
    *) echo 'Unexpected Docker mutation' >&2; exit 1 ;;
esac
EOF
cp "$workspace/docker-stub" "$workspace/bin/docker"
export DOCKER_STUB="$workspace/docker-stub"
cat > "$workspace/bin/curl" <<'EOF'
#!/bin/bash
# Simulate downloading a key; never access the network in this test.
printf 'test key\n' > "${*: -1}"
EOF
cat > "$workspace/bin/dpkg-query" <<'EOF'
#!/bin/bash
if [[ ${*: -1} == ca-certificates || ( ${CONFLICT:-0} == 1 && ${*: -1} == docker.io ) ]]; then
    printf 'install ok installed'
else exit 1; fi
EOF
cat > "$workspace/bin/apt-get" <<'EOF'
#!/bin/bash
echo "apt $*" >> "$CALLS"
if [[ $* == *certbot* ]]; then
    printf '#!/bin/bash\nexit 0\n' > "$MOCK_BIN/certbot"
    chmod +x "$MOCK_BIN/certbot"
fi
if [[ $* == *docker-ce* ]]; then
    cp "$DOCKER_STUB" "$MOCK_BIN/docker"
    chmod +x "$MOCK_BIN/docker"
fi
EOF
cat > "$workspace/bin/apt-cache" <<'EOF'
#!/bin/bash
printf 'docker-compose-plugin | 5.7.1-1 | test-repo\ndocker-compose-plugin | 2.40.3-1 | test-repo\n'
EOF
chmod +x "$workspace/bin/"*
expect_failure() { if "$@"; then echo 'Expected refusal' >&2; exit 1; fi; }
expect_failure bash "$workspace/bootstrap.sh"
[[ ! -s "$CALLS" ]]
bash "$workspace/bootstrap.sh" --install
grep -Fq 'apt install -y --no-upgrade --no-install-recommends certbot' "$CALLS"
before=$(cat "$CALLS")
bash "$workspace/bootstrap.sh" --install
bash "$workspace/bootstrap.sh"
[[ $(cat "$CALLS") == "$before" ]]
expect_failure env OLD_COMPOSE=1 bash "$workspace/bootstrap.sh" --install
[[ $(cat "$CALLS") == "$before" ]]
expect_failure env NO_BUILDX=1 bash "$workspace/bootstrap.sh" --install
[[ $(cat "$CALLS") == "$before" ]]
rm "$workspace/bin/nginx"
printf '#!/bin/bash\necho occupied\n' > "$workspace/bin/ss"
expect_failure bash "$workspace/bootstrap.sh" --install
[[ $(cat "$CALLS") == "$before" ]]
printf '#!/bin/bash\nexit 0\n' > "$workspace/bin/nginx"
printf '#!/bin/bash\nexit 0\n' > "$workspace/bin/ss"
chmod +x "$workspace/bin/nginx"
rm "$workspace/bin/docker"
expect_failure env CONFLICT=1 bash "$workspace/bootstrap.sh" --install
[[ $(cat "$CALLS") == "$before" ]]
bash "$workspace/bootstrap.sh" --install
grep -q 'docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin=2.40.3-1' "$CALLS"
before=$(cat "$CALLS")
bash "$workspace/bootstrap.sh" --install
[[ $(cat "$CALLS") == "$before" ]]
grep -qx 'unrelated vhost' /etc/nginx/sites-available/unrelated.conf
grep -qx '{}' /etc/docker/daemon.json
echo 'PASS: Ubuntu 24.04 dependency detection, missing-only installs, repeat no-op, conflicting Docker refusal, unrelated config preservation (mocked packages).'
