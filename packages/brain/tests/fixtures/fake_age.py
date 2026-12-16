"""A stand-in for age and age-keygen in the tests where age is not installed: the same command line (-e -r ... [-o],
-d -i FILE|- [-o], the input from a file or standard input, --version, keygen [-pq|-pq=false] and keygen -y), no
cryptography at all. It is age 1.3.2 unless $FAKE_AGE_VERSION names another: like age 1.3 it refuses to mix
post-quantum (age1pq1...) and classic recipients in one file; from 1.4 a plain keygen makes a post-quantum key; before
1.3 it knows neither -pq nor a post-quantum key. It checks the vault's
wiring: every recipient passed, the identity read from standard input, a key that is not a recipient refused. Real
sealing is tested with gpg (and with age when it is installed)."""

import base64
import hashlib
import os
import sys
from datetime import datetime, timezone

MAGIC = b"FAKEAGE\n"


PQ_IDENT = "AGE-SECRET-KEY-PQ-"   # age-keygen -pq's identities (ML-KEM-768 hybrid)
PQ_PREFIXES = ("age1pq1", "age1tagpq1")


def version() -> tuple[int, ...]:
    return tuple(int(x) for x in os.environ.get("FAKE_AGE_VERSION", "1.3.2").split("."))


def public(ident: str) -> str:
    head = "age1pq1fake" if ident.strip().startswith(PQ_IDENT) else "age1fake"
    return head + hashlib.sha256(ident.strip().encode()).hexdigest()[:40]


def identity_from(text: str) -> str:
    return next(ln.strip() for ln in text.splitlines() if ln.startswith("AGE-SECRET-KEY-"))


def keygen(args: list[str]) -> int:
    if "-y" in args:
        ident = identity_from(sys.stdin.read())
        if "FAKE" not in ident:   # a letter off: the real one's checksum
            print("age-keygen: error: failed to parse input: malformed secret key: invalid checksum", file=sys.stderr)
            return 1
        print(public(ident))
        return 0
    asked = [a for a in args if a.startswith("-pq")]
    if asked and version() < (1, 3):
        print("flag provided but not defined: -pq", file=sys.stderr)
        return 2
    pq = asked[-1] != "-pq=false" if asked else version() >= (1, 4)
    ident = ("AGE-SECRET-KEY-PQ-1FAKE" if pq else "AGE-SECRET-KEY-1FAKE") + os.urandom(16).hex().upper()
    print(f"# created: {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
    print(f"# public key: {public(ident)}")
    print(ident)
    return 0


def mixed(recipients: list[str]) -> bool:
    """age 1.3's refusal of post-quantum recipients beside classic ones, word for word."""
    pq = [r.startswith(PQ_PREFIXES) for r in recipients]
    if not any(pq) or all(pq):
        return False
    print("age: error: incompatible recipients: can't mix post-quantum and classic recipients, or the file "
          "would be vulnerable to quantum computers", file=sys.stderr)
    return True


def main(args: list[str]) -> int:
    if args == ["--version"]:
        print("v" + ".".join(map(str, version())))
        return 0
    if args and args[0] == "keygen":
        return keygen(args[1:])
    opts, rest, i = {"-r": []}, [], 0
    while i < len(args):
        a = args[i]
        if a in ("-r", "-i", "-o"):
            if a == "-r":
                opts["-r"].append(args[i + 1])
            else:
                opts[a] = args[i + 1]
            i += 2
        elif a in ("-e", "-d"):
            opts["mode"] = a
            i += 1
        else:
            rest.append(a)
            i += 1
    data = open(rest[0], "rb").read() if rest else sys.stdin.buffer.read()   # no input file: standard input
    if opts.get("mode") == "-e":
        if mixed(opts["-r"]):
            return 1
        if version() < (1, 3) and any(r.startswith(PQ_PREFIXES) for r in opts["-r"]):
            print("age: error: malformed recipient: unknown recipient type", file=sys.stderr)
            return 1
        out = MAGIC + "\n".join(opts["-r"]).encode() + b"\n--\n" + base64.b64encode(data)
    else:
        src = sys.stdin.read() if opts.get("-i") == "-" else open(opts["-i"], encoding="utf-8").read()
        head, _, body = data[len(MAGIC):].partition(b"\n--\n")
        if not data.startswith(MAGIC) or public(identity_from(src)) not in head.decode().splitlines():
            print("age: error: no identity matched any of the recipients", file=sys.stderr)
            return 1
        out = base64.b64decode(body)
    if "-o" not in opts:   # no output file: standard output
        sys.stdout.buffer.write(out)
        return 0
    with open(opts["-o"], "wb") as f:
        f.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
