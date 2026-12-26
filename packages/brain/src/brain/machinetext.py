"""What a text another project declares of a machine may be (brain.machines; docs/machines.md, « The closed list »).

:func:`unfit` says whether a text may hold what never leaves the read project: an address (IPv4, IPv6, MAC, a host name
with its domain, a URL), a path, a serial number, a port, a token or an account. :func:`unfit_path` says it of a path of
the project's file, by its names: a short serial number reads like any other word, and only the name of its field gives
it away.

Both err on the side of dropping: a role lost is read again in the project, an address published is not taken back.
A text is judged as it is written, then without its brackets (``[port] 22``), and any sign or two cuts an address: it is
one however it is written. What a real inventory writes is let through by name (a clock, ``GNU/Linux``, the slashes of a
card or a processor), never by a wider rule.
"""

from __future__ import annotations

import re
import unicodedata

from . import secretscan

# what a field holds: a slash is read in a model of hardware, a revision (6.8.0-45) in a system or a version, and
# 10.0.0 in a version
WORD, HARDWARE, SYSTEM, VERSION = "word", "hardware", "system", "version"
PUNCTUATION = frozenset(" ._+()[]-–,'’&×®")   # no : / \ @ = ~ $ %: a path, a URL, an address and its port, an account

# --- the writings let through by name ---------------------------------------------------------------------------------

CLOCK = re.compile(r"\s@\s?\d(?:\.\d+)?\s?GHz\b|\s@\s?\d{3,4}\s?MHz\b", re.I)   # « CPU @ 2.40GHz »
NAMED = re.compile(r"(?<=\bGNU)/(?=Linux\b)|(?<=\bAMD)/(?=ATI\b)|(?<=\sw)/(?=\s)", re.I)
# In a model of hardware alone: « RX 6800 XT / 6900 XT », two model numbers or counts of cores and threads (6800/6900,
# 8C/16T); and, in a text that names a card or a processor (« Xeon E3-1200 v2/3rd Gen Core processor »), a slash between
# two words when one of them holds a capital or a digit: srv/cache stays a path.
_MODEL = r"\d{3,4}[A-Z]{0,3}|\d{1,3}[CT]"
MODELS = re.compile(rf"(?<=\s)/(?=\s)|(?<![\w./-])({_MODEL})/(?=(?:{_MODEL})(?![\w.-]))", re.I)
BRAND = re.compile(r"\b(?:Radeon|FirePro|FireGL|GeForce|Quadro|Tesla|NVS|RTX|GTX|Xeon|Core|Atom|Celeron|Pentium|EPYC"
                   r"|Ryzen|Opteron|Cortex|Graphics|Processor)\b", re.I)
BRANDED = re.compile(r"(?<![\w.-])([\w-]+)/(?=([\w-]+))")
SERIES = re.compile(r"(?<![\w./-])[1-9]\d\d[A-Z]{0,2}(?:/[1-9]\d\d[A-Z]{0,2})+(?![\w./-])")   # RX 470/480/570/580
# In a system: « macOS Catalina 10.15.7 », whose number reads like a private net without its name; in a system and a
# version: « 5.14.0-427.13.1.el9_4.x86_64 », a kernel of the RPM family, and « 14.4.1 (23E224) », a version before its
# build or its kernel.
MACOS = re.compile(r"\b(?:mac ?OS(?: X)?|OS X) (?:Cheetah|Puma|Jaguar|Panther|Tiger|(?:Snow )?Leopard"
                   r"|(?:Mountain )?Lion|Mavericks|Yosemite|El Capitan|(?:High )?Sierra|Mojave|Catalina)"
                   r" 10\.\d{1,2}(?:\.\d{1,2})?(?![\d.])",
                   re.I)
KERNEL = re.compile(r"(?<![\d.])[1-9]\.\d{1,3}\.\d{1,3}-\d{1,4}(?:\.\d{1,3}){0,4}\.(?:el|fc|amzn)\d+"
                    r"(?:_\d+)?(?:uek)?(?:\.elrepo)?(?:\.(?:x86_64|aarch64|ppc64le|s390x))?(?![\w.])")
BUILD = re.compile(r"(?<![\d.])\d{1,2}(?:\.\d{1,3}){1,2} \(?(?=\d{1,3}(?:[A-Z]\d|\.\d))")

# --- what is refused --------------------------------------------------------------------------------------------------

_CUT = r"[\W_]{1,3}"   # what cuts an address into its parts: any sign, or three
_END = r"(?!\d)"
# an address written plain, in any field: four numbers cut the same way (6.8.0-45 is a version), or its net
IPV4 = re.compile(rf"(?<!\d)\d{{1,3}}({_CUT})\d{{1,3}}\1\d{{1,3}}\1(?:\d{{1,3}}{_END}|x(?![a-z]))", re.I)
UNFIT = re.compile("|".join((
    rf"(?<!\d)(?:192{_CUT}168|172{_CUT}(?:1[6-9]|2\d|3[01])|169{_CUT}254){_END}",   # the start of a private one
    rf"(?<![0-9a-z])100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]){_END}",
    rf"[0-9a-f]{{1,2}}({_CUT})[0-9a-f]{{1,2}}(?:\1[0-9a-f]{{1,2}}){{4}}",   # a MAC by pairs, cut the same way,
    rf"[0-9a-f]{{2}}(?:{_CUT}[0-9a-f]{{2}}){{5}}",                          # or each time another
    r"(?<![0-9a-f])(?=[0-9a-f]*\d)[0-9a-f]{12,}",                            # bare (enx02005e...), a digest
    r"(?<![0-9a-z])fe80(?![0-9a-z])",                                       # IPv6: fe80--1, 2001-db8--1, its groups
    # (db__01 is a name)
    r"(?<![0-9a-z])(?![a-f]{1,3}__\d{1,2}(?![0-9a-z_-]))"
    r"(?=[0-9a-f_-]*\d)(?:[0-9a-f]{1,4}[_-])+[_-](?:[0-9a-f]{1,4}(?:[_-][0-9a-f]{1,4})*)?"
    r"(?![0-9a-z])",
    r"(?<![0-9a-z])(?=[0-9a-f_-]*\d)[0-9a-f]{1,4}(?:[_-][0-9a-f]{1,4}){4,}(?![0-9a-z])",
    # the serial Dell prints on a part: a country, the part, who made it, when, its number
    r"(?<![0-9a-z])[a-z]{2}-?0[0-9a-z]{5}-[0-9a-z]{5}-[0-9a-z]{3}-[0-9a-z]{4}(?![0-9a-z])",
    rf"(?<!\d)\d{{7,}}{_END}",                                              # a serial, an account or a phone number
    r"(?<!\w)(?:\w(?:[\w-]*\w)?\.+)+[^\W\d_][\w-]*\w(?!\w)",                # a host name with its domain, a file name
)), re.I)
SIXES = re.compile(rf"[0-9a-f]{{6}}{_CUT}[0-9a-f]{{6}}", re.I)   # a MAC by sixes
FOURS = re.compile(rf"[0-9a-f]{{4}}({_CUT})[0-9a-f]{{4}}\1[0-9a-f]{{4}}", re.I)   # a MAC by fours, a cut IPv6 address
# a product key, in groups of four or five; a part number written in groups of its own
KEY = re.compile(r"(?<![0-9a-z])[0-9a-z]{4,5}(?:[ -][0-9a-z]{4,5}){3,}(?![0-9a-z])", re.I)
PART = re.compile(r"(?<![0-9A-Za-z])[0-9A-Z]{2,7}(?:-[0-9A-Z]{2,7}){3,}(?![0-9A-Za-z])")
RUN = re.compile(r"[0-9A-Za-z]{16,}")   # one run of letters and digits: a token or a long serial, or a long name
LONG = re.compile(r"(?<![\w+-])(?=[\w+-]*\d)[\w+-]{20,}(?![\w+-])")   # one word: a token of a URL-safe alphabet?
_TURN = re.compile(r"[a-z](?=[A-Z])")
_CHANGE = re.compile(r"[a-z](?=[A-Z0-9])|[A-Z](?=[0-9])|[0-9](?=[A-Za-z])")   # a capital and its word are no change
# « 24-port 10G » is a switch: a speed is no port number, nor is the count of the ports before the word
_SPEED = r"(?!\W?\d+(?:\.\d+)? ?(?:[GM](?:(?![a-z])|b(?!ox)|e(?![a-z])|base)|gig))"
_COUNT = r"(?<!(?<![\w-])\d[ -])(?<!(?<![\w-])\d\d[ -])"
_NO = r"(?:[ _-]?(?:numbers?|num|nos?|nr|is)(?![a-z]))*"
# serial-console-1 and port-mirror-1 are machines: a word joined to the label, then its own count and no other number
_NAME = r"(?![_-](?!tcp|udp)(?-i:[a-z]{2,})[_-]?0?\d(?![0-9a-z_-]|.*\d))"
LABELS = re.compile("|".join((   # a value said by its label, the common ones in English and in French
    r"(?:passw(?:or)?ds?|mots?[ _-]de[ _-]passe)\d?(?![a-z])[\W_]*\w",
    r"(?<![0-9a-z])(?:passphrase|passcode|pwd|mdp|psk|creds?|(?:api|access|private|ssh|wifi)[ _-]?keys?"
    r"|user[ _-]?names?)(?![0-9a-z])[\W_]*\w",
    # user ada, token (abc); a role written user-portal, login_node or token-server1 passes, token-h4x0r2 does not
    r"(?<![0-9a-z])(?:logins?|users?|tokens?|jetons?|secrets?|accounts?|credentials?|utilisateurs?|comptes?"
    r"|identifiants?)[ ,(\[+]+['’]?\w",
    r"(?<![0-9a-z])(?:tokens?|jetons?|secrets?)[\W_]+(?![a-z]{3,}\d{1,2}(?![0-9a-z]))(?=[a-z]*\d)(?=\d*[a-z])"
    r"[0-9a-z]{4,}",
    r"(?<![0-9a-z])(?:serials?|n(?:um(?:[ée]ros?)?|os?)?[ ._-]{0,2}(?:de[ _-])?s[ée]rie|s[ ._-]?n|uuid"
    rf"|service[ _-]?tags?|asset[ _-]?tags?){_NO}(?![0-9a-z]){_NAME}[\W_]*[\w.-]*\d",
    rf"(?<![0-9a-z]){_COUNT}ports?(?: ?(?:tcp|udp|open|on)(?![a-z]))?{_NO}(?![0-9a-z]){_NAME}{_SPEED}[\W_]*"
    r"[\w.-]*\d",
    # « 8 port 8006 » is one too; « 24-port 1000BASE-T », « 48-port 2960X » and « 2-port 530FLR » are a speed and models
    rf"(?<![0-9a-z])ports?(?: ?(?:open|on)(?![a-z]))?{_NO}{_SPEED}[\W_]+\d{{2,5}}"
    r"(?!\d|[a-z]{1,2}(?![a-z])|base|flr|sfp)",
    r"(?<![0-9a-z])ports?\d{2,}|(?<![0-9a-z])(?:pin|otp)[\W_]+\d{4,}",
    r"(?<![0-9a-z])(?:tcp|udp|ssh|https?|rdp|vnc|ftp|telnet|smtp|snmp)(?: \d{2,5}|[\W_]+\d{3,5})(?!\d)",
)), re.I)
# outside a version, where 24.10.0.2 may be one and 10.0.0 is
LOOSE_IPV4 = re.compile(rf"(?<!\d)\d{{1,3}}(?:{_CUT}\d{{1,3}}){{3}}{_END}")
RELEASE = re.compile(r"(?<![\d.])\d{1,2}\.\d{1,3}\.\d{1,3}[-_]\d{1,3}(?![\d.])")   # 6.8.0-45, 24.7.10_2: a revision
STAMP = re.compile(r"(?<!\d)20\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d)")   # a version named after its day
NET = re.compile(r"(?<![\d.])(?<!\bOS )(?<!\bmacOS )(?<!\bOS X )"   # macOS 10.15.7 is a system
                 r"10(?:[._-](?:\d{1,3}|x)){2,}(?![0-9a-z]|\.\d)"
                 r"|\d\.\d{1,3} ?/ ?\d{1,2}(?![\d.]| ?G)", re.I)


def _plain(c: str) -> bool:
    """A character of a plain word: an ASCII letter or digit, another Latin letter (Réseau), or :data:`PUNCTUATION`.
    Letters that only look like a colon, a slash or a dot (U+02D0, U+01C0, U+A78F) have no case, and are none."""
    return (c in PUNCTUATION or c.isascii() and c.isalnum()
            or unicodedata.category(c) in ("Lu", "Ll") and unicodedata.name(c, "").startswith("LATIN "))


def _fours(text: str) -> bool:
    """Three groups of four hexadecimal digits: an address when a digit is there, and either a letter or a cut that no
    list of numbers has (``3090 4080 4090`` are three cards)."""
    return any(re.search(r"\d", m[0]) and (re.search(r"[a-f]", m[0], re.I) or m[1] in ".-_")
               for m in FOURS.finditer(text))


def _dug(group: str) -> bool:
    """Whether a group of a key holds a digit as a key does: not a word and its number (``node2``, ``SXM4``), a model
    (``a100``), a count (``0012``) or a capacity (``80GB``)."""
    return bool(re.search(r"\d", group)) and not re.fullmatch(r"[A-Za-z]{2,}\d{1,2}|[a-z]\d{3}|0\d{3}|\d+[GT]B?", group)


def _key(text: str, hardware: bool) -> bool:
    """A key in four groups of four or five or more: digits in two groups, or in one when all is upper case (a name such
    as ``prod-gpu01-rack2-lyon`` is none); cut by spaces, upper case with letters and digits that take turns (``610M
    710M 810M 820M`` are four cards). Or a part number of sixteen characters or more, digits in three of its groups, in
    five where a model is written (``CCR2216-1G-12XS-2XQ``)."""
    for m in KEY.finditer(text):
        groups = re.split(r"[ -]", m[0])
        dug = sum(map(_dug, groups))
        if " " in m[0]:
            if m[0].isupper() and dug >= 3 and sum(len(_CHANGE.findall(g)) for g in groups) > len(groups):
                return True
        elif dug >= 2 or dug and m[0].isupper():
            return True
    return any(len(m[0]) >= 16 and len(re.findall(r"\d[^-]*(?:-|$)", m[0])) >= (5 if hardware else 3)
               for m in PART.finditer(text))


def _token(text: str) -> bool:
    """A long word that is no name: letters and digits that take turns (``kubernetesworker01`` takes one), upper case
    with a digit inside it, or capitals in the middle of it again and again."""
    return (any(len(_CHANGE.findall(m[0])) >= 4
                or m[0].isupper() and re.search(r"\d", m[0]) and not re.fullmatch(r"[A-Z]+\d{1,3}", m[0])
                for m in RUN.finditer(text))
            or any(len(_TURN.findall(m[0])) >= 2 and len(_CHANGE.findall(m[0])) >= 5 for m in LONG.finditer(text)))


def _said(text: str, hardware: bool) -> bool:
    return bool(IPV4.search(text) or UNFIT.search(text) or LABELS.search(text) or _fours(text)
                or any(re.search(r"\d", m[0]) for m in SIXES.finditer(text))
                or _key(text, hardware) or _token(text) or secretscan.find(text))


def _series(m: re.Match) -> str:
    """Model numbers cut by slashes are taken away where no four of them that follow each other could be an address,
    whose numbers stop at 255."""
    numbers = [int(n) for n in re.findall(r"\d{3}", m[0])]
    return " " if all(max(numbers[i:i + 4]) > 255 for i in range(max(1, len(numbers) - 3))) else m[0]


def _branded(m: re.Match) -> str:
    return f"{m[1]} " if re.search(r"[A-Z0-9]", m[1] + m[2]) else m[0]


def unfit(text: str, kind: str = WORD) -> bool:
    """Whether ``text`` may hold what never leaves the read project (the module's docstring), in a field of ``kind``."""
    text = CLOCK.sub("", text)
    cut = text
    if kind in (SYSTEM, VERSION):   # a revision, a build or a kernel is no fourth number
        text = KERNEL.sub(" ", MACOS.sub(" ", text) if kind == SYSTEM else text)
        cut = BUILD.sub(" ", RELEASE.sub(" ", text))
    elif kind == HARDWARE and BRAND.search(text):
        if LABELS.search(text):   # « Core switch (ports 443/830) » holds no series of cards
            return True
        cut = text = SERIES.sub(_series, text)
    if LOOSE_IPV4.search(cut) or kind != VERSION and NET.search(text):   # before a slash is taken away
        return True
    text = STAMP.sub(" ", text) if kind == VERSION else text
    text = NAMED.sub(" ", text)
    if kind == HARDWARE:
        text = MODELS.sub(lambda m: (m[1] or "") + " ", text)
        text = BRANDED.sub(_branded, text) if BRAND.search(text) else text
    if not all(map(_plain, text)):
        return True
    bare = re.sub(r"[()\[\]]", "", text)
    return _said(text, kind == HARDWARE) or bare != text and _said(bare, kind == HARDWARE)


# --- a path of the file, by its names ---------------------------------------------------------------------------------

PATH_WORDS = frozenset(   # one word of a name, in the singular and without its number
    "ip ipv mac sn sno serno port pass pw user uid ciuser login account key url uri endpoint ssh broadcast gateway "
    "uuid guid fqdn psk pwd pin credential cred auth authkey community mdp utilisateur identifiant compte "
    "jeton".split())
PATH_PARTS = ("serial", "addr", "passw", "passphrase", "passcode", "token", "secret", "credential", "apikey", "sshkey",
              "username", "loginname", "accountname", "userid", "servicetag", "svctag", "servicecode", "assettag",
              "assetid", "productkey", "numserie", "numeroserie", "noserie", "nserie",
              "motpasse")   # in a word, or in two that follow each other


def _words(name: str) -> list[str]:
    """The words of one name of a path: ``net.MACAddress`` is mac and address, ``externalIPs`` external and ips."""
    name = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))   # numéro
    name = re.sub(r"IPv([46])", r" ip\1 ", name)
    name = re.sub(r"mac[ _-]?os", "macos", name, flags=re.I)
    name = re.sub(r"([A-Z]{2,})s(?![a-z])", lambda m: f" {m[1].lower()}s ", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name))
    return [w for w in re.split(r"[^a-z0-9]+", name.lower()) if w not in ("", "de", "du", "d")]


def unfit_path(path: str) -> bool:
    """Whether a path names what never leaves the read project, however it writes it: ``net.MACAddress``,
    ``hardware.serialnumber``, ``box.service_tag``, ``net.externalIPs``, ``box.s_n``."""
    for name in path.split("."):
        words = _words(name)
        pairs = [a + b for a, b in zip(words, words[1:], strict=False)]
        singular = {x for w in words for x in (w, w.removesuffix("s"), w.rstrip("0123456789").removesuffix("s"))}
        if singular & PATH_WORDS or "sn" in pairs or any(part in w for part in PATH_PARTS for w in words):
            return True
        if any(p.removesuffix("s") in PATH_PARTS for p in pairs):   # service_tag; quad_drive holds no « addr »
            return True
    return False
