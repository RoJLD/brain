#!/bin/sh
# installer/preflight.sh on bare distributions (the CI's preflight job; packages/brain/docs/launch.md, « Tests »).
#
# Without an argument, on a machine with docker: the preflight in two bare distributions (images pinned by digest)
# says what is missing and exits 1; then, on Ubuntu, its root line and its user-home installs are followed, as root and
# as a plain user, to a machine it calls ready (exit 0), whose pwsh runs the installer's plan. `inside` is that second
# part, run in the container.
set -eu

UBUNTU=ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852
FEDORA=fedora:41@sha256:f1a3fab47bcb3c3ddf3135d5ee7ba8b7b25f2e809a47440936212a3a50957f3d
P=/w/packages/brain/installer/preflight.sh

fail() { echo "FAIL: $*" >&2; exit 1; }

if [ "${1:-}" = inside ]; then
    if out=$(sh "$P"); then fail "a bare machine said ready"; fi
    root=$(printf '%s\n' "$out" | sed -n '/^== 1\. As root/{n;p;}')
    case $root in "sh -c 'apt-get update && apt-get install -y "*) ;; *) fail "root line: $root" ;; esac
    echo ">>> as root: $root"
    eval "$root" >/tmp/root.log 2>&1 || { tail -20 /tmp/root.log; fail "the root line failed"; }
    useradd -m u
    if su u -s /bin/sh -c "sh $P >/tmp/u.txt"; then fail "u said ready before its home installs"; fi
    sed -n '/^== 2\. In your home/,/^== The owner/p' /tmp/u.txt | sed '1d;$d' >/tmp/home.sh
    grep -q 'sha256sum -c -' /tmp/home.sh || fail "no home install printed"
    echo ">>> as u, no sudo:"; cat /tmp/home.sh
    su u -s /bin/sh -c "sh -e /tmp/home.sh" || fail "the home installs failed"
    su u -s /bin/sh -c "find \$HOME | sort >/tmp/before.txt"
    su u -s /bin/sh -c "PATH=\$HOME/.local/bin:\$PATH sh $P >/tmp/ready.txt" || { cat /tmp/ready.txt; fail "not ready"; }
    su u -s /bin/sh -c "find \$HOME | sort >/tmp/after.txt"
    # with the real gh and pwsh in place, a run writes nothing in the home
    diff /tmp/before.txt /tmp/after.txt || fail "the preflight wrote into the home"
    cat /tmp/ready.txt
    grep -q '^ok       pwsh 7\.' /tmp/ready.txt || fail "pwsh not found after its home install"
    grep -q '^ok       gh 2\.' /tmp/ready.txt || fail "gh not found after its home install"
    su u -s /bin/sh -c "cd && PATH=\$HOME/.local/bin:\$PATH pwsh -NoProfile -File /w/packages/brain/installer/install.ps1" \
        >/tmp/plan.txt 2>&1 || { cat /tmp/plan.txt; fail "the installer's plan failed"; }
    grep -q '^(plan only' /tmp/plan.txt || { cat /tmp/plan.txt; fail "no plan"; }
    echo ">>> the installer's plan ran under the home pwsh"
    exit 0
fi

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)

for image in "$UBUNTU" "$FEDORA"; do
    echo ">>> $image, bare"
    code=0
    out=$(docker run --rm -v "$repo:/w:ro" "$image" sh "$P") || code=$?
    printf '%s\n' "$out"
    [ "$code" = 1 ] || fail "$image: exit $code, not 1"
    printf '%s\n' "$out" | grep -q '^missing  git' || fail "$image: git not said missing"
    printf '%s\n' "$out" | grep -q '^== 1\. As root' || fail "$image: no root line"
    printf '%s\n' "$out" | grep -q '^6\. \[todo\] arming the alerts pass' || fail "$image: the gesture sheet is short"
done

echo ">>> $UBUNTU, taken to ready"
docker run --rm -v "$repo:/w:ro" "$UBUNTU" sh /w/packages/brain/tests/preflight_containers.sh inside
