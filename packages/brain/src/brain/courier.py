"""The courier: messages left on one branch of the planning repo's remote by a writer that holds no machine key, a
Claude project in the cloud for one (wi-brain-projects-courier), read beside the seat stream by ``brain msg``; and the
messages a machine leaves there for a project, which reads no other branch.

**Off until declared.** config.json ``coordination.courier`` (owner-only)::

  "coordination": {"courier": {"branch": "claude/projects", "folder": "courier", "projects": "projects"}}

``branch`` is a branch of the stream's remote (``coordination.stream.remote``), never a machine's (``machines/*``);
``folder`` its top folder (``courier`` by default); ``projects``, optional, the top folder of the same branch that holds
one folder per project, by which :func:`projects` knows them. This engine reads that branch, and writes there one new
file per message to a project (:func:`send`), never another file.

**The file, ``brain.courier/v1``.** One message per file, ``<folder>/messages/<id>.md``, written once: a first line
``<!-- brain.courier/v1 {JSON} -->``, a blank line, ``# <subject>``, a blank line, then the body, so the code host
shows it as a page. The JSON holds ``v`` (1), ``id`` (brain.msg's shape, the writing project in the machine's place,
the file's own name), ``at``, ``from`` (``{agent, client, project}``, or ``{agent, client, machine}`` for a machine,
which writes to projects alone: to a machine or the owner it signs), ``to`` (``{kind, id}``: ``project``,
``machine``; ``owner`` without an id), ``kind`` (``note``, ``question``, ``answer``), ``subject`` and ``reply_to``. What
the projects write beside, ``<folder>/states/<id>/<project>.json``, is their own reading, never a message's state here.

**What it is worth.** Nothing here is signed or sealed: a file proves only that its writer may push to the remote. So
a message of the courier never mixes with the signed ones (:data:`SIG`, said by every reader): it takes no id a signed
line holds, its answer moves no state, the SessionStart notice leaves it out, and its headers and its body go through
the same screen (brain.msgguard) as any other. Its state here is what the machines' own signed status lines say
(``brain msg ack``).
"""

from __future__ import annotations

import json
import re

from . import stream

V = 1
SIG = "courier"                        # brain.msg.Message.sig of a message of the courier: not signed, said so
KINDS = ("note", "question", "answer")
TO_KINDS = ("project", "machine", "owner")   # owner takes no id
FIELDS = ("v", "id", "at", "from", "to", "kind", "subject", "reply_to")   # the first line's keys
FROM = ("agent", "client", "project", "machine")   # ``from``'s keys: a project or a machine, never both
REF = "refs/brain-courier/inbox"       # the local mirror of the branch, apart from the machines' (stream.MIRROR)
FOLDER = "courier"
ID_TIME, ID_TAIL = 20, 7                # an id's time and its last hex, each with its dash (brain.msg.ID_RE)
FILE_MAX = 300_000                     # bytes: a body of brain.msg.BODY_MAX characters and its headers fit
HEAD = re.compile(r"<!-- brain\.courier/v(\d+) (\{.*\}) -->")
BRANCH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*")
FOLDER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
PROJECT_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
PUSHES = 5                             # tries of a push another writer got ahead of
AT_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def settings(cfg_data: dict | None) -> tuple[str, str]:
    """(the branch, the folder) config.json declares; ('', '') when it declares none or one that cannot be read."""
    coord = cfg_data.get("coordination") if isinstance(cfg_data, dict) else None
    c = coord.get("courier") if isinstance(coord, dict) else None
    if not isinstance(c, dict):
        return "", ""
    branch, folder = c.get("branch"), c.get("folder", FOLDER)
    if not isinstance(branch, str) or not BRANCH_RE.fullmatch(branch) or ".." in branch \
            or branch.split("/")[0] == stream.PREFIX or any(p.endswith((".lock", ".")) for p in branch.split("/")):
        return "", ""
    return (branch, folder) if isinstance(folder, str) and FOLDER_RE.fullmatch(folder) else ("", "")


def fetch(st: stream.Store, cfg_data: dict | None, timeout: float = 60) -> str:
    """The courier's branch into its mirror; why it could not be read ('' when it was, or when none is declared). The
    mirror stays as the last fetch left it on a failure."""
    branch, _ = settings(cfg_data)
    if not branch or not st.sync:
        return ""
    r = stream.git(st.repo, "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", st.url,
                   f"+refs/heads/{branch}:{REF}", timeout=timeout)
    return "" if r.returncode == 0 else (f"the courier's branch {branch} could not be read "
                                         f"({stream._last(r.stderr) or 'git fetch'}): the last fetch stands")


def parse(raw: bytes, name: str) -> dict | None:
    """The message of the file ``name`` (its id) as a brain.msg record, its body in clear; None when it does not
    follow the format (a newer ``v`` too). Only the fields above are taken: a file cannot bring a seat, a thread, a
    seal or a signature of its own."""
    from . import msg
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n") if len(raw) <= FILE_MAX else ""
    except UnicodeDecodeError:
        return None
    lines = text.split("\n", 4)
    m = HEAD.fullmatch(lines[0])
    if not m or len(lines) < 5 or int(m[1]) != V:
        return None
    try:
        h = json.loads(m[2])
    except (ValueError, RecursionError):
        return None
    frm, to = h.get("from"), h.get("to")
    by = "machine" if isinstance(frm, dict) and "machine" in frm else "project"
    writer = frm.get(by) if isinstance(frm, dict) else None
    if (h.get("v") != V or h.get("id") != name or not msg.ID_RE.fullmatch(name) or h.get("kind") not in KINDS
            or not isinstance(writer, str) or not PROJECT_RE.fullmatch(writer)
            or name[ID_TIME:-ID_TAIL] != writer   # a message's id, not a node's: the writer in the machine's place
            or not isinstance(h.get("at"), str) or not AT_RE.fullmatch(h["at"])
            or not isinstance(h.get("subject"), str) or not 0 < len(h["subject"]) <= msg.SUBJECT_MAX
            or not isinstance(to, list) or not to or not all(_recipient(r) for r in to)
            or (by == "machine" and any(r["kind"] != "project" for r in to))):   # to these a machine signs its line
        return None
    body = lines[4].rstrip("\n")
    if len(body) > msg.BODY_MAX:
        return None
    rec = {"v": msg.V, "id": name, "at": h["at"], "kind": h["kind"], "subject": h["subject"], "body": body,
           "from": {"agent": str(frm.get("agent") or ""), "client": str(frm.get("client") or ""), "seat": "",
                    by: writer},
           "to": [{k: r[k] for k in ("kind", "id") if k in r} for r in to]}
    if isinstance(h.get("reply_to"), str) and msg.ID_RE.fullmatch(h["reply_to"]):
        rec["reply_to"] = h["reply_to"]
    return rec if msg.utf8_ok(rec) else None


def _recipient(r) -> bool:
    if not isinstance(r, dict):
        return False
    if r.get("kind") not in TO_KINDS:
        return False
    return r["kind"] == "owner" or (isinstance(r.get("id"), str) and bool(PROJECT_RE.fullmatch(r["id"])))


def records(st: stream.Store, cfg_data: dict | None) -> tuple[list[dict], int]:
    """(the messages of the courier's mirror, how many files do not follow the format); none once it is no longer
    declared, whatever the mirror still holds."""
    branch, folder = settings(cfg_data)
    out, skipped = [], 0
    if not branch:
        return out, skipped
    prefix = f"{folder}/messages/"
    for path, blob in stream.blobs(st, REF, prefix):
        name = path[len(prefix):]
        rec = parse(blob or b"", name[:-3]) if name.endswith(".md") and "/" not in name else None
        if rec is None:
            skipped += 1
        else:
            out.append(rec)
    return out, skipped


def projects(st: stream.Store, cfg_data: dict | None) -> list[str]:
    """The Claude projects this machine knows, by name: the folders under ``projects`` on the courier's branch, and
    those that wrote or were written to; [] when no courier is declared."""
    if not settings(cfg_data)[0]:
        return []
    top = cfg_data["coordination"]["courier"].get("projects")
    found = set()
    if isinstance(top, str) and FOLDER_RE.fullmatch(top):
        r = stream.git(st.repo, "ls-tree", "-d", "--name-only", REF, "--", f"{top}/")
        found |= {ln.rsplit("/", 1)[-1] for ln in r.stdout.splitlines()} if r.returncode == 0 else set()
    for rec in records(st, cfg_data)[0]:
        found |= {rec["from"].get("project") or ""} | {r["id"] for r in rec["to"] if r["kind"] == "project"}
    return sorted(p for p in found if PROJECT_RE.fullmatch(p))


def build(who, to: list[dict], kind: str, subject: str, body: str, reply_to: str = "",
          cfg_data: dict | None = None) -> dict:
    """The message of this machine to one or more projects, checked and scanned like a signed one (brain.msg.build),
    its text in clear. MsgError for what the format or the guards refuse."""
    from . import msg
    subject, body = " ".join(str(subject or "").split()), (body or "").replace("\r\n", "\n").strip()
    if not to or not all(_recipient(r) and r["kind"] == "project" for r in to):
        raise msg.MsgError("the courier takes a message to Claude projects alone (--to project:NAME, in lower case)")
    if kind not in KINDS:
        raise msg.MsgError(f"kind {kind!r}: the courier takes one of {', '.join(KINDS)}")
    if not 0 < len(subject) <= msg.SUBJECT_MAX:
        raise msg.MsgError(f"a message has a subject of {msg.SUBJECT_MAX} characters at most")
    if not body or len(body) > msg.BODY_MAX:
        raise msg.MsgError(f"a message to a project has a text of {msg.BODY_MAX} characters at most")
    msg.refuse_text(subject, body, cfg_data)
    t = msg.now()
    rec = {"v": V, "id": msg.new_id(who.machine, t), "at": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "from": {"agent": who.agent, "client": "brain", "machine": who.machine}, "to": [dict(r) for r in to],
           "kind": kind, "subject": subject, **({"reply_to": reply_to} if reply_to else {}), "body": body}
    if parse(render(rec), rec["id"]) is None:   # what its own reader would skip is never sent
        raise msg.MsgError("refused: the message does not follow brain.courier/v1; nothing written")
    return rec


def render(rec: dict) -> bytes:
    """The file of a message: its first line, its title, its text."""
    head = json.dumps({k: rec[k] for k in FIELDS if k in rec}, ensure_ascii=False, sort_keys=True)
    head = head.replace(">", "\\u003e")   # a « --> » would close the comment
    return f"<!-- brain.courier/v{V} {head} -->\n\n# {rec['subject']}\n\n{rec['body']}\n".encode()


def send(st: stream.Store, rec: dict, cfg_data: dict | None) -> None:
    """The message pushed to the courier's branch as one new file, over the branch's latest state (another writer's
    push is fetched and the file laid over it: each has its own, so nothing conflicts). StreamError when it did not
    leave: nothing waits here, unlike a signed line."""
    branch, folder = settings(cfg_data)
    if not branch or not st.sync:
        raise stream.StreamError("no courier here: config.json coordination.courier names no branch" if not branch else
                                 "the stream does not sync (coordination.stream.sync): not sent")
    why = ""
    for _ in range(PUSHES):
        if failed := fetch(st, cfg_data):
            raise stream.StreamError(f"not sent: {failed}")
        new = stream._commit(st, [stream.tip(st, REF)], {f"{folder}/messages/{rec['id']}.md": render(rec)},
                             f"courier: {rec['from']['machine']}, message {rec['id'][-6:]}")
        r = stream.git(st.repo, "push", "--quiet", st.url, f"{new}:refs/heads/{branch}", timeout=60)
        if r.returncode == 0:
            stream.git(st.repo, "update-ref", REF, new)
            return
        why = stream._last(r.stderr) or "git push"
    raise stream.StreamError(f"not sent: the courier's branch {branch} did not take it ({why})")
