#!/usr/bin/env bash
# No real host changes: deterministic DNS/resource admission tests.
set -Eeuo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/../lib.sh"
export SITE_DOMAIN=not-configured.example.invalid
getent() { return 2; }
expect_failure() { if ( "$@" ); then echo 'Expected refusal' >&2; exit 1; fi; }
LOCAL_ONLY=0 expect_failure check_dns
LOCAL_ONLY=1 check_dns
getent() { echo '192.0.2.1'; }
LOCAL_ONLY=0 check_dns

# Only MemAvailable counts, even when a machine has abundant swap.
df() { echo unused; }
awk() {
    # shellcheck disable=SC2016
    case "$*" in
        *MemAvailable*) echo "${TEST_RAM:-1048576}" ;;
        *'END {print $4}'*) cat >/dev/null; echo "${TEST_DISK:-4194304}" ;;
        *) echo 'Unexpected resource query' >&2; return 1 ;;
    esac
}
check_resources
TEST_RAM=524287 expect_failure check_resources
TEST_DISK=3145727 expect_failure check_resources
MIN_RAM_KB=1 expect_failure check_resources
MIN_DISK_KB=1 expect_failure check_resources
TEST_RAM=524288 TEST_DISK=3145728 check_resources
echo 'PASS: local-only bypasses DNS only; public deployment requires DNS; physical RAM/disk floors cannot be weakened.'

# Health must reject duplicate schedulers instead of reporting a healthy deployment.
dc() {
    case "$*" in
        'ps -q beat') printf 'beat-1\n'; [[ ${DUPLICATE_BEAT:-0} != 1 ]] || echo beat-2 ;;
        'ps -q '*) echo service-1 ;;
    esac
}
docker() { echo healthy; }
http_check() { :; }
free() { :; }
df() { :; }
PORT=8002
health 1
DUPLICATE_BEAT=1 expect_failure health 1
echo 'PASS: health rejects duplicate Beat containers (mocked services).'
