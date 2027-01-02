"""``brain graphs search --meaning QUESTION`` and ``brain graphs meaning``: « do we already have something that does X?
», asked as a sentence, in the owner's language, over the features, specs, ADRs and DDRs of the stores ``brain graphs
search`` reads (wi-brain-feature-vectors; docs/graphs.md, « Searching by meaning »).

**Two arms, fused.** Words: any word of the question (a prefix each, accents folded, the French and English words that
say nothing left out), ranked by BM25. Meaning: the question and every passage turned into vectors by a small
multilingual model that runs on this machine, a document scored by its best passage. Reciprocal rank fusion joins the
two, **within each kind**: the answer is the best few features, then specs, ADRs and DDRs, never one list where the
longest texts crowd the others out.

**What is read.** A feature: its title and the props that are prose. A spec: its whole document. An ADR: its whole
entry, in the log or in its own file. A DDR: what its node holds (its title, recommendation and answer), never its
record. A text is read only through its node's anchor, inside the store's own checkout, a Markdown file, and only when
it is classed no stricter than the store (:class:`Rules`: its declared class, private without one, and the class floor
of every project whose folder holds it), and of no project of the personal sphere unless the store is; otherwise the
node's own words stand alone.

**The index** is a file of its own beside the other searches'
(``<BRAIN_HOME>/cache/graphs-search/index-meaning.sqlite``), under the same lock and the same rules (brain.graphsearch):
a sealed store is never indexed, a store that turns sealed or goes away has its rows and its vectors scrubbed, a
confidential one is searched only with ``--confidential``. A vector gives back part of its text: it is classed as its
text, and a document whose class now forbids it leaves the file at the next search, of any project. A changed store
costs its node files read again, and of its documents those that changed: a node whose text did not change keeps its
rows, a passage whose words did not its vector.

**A search uses no network.** The model is never fetched by one, and the telemetry onnxruntime's own builds send by
default is turned off before it is loaded (:func:`_runtime`). ``brain graphs meaning`` says what is missing and
``--apply`` fetches the pinned files (:data:`MODEL`, each checked against its sha256) beside the index and encodes every
passage; nothing of the owner's leaves the machine. It needs the extra ``meaning`` (onnxruntime, tokenizers, numpy).
Without the extra or the model the search answers with the words alone and says so; a search that finds a few new
passages encodes them first (:data:`SEARCH_SECONDS` at most), and says how many are left.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
from functools import lru_cache
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import classes, graphs, graphsearch, paths, projects, scopes

ENGINE = graphsearch.MEANING   # the index's file, and the JSON's ``engine`` when both arms ran
WORDS = "words"                # the JSON's ``engine`` when the words ran alone
EXTRA = "meaning"              # the pip extra
KINDS = ("Feature", "Spec", "ADR", "DDR")   # the node types searched, in the answer's order
TABLES = ("nodes", "passages", "docs", "files")     # what holds a store's rows
LIMIT = 5              # hits of each kind
MAX_TOKENS = 128       # what the model reads of a text
PASSAGE_TOKENS = 100   # a passage's size with its title, in tokens as _cost estimates them: under MAX_TOKENS in truth
TITLE_TOKENS = 30      # the title's part of it
RRF_K = 60             # reciprocal rank fusion's constant, the literature's
DEPTH = 50             # how deep each arm is read
WEIGHTS = (4.0, 3.0, 1.0)   # bm25's: the id's words, the title, the body
BATCH = 32
SEARCH_SECONDS = 15.0  # the most a search spends encoding new passages
SNIPPET = 160          # characters of the passage a hit shows
SNIPPET_BEFORE = 6     # words shown before the first word of the question
MAX_FILE = 4 << 20     # a document past this size is not read
# props that are bookkeeping, not prose about what the node is
BOOKKEEPING = frozenset({"status_pr", "status_merged", "module", "module_reason", "module_source", "module_moved",
                         "modules_secondary", "public_title", "public_id", "domain", "value", "repo"})
STOP = frozenset("""
a ai as au aux avec avait avais avons ce ces cet cette ca c d dans de des du deja donc elle elles en es est et etait
eu fait faire fois il ils j je jour l la le les leur lui m ma mais me mes moi mon n ne nos notre nous on ont ou par pas
pour pourquoi qu quand que quel quelle quelles quels qui quoi s sa sans se ses si son sont sur t ta te tes toi ton tu
un une va vers vos votre vous y comment chose quelque
about an and any are at be been but by can could decide decided did do does for from get had has have he her him his
how i if in into is it its made my not of or our she should so some something that the their them then there they
this to up us was we were what when where which who why will with would you your day already
""".split())


class ModelError(graphsearch.SearchError):
    """The model cannot be fetched, is not the pinned one, or does not load."""


# --- the model --------------------------------------------------------------------------------------------------------

MODEL = {
    "name": "paraphrase-multilingual-MiniLM-L12-v2",
    "repo": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "revision": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    "licence": "Apache-2.0",
    "files": {   # the path in the repository -> (sha256, size); 8-bit weights, for any x86 or ARM processor
        "tokenizer.json": ("2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8", 9081518),
        "onnx/model_quint8_avx2.onnx": ("98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f", 118453870),
    },
}
URL = "https://huggingface.co/{repo}/resolve/{revision}/{file}"


def model_dir() -> Path:
    return paths.brain_home() / "cache" / graphsearch.DIR / f"{MODEL['name']}-{MODEL['revision'][:12]}"


def _names() -> list[str]:
    return [f.rsplit("/", 1)[-1] for f in MODEL["files"]]


def extra_missing() -> list[str]:
    """The extra's modules this Python lacks (found, never imported: a plan stays fast)."""
    from importlib.util import find_spec
    return [m for m in ("numpy", "onnxruntime", "tokenizers") if find_spec(m) is None]


def install() -> str:
    """The command that installs the extra's packages, each by its hash, from this engine's own lock: the checkout's
    file when the engine runs from one, else its release's. Never by the name brain: on PyPI it is somebody else's
    package."""
    import sys

    from . import __version__, depslock
    package = Path(__file__).resolve().parents[2]
    own = package / "locks" / f"{EXTRA}.txt"
    lock = (f'"{own}"' if own.is_file() and (package / "pyproject.toml").is_file()
            else depslock.RAW.format(repo="RoJLD/brain", ref=f"v{__version__}", group=EXTRA))
    return f'"{sys.executable}" -m pip install --require-hashes -r {lock}'


def _local(file: str) -> Path:
    return model_dir() / file.rsplit("/", 1)[-1]


def model_missing() -> list[str]:
    """The model's files not there, or not of their pinned size: what a search asks, at no cost."""
    return [f for f, (_, size) in MODEL["files"].items()
            if not _local(f).is_file() or _local(f).stat().st_size != size]


def model_wrong() -> list[str]:
    """The model's files to fetch: the missing ones, and those whose sha256 is not the pinned one (a file damaged on
    the disk): what ``brain graphs meaning`` asks."""
    missing = model_missing()
    return [f for f, (want, _) in MODEL["files"].items() if f in missing or _sha256(_local(f)) != want]


def _sha256(path: Path) -> str:
    got = hashlib.sha256()
    try:
        with path.open("rb") as f:
            while chunk := f.read(1 << 20):
                got.update(chunk)
    except OSError:
        return ""
    return got.hexdigest()


def fetch(files: list[str], out=None) -> None:
    """The model's ``files`` fetched at the pinned revision, each written aside, checked against its sha256, then
    renamed into place: a file that is not the pinned one is never kept."""
    import urllib.request
    folder = model_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for file in files:
        want, size = MODEL["files"][file]
        name = file.rsplit("/", 1)[-1]
        tmp = folder / f"{name}.{os.getpid()}.tmp"
        if out:
            out(f"fetching {name} ({_mb(size)}) from huggingface.co")
        url = URL.format(repo=MODEL["repo"], revision=MODEL["revision"], file=file)
        got = hashlib.sha256()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "brain"})
            with urllib.request.urlopen(request, timeout=60) as resp, tmp.open("wb") as f:
                read = 0
                while read <= size and (chunk := resp.read(1 << 20)):   # never more than the pinned size and a chunk
                    read += len(chunk)
                    got.update(chunk)
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())   # on the disk before its name is: a power cut leaves no file of zeros
            if got.hexdigest() != want:
                raise ModelError(f"brain graphs meaning: {name} is not the pinned file (its sha256 differs): not kept")
            os.replace(tmp, folder / name)
        except OSError as exc:
            raise ModelError(f"brain graphs meaning: {name} cannot be fetched ({graphs._one(exc)})") from None
        finally:
            tmp.unlink(missing_ok=True)


def _runtime():
    """onnxruntime, its telemetry off. Its official builds send events and a device identifier to Microsoft by default
    (its docs/Privacy.md): the variable, read when it loads, keeps the sender and the identifier from being made, and
    the call covers the Windows builds that trace events and ignore the variable."""
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    return onnxruntime


class Encoder:
    """Texts to unit vectors: the model's token vectors averaged over the real tokens, on this machine's processor."""

    def __init__(self) -> None:
        folder = model_dir()
        try:
            onnxruntime = _runtime()
            import tokenizers
            self.tokenizer = tokenizers.Tokenizer.from_file(str(folder / "tokenizer.json"))
            self.tokenizer.enable_truncation(MAX_TOKENS)
            self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
            options = onnxruntime.SessionOptions()
            options.log_severity_level = 3
            model = next(n for n in _names() if n.endswith(".onnx"))
            self.session = onnxruntime.InferenceSession(str(folder / model), options,
                                                        providers=["CPUExecutionProvider"])
        except Exception as exc:   # a library's own error, whatever it is: said, and the words answer alone
            raise ModelError(f"the model does not load ({graphs._one(exc)})") from None
        self.inputs = {i.name for i in self.session.get_inputs()}

    def __call__(self, texts: list[str]):
        import numpy as np
        got = self.tokenizer.encode_batch(texts)
        mask = np.array([e.attention_mask for e in got], dtype="int64")
        feed = {"input_ids": np.array([e.ids for e in got], dtype="int64"), "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask)}
        hidden = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
        pooled = (hidden * mask[:, :, None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
        return (pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)).astype("float32")


def _vectors(encode, texts: list[str]):
    """``encode(texts)``; a :class:`ModelError` whatever it raises: a search then answers by the words alone."""
    try:
        return encode(texts)
    except Exception as exc:
        raise ModelError(f"the model does not run ({graphs._one(exc)})") from None


def encoder():
    """(the encoder, '') or (None, why the words answer alone)."""
    fix = "brain graphs meaning says what to do"
    if lack := extra_missing():
        return None, f"words only: the extra {EXTRA} is not installed ({', '.join(lack)}): {fix}"
    if model_missing():
        return None, f"words only: the model is not on this machine: {fix}"
    try:
        return Encoder(), ""
    except ModelError as exc:
        return None, _words_only(exc)


def _words_only(exc: ModelError) -> str:
    return f"words only: {exc}: brain graphs meaning --apply checks the model's files and fetches a wrong one again"


# --- the texts --------------------------------------------------------------------------------------------------------

def fold(text: str) -> str:
    """No case, no accent: the words of a question and of a text compared alike."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return bare.replace("œ", "oe").replace("æ", "ae")


def asked(question: str) -> list[str]:
    """The question's words the index is asked for, once each; all of them when each one is a word that says nothing."""
    every = list(dict.fromkeys(graphsearch.terms(fold(question))))
    return [w for w in every if w not in STOP] or every


def _bases(store: Path, project_root: Path | None) -> list[Path]:
    """Where an anchor's path starts: the folders above the store, up to its checkout's top (the folder that holds
    ``.git``) or, outside git, its project's root; the nearest first. None when neither is above it."""
    store = store.resolve()
    top = next((d for d in store.parents if (d / ".git").exists()), None)
    if top is None and project_root is not None and store.is_relative_to(project_root.resolve()):
        top = project_root.resolve()
    return [] if top is None else [d for d in store.parents if d.is_relative_to(top)]


def _rooted(rel: str) -> bool:
    """An anchor's path that starts from a drive, a root or a network share, on any system: never resolved (on Windows
    that alone would open the share)."""
    win = PureWindowsPath(rel)
    return bool(win.drive or win.root or PurePosixPath(rel).root)


class Rules:
    """Which documents a store's index may hold: read once for a call. A document's class is the strictest of its
    declared store's (config.json ``classes.stores``, private without one) and of the class floor of every project whose
    folder holds it, as brain.jsonld ``store_class`` classes a store; a document of a project of the personal sphere
    is read for a store of that sphere only. Raises when one of them cannot be read: no document is read then."""

    def __init__(self, root: Path) -> None:
        from . import config, jsonld
        cfg = config.load(root)
        self.declared = jsonld.Declared(cfg)
        nodes, tree = classes.scope_nodes(cfg), scopes.load(cfg.root, cfg)
        self.sphere = scopes.personal_sphere(cfg.root, tree=tree)
        self.holders = []   # (a project's folder, its floor's rank, of the personal sphere)
        for p in projects.guarded(cfg.root):   # those the brain only reads or refuses to load too: a folder, a floor
            fl = classes.floor(cfg, p.name, nodes, tree)[0]
            self.holders.append((Path(p.root).resolve(), graphsearch._rank(fl) if fl else 0,
                                 scopes.personal(tree, tree.canonical(p.name))))
        self._under: dict[Path, tuple[int, bool]] = {}

    def key(self) -> list:
        """What the stamps hold of the rules: a document's class may change while no file of the store does."""
        return [[repr(s) for s in self.declared.stores], sorted([str(r), rank, own] for r, rank, own in self.holders),
                sorted(self.sphere.stores)]

    def _held(self, folder: Path) -> tuple[int, bool]:
        """(the strictest floor's rank, whether the personal sphere holds it) of the projects above ``folder``, there
        and in the other checkouts of its repo."""
        if folder not in self._under:
            places = [place for place, *_ in self.declared._folder(folder)]
            over = [(rank, own) for root, rank, own in self.holders if any(p.is_relative_to(root) for p in places)]
            self._under[folder] = max((r for r, _ in over), default=0), any(own for _, own in over)
        return self._under[folder]

    def may(self, path: Path, store: Path, cls: str) -> bool:
        """Whether the document at ``path`` (resolved) may be in the index for ``store``, of class ``cls``."""
        floor, personal = self._held(path.parent)
        if personal and not self.sphere.holds(store):
            return False
        held = self.declared.store_of(path)[1]
        own = held.cls if held is not None else "private"
        if own.startswith(classes.TENANT) and own != cls:   # every tenant ranks as confidential: another's never
            return False
        return max(floor, graphsearch._rank(own)) <= graphsearch._rank(cls)


class Texts:
    """The documents the nodes of one store are anchored at, read once each and only when they may be: ``seen`` holds
    each path asked for with its stat, taken before it is read, for the store's stamp."""

    def __init__(self, store: graphsearch.Store, root: Path | None, rules: Rules | None) -> None:
        self.store, self.rules = store, rules
        self.bases = _bases(store.path, root)
        self.seen: dict[str, list] = {}
        self._text: dict[Path, str] = {}
        self._entries: dict[Path, dict[str, str]] = {}

    def file(self, anchor: str) -> tuple[Path, list] | None:
        """(the Markdown file ``anchor`` names, its stat), inside the checkout and of a class the store may hold."""
        rel = anchor.partition("#")[0]
        if not rel.endswith(".md") or "\0" in rel or not self.bases or _rooted(rel):
            return None
        for base in self.bases:
            try:
                path = (base / rel).resolve()
            except (OSError, ValueError, RuntimeError):   # a name no system takes, a loop of links
                return None
            if not path.is_relative_to(self.bases[-1]):
                return None
            named = str(base / rel)   # remembered where it is not there too: the stamp moves when it comes
            stat = self.seen.setdefault(named, _stat(named))
            if path.is_file():
                fits = len(stat) > 1 and stat[1] <= MAX_FILE
                may = self.rules is not None and self.rules.may(path, self.store.path, self.store.cls)
                return (path, stat) if fits and may else None
        return None

    def read(self, path: Path) -> str:
        if path not in self._text:
            try:
                self._text[path] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                self._text[path] = ""
        return self._text[path]

    def entry(self, path: Path, nid: str, fragment: str) -> str:
        """An ADR's own entry: its section of a log that holds many, else its file's whole text."""
        from . import notes
        if path not in self._entries:
            self._entries[path] = {e["id"]: e["text"] for e in notes.adr_entries(self.read(path), "adr")}
        found = self._entries[path]
        if nid in found:
            return found[nid]
        return self.read(path) if not fragment or len(found) <= 1 else ""


def body_of(node: dict, path: Path | None, texts: Texts) -> str:
    """What a node says: the text of its document (``path``: one that may be read) for a spec and an ADR, else its own
    prose."""
    if path is not None:
        fragment = str(node.get("anchor") or "").partition("#")[2]
        got = texts.read(path) if node.get("type") == "Spec" else texts.entry(path, str(node["id"]), fragment)
        if got.strip():
            return " ".join(got.split())
    props = node.get("props")
    if isinstance(props, dict):
        props = {k: v for k, v in props.items() if k not in BOOKKEEPING}
    return " ".join(graphsearch.text(props).split())


@lru_cache(maxsize=1 << 16)
def _cost(word: str) -> int:
    """About how many tokens the model makes of ``word``, without its tokenizer (the index is built without the extra
    too): one for 4 letters, 2 digits or a sign; one for 2 letters of another alphabet than the Latin one, one for each
    character of a script that writes no spaces."""
    cost = 0
    for run in re.findall(r"[^\W\d_]+|\d+|[^\w\s]|_", word):
        high, size = ord(max(run)), len(run)
        cost += (size + 1) // 2 if run.isdigit() else size if high >= 0x2E80 or 0xE00 <= high < 0x1000 else (
            (size + 1) // 2 if high > 0x24F else (size + 3) // 4)
    return cost or 1


def _windows(words: list[str], room: int) -> list[str]:
    """The words in windows of ``room`` tokens at most (as :func:`_cost` counts them), every one in a window; a word
    longer than a window alone is cut."""
    out, part, used = [], [], 0
    for word in words:
        for piece in [word] if _cost(word) <= room else [word[i:i + room] for i in range(0, len(word), room)]:
            cost = _cost(piece)
            if part and used + cost > room:
                out.append(" ".join(part))
                part, used = [], 0
            part.append(piece)
            used += cost
    return [*out, " ".join(part)] if part else out


def _head(title: str) -> str:
    """The title's first words, above each passage."""
    return (_windows(title.split(), TITLE_TOKENS) or [""])[0]


def passages(title: str, body: str) -> list[str]:
    """The title alone, then the document in windows the model reads whole (:data:`PASSAGE_TOKENS`), each under its
    title; the end of a title longer than one is a passage of its own."""
    first, *more = _windows(title.split(), PASSAGE_TOKENS) or [""]
    head = _head(title)
    room = PASSAGE_TOKENS - sum(map(_cost, head.split())) - 1   # the full stop's
    return [first, *more, *(f"{head}. {w}" for w in _windows(body.split(), room))]


# --- the index --------------------------------------------------------------------------------------------------------

SECURE_DELETE = sqlite3.sqlite_version_info >= (3, 42)   # FTS5's own: a deleted row's words leave its segments at once


def create(con: sqlite3.Connection) -> None:
    """The index's own tables (brain.graphsearch ``_create`` adds the shared ones). ``passages.vec`` is null until the
    passage is encoded; ``docs`` says of each node what its rows were made from (``row``: its row of ``nodes``,
    ``sig``: the node and its document's stat, ``hash``: its text, ``path``: the document read, if one was); ``files``
    are the paths a store's documents were looked for at."""
    con.execute("CREATE VIRTUAL TABLE nodes USING fts5(store UNINDEXED, layer UNINDEXED, id UNINDEXED, type UNINDEXED, "
                "title UNINDEXED, name, head, body, tokenize='unicode61 remove_diacritics 2')")
    con.execute("CREATE TABLE passages (store TEXT, layer TEXT, id TEXT, type TEXT, n INTEGER, hash TEXT, text TEXT, "
                "vec BLOB)")
    con.execute("CREATE INDEX passages_store ON passages (store, type)")
    con.execute("CREATE INDEX passages_doc ON passages (store, id)")
    con.execute("CREATE INDEX passages_hash ON passages (hash)")
    con.execute("CREATE TABLE docs (store TEXT, id TEXT, row INTEGER, sig TEXT, hash TEXT, path TEXT, "
                "PRIMARY KEY (store, id))")
    con.execute("CREATE TABLE files (store TEXT, path TEXT)")


def _hash(text: str) -> str:
    return hashlib.sha256(f"{MODEL['revision']}\0{text}".encode()).hexdigest()


def _stat(path: str) -> list:
    try:
        st = os.stat(path)
        return [path, st.st_size, st.st_mtime_ns]
    except (OSError, ValueError):
        return [path]


def secure(con: sqlite3.Connection) -> None:
    """FTS5's secure-delete set on the index, at each opening: one made under an older SQLite takes it too."""
    if SECURE_DELETE and con.execute("SELECT 1 FROM nodes_config WHERE k = 'secure-delete'").fetchone() is None:
        with con:
            con.execute("INSERT INTO nodes(nodes, rank) VALUES ('secure-delete', 1)")


SWEPT = "swept"   # meta's key: the classes the whole index was last checked against


def sweep(root: Path, classify) -> str:
    """What a search by words does for this index, when there is one: what is read as forbidden in it leaves it. A store
    whose class cannot be read, or whose folder is away, waits for the next search by meaning, which fails closed: its
    vectors take minutes to make again. The documents are classed again only when a class moved. Another search that
    holds the index does this itself. '' or what went wrong: never the end of a search that does not read it."""
    if not graphsearch.index_path(ENGINE).is_file() or not graphsearch.fts5_available():
        return ""
    try:
        with graphsearch.opened(ENGINE, 0.0) as con:
            index = Index(con, root, [])
            seen = {key: classify(Path(key), project or "", overlay=True)[0]
                    for key, project in con.execute("SELECT key, project FROM stores ORDER BY key").fetchall()
                    if Path(key).is_dir()}
            seen = {key: cls for key, cls in seen.items() if not isinstance(cls, graphsearch.Unread)}
            for key in [k for k, cls in seen.items() if graphsearch._rank(cls) >= classes.RANK[graphsearch.NEVER]]:
                graphsearch._drop(con, key)
                del seen[key]
            now = _digest([index._key, seen])
            if index.rules is not None and con.execute("SELECT 1 FROM meta WHERE key = ? AND value = ?",
                                                       (SWEPT, now)).fetchone() is None:
                for key, cls in seen.items():
                    index.outside(con, key, cls)
                with con:
                    con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (SWEPT, now))
            if graphsearch.scrub_pending(con):
                graphsearch.scrub(con)
    except graphsearch.Busy:
        return ""
    except (sqlite3.Error, OSError, graphsearch.SearchError) as exc:
        return (f"the index of the search by meaning could not be cleaned ({graphs._one(exc)}): what turned sealed may "
                f"still be in {graphsearch.index_path(ENGINE).as_posix()}, which can be deleted")
    return ""


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8", "replace")).hexdigest()


class Index:
    """How a store's rows are written, stamped and taken out here (brain.graphsearch ``refresh``'s hooks)."""

    def __init__(self, con: sqlite3.Connection, root: Path, scope: list[projects.Project]) -> None:
        secure(con)
        self.con = con
        self.roots = {p.name: p.root for p in scope}
        self.salt = graphsearch.engine_key()
        self.stamps: dict[str, str] = {}   # a store read by this call -> its stamp, from what was seen before reading
        try:
            self.rules: Rules | None = Rules(root)
        except Exception:   # a class cannot be read, whatever it raises: no document is, the nodes' own words only
            self.rules = None
        self._key = self.rules.key() if self.rules is not None else None

    def _stamp(self, files: str, seen: list[list]) -> str:
        return _digest([files, MODEL["revision"], sorted(seen), self._key])

    def stamped(self, s: graphsearch.Store, salt: str) -> str:
        paths = self.con.execute("SELECT path FROM files WHERE store = ?", (s.key,))
        return self._stamp(graphsearch.stamp(s, salt), [_stat(r[0]) for r in paths.fetchall()])

    def replace(self, con: sqlite3.Connection, s: graphsearch.Store) -> int:
        """The store's rows brought up to its files, in :func:`brain.graphsearch.refresh`'s transaction: a node whose
        entry and document are as they were is left alone, its document not read; the others' rows are written again
        when their text changed. How many nodes."""
        from research_graph import layers as rg_layers
        files = graphsearch.stamp(s, self.salt)   # before a node file is read: one that changes now is read again
        texts = Texts(s, self.roots.get(s.project), self.rules)
        schema, _ = graphs._schema(s.path)
        by_type = graphs._type_layers(schema, rg_layers.catalogue())
        had = {r[0]: r[1:] for r in con.execute("SELECT id, row, sig, hash, path FROM docs WHERE store = ?", (s.key,))}
        kept: set[str] = set()
        for nf in graphsearch._node_files(s.path):
            for node in graphs._yaml_list(nf) or []:
                kind, nid = str(node.get("type") or ""), str(node.get("id") or "")
                if kind not in KINDS or not nid or nid in kept:
                    continue
                kept.add(nid)
                self._node(con, s, node, by_type.get(kind) or "", texts, had.get(nid))
        for nid in sorted(set(had) - kept):
            self._leave(con, s, had[nid], None)
            self._remove(con, s.key, nid, had[nid][0])
        con.execute("DELETE FROM meta WHERE key = ?", (SWEPT,))   # new documents: the next sweep looks at them
        con.execute("DELETE FROM files WHERE store = ?", (s.key,))
        con.executemany("INSERT INTO files VALUES (?, ?)", [(s.key, f) for f in sorted(texts.seen)])
        self.stamps[s.key] = self._stamp(files, list(texts.seen.values()))
        return len(kept)

    def _node(self, con: sqlite3.Connection, s: graphsearch.Store, node: dict, layer: str, texts: Texts,
              was: tuple | None) -> None:
        kind, nid, title = str(node["type"]), str(node["id"]), str(node.get("title") or node.get("name") or "")
        found = texts.file(str(node.get("anchor") or "")) if kind in ("Spec", "ADR") else None
        path = str(found[0]) if found else None
        sig = _digest([self.salt, layer, repr(node), path, found and found[1]])
        if was is not None and was[1] == sig:
            return
        body = body_of(node, found[0] if found else None, texts)
        parts = passages(title, body)
        text = _digest([layer, kind, title, body, parts])
        self._leave(con, s, was, path)
        if was is not None and was[2] == text:
            con.execute("UPDATE docs SET sig = ?, path = ? WHERE store = ? AND id = ?", (sig, path, s.key, nid))
            return
        rows = [(s.key, layer, nid, kind, n, h, part, self._vector(con, s.key, h))
                for n, part in enumerate(parts) for h in [_hash(part)]]
        if was is not None:
            self._remove(con, s.key, nid, was[0])
        row = con.execute("INSERT INTO nodes (store, layer, id, type, title, name, head, body) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (s.key, layer, nid, kind, title, fold(nid), fold(title), fold(body))).lastrowid
        con.executemany("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
        con.execute("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?)", (s.key, nid, row, sig, text, path))

    @staticmethod
    def _vector(con: sqlite3.Connection, key: str, words: str) -> bytes | None:
        """The vector the store already has for the same words, wherever they were in it."""
        got = con.execute("SELECT vec FROM passages WHERE hash = ? AND store = ? AND vec IS NOT NULL LIMIT 1",
                          (words, key)).fetchone()
        return got[0] if got else None

    @staticmethod
    def _remove(con: sqlite3.Connection, key: str, nid: str, row: int) -> None:
        con.execute("DELETE FROM nodes WHERE rowid = ?", (row,))
        con.execute("DELETE FROM passages WHERE store = ? AND id = ?", (key, nid))
        con.execute("DELETE FROM docs WHERE store = ? AND id = ?", (key, nid))
        if not SECURE_DELETE:   # the words stay in FTS5's segments until they are merged: a scrub merges them
            graphsearch.mark_scrub(con)

    def _leave(self, con: sqlite3.Connection, s: graphsearch.Store, was: tuple | None, path: str | None) -> None:
        """The scrub marked pending when the node's rows were made from a document its class now keeps out."""
        if was is not None and was[3] and was[3] != path and not (
                self.rules is not None and self.rules.may(Path(was[3]), s.path, s.cls)):
            graphsearch.mark_scrub(con)

    def outside(self, con: sqlite3.Connection, key: str, cls: str) -> None:
        """A store outside the call's scope: the nodes read from a document that may no longer be in its index leave it,
        and the store is read again at its next search."""
        docs = con.execute("SELECT id, row, path FROM docs WHERE store = ? AND path IS NOT NULL", (key,)).fetchall()
        gone = {p for p in {d[2] for d in docs}
                if self.rules is None or not self.rules.may(Path(p), Path(key), cls)}
        if not gone:
            return
        with con:
            graphsearch.mark_scrub(con)
            for nid, row, path in docs:
                if path in gone:
                    self._remove(con, key, nid, row)
            con.execute("UPDATE stores SET stamp = '' WHERE key = ?", (key,))


def _in(keys: list[str]) -> str:
    return f"store IN ({','.join('?' * len(keys))})"


def coverage(con: sqlite3.Connection, keys: list[str]) -> tuple[int, int]:
    """(the passages that have their vector, the passages) of the stores."""
    if not keys:
        return 0, 0
    return con.execute(f"SELECT count(vec), count(*) FROM passages WHERE {_in(keys)}", keys).fetchone()


def encode_missing(con: sqlite3.Connection, keys: list[str], encode, seconds: float) -> int:
    """The passages without a vector encoded for ``seconds`` at most, a batch kept as soon as it is made: a feature's
    first, then a spec's, an ADR's and a DDR's; how many."""
    if not keys:
        return 0
    order = " ".join(f"WHEN '{k}' THEN {i}" for i, k in enumerate(KINDS))
    todo = con.execute(f"SELECT hash, min(text) FROM passages WHERE vec IS NULL AND {_in(keys)} GROUP BY hash "
                       f"ORDER BY min(CASE type {order} ELSE 9 END), max(length(text))", keys).fetchall()
    until, done = time.monotonic() + seconds, 0
    for i in range(0, len(todo), BATCH):
        if time.monotonic() >= until:
            break
        part = todo[i:i + BATCH]
        vectors = _vectors(encode, [t for _, t in part]).astype("float16")
        with con:
            con.executemany(f"UPDATE passages SET vec = ? WHERE hash = ? AND vec IS NULL AND {_in(keys)}",
                            [(v.tobytes(), h, *keys) for v, (h, _) in zip(vectors, part, strict=True)])
        done += len(part)
    return done


# --- the two arms -----------------------------------------------------------------------------------------------------

def _by_words(con: sqlite3.Connection, keys: list[str], words: list[str], kind: str, layer: str | None) -> list[tuple]:
    """The documents of ``kind`` with any of the words, best first: (store, id)."""
    match = " OR ".join(f'"{w}"*' for w in words)
    where, args = f"nodes MATCH ? AND type = ? AND {_in(keys)}", [match, kind, *keys]
    if layer is not None:
        where, args = where + " AND layer = ?", [*args, layer]
    w = ", ".join(str(x) for x in WEIGHTS)
    return con.execute(f"SELECT store, id FROM nodes WHERE {where} ORDER BY bm25(nodes, 0, 0, 0, 0, 0, {w}), id, store "
                       f"LIMIT {DEPTH}", args).fetchall()


def _by_meaning(con: sqlite3.Connection, keys: list[str], vector, kind: str, layer: str | None) -> dict[tuple, int]:
    """The documents of ``kind`` nearest to the question, best first: {(store, id): the row of its best passage}."""
    import numpy as np
    where, args = f"vec IS NOT NULL AND type = ? AND {_in(keys)}", [kind, *keys]
    if layer is not None:
        where, args = where + " AND layer = ?", [*args, layer]
    rows = con.execute(f"SELECT rowid, store, id, vec FROM passages WHERE {where}", args).fetchall()
    if not rows:
        return {}
    matrix = np.frombuffer(b"".join(r[3] for r in rows), dtype="float16").reshape(len(rows), -1).astype("float32")
    best: dict[tuple, int] = {}
    for i in np.argsort(-(matrix @ vector), kind="stable"):
        row = rows[int(i)]
        best.setdefault((row[1], row[2]), row[0])
        if len(best) >= DEPTH:
            break
    return best


def fuse(*rankings: list[tuple]) -> list[tuple[tuple, float]]:
    """Reciprocal rank fusion: each document with the sum of 1 / (k + its rank) over the rankings that hold it."""
    score: dict[tuple, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, 1):
            score[doc] = score.get(doc, 0.0) + 1 / (RRF_K + rank)
    return sorted(score.items(), key=lambda kv: (-kv[1], kv[0][1], kv[0][0]))


def _snippet(con: sqlite3.Connection, doc: tuple, title: str, row: int | None, words: list[str]) -> str:
    """What a hit shows: its nearest passage (without the title it is under), else the first that holds a word; from
    a few words before the first word of the question in it, when there is one."""
    found = con.execute("SELECT text FROM passages WHERE rowid = ? AND n > 0", (row,)).fetchone()   # n 0: the title
    if found is None:
        every = [r[0] for r in con.execute("SELECT text FROM passages WHERE store = ? AND id = ? AND n > 0 ORDER BY n",
                                           doc)]
        text = next((t for t in every if any(w in fold(t) for w in words)), every[0] if every else title)
    else:
        text = found[0]
    text = text.removeprefix(f"{_head(title)}. ")
    said = text.split()
    at = next((i for i, w in enumerate(said)
               if any(x.startswith(q) for x in graphsearch.terms(fold(w)) for q in words)), 0)
    start = max(0, at - SNIPPET_BEFORE)
    part = " ".join(said[start:])
    cut = part if len(part) <= SNIPPET else part[:SNIPPET].rsplit(" ", 1)[0] + "..."
    return ("..." if start else "") + cut


def _hits(con: sqlite3.Connection, by_key: dict, keys: list[str], question: str, vector, layer: str | None,
          limit: int) -> list[dict]:
    words, out = asked(question), []
    for kind in KINDS if keys else ():
        near = _by_meaning(con, keys, vector, kind, layer) if vector is not None else {}
        for doc, score in fuse(_by_words(con, keys, words, kind, layer), list(near))[:limit]:
            la, title = con.execute("SELECT layer, title FROM nodes WHERE rowid = (SELECT row FROM docs WHERE "
                                    "store = ? AND id = ?)", doc).fetchone()
            out.append(graphsearch._hit(by_key[doc[0]], (doc[0], la, doc[1], kind, title, _snippet(
                con, doc, title, near.get(doc), words), round(score, 5))))
    return out


# --- the commands -----------------------------------------------------------------------------------------------------

def _need_fts5() -> None:
    if not graphsearch.fts5_available():
        raise graphsearch.SearchError("brain graphs search --meaning: this Python's sqlite3 has no FTS5 "
                                      "(without --meaning the search runs as a plain scan)")


def search(root: Path, scope: list[projects.Project], question: str, *, every: bool = False, layer: str | None = None,
           confidential: bool = False, limit: int = LIMIT, wait: float = graphsearch.LOCK_WAIT,
           without: scopes.Sphere = scopes.NO_SPHERE) -> dict:
    """The best ``limit`` documents of each kind for ``question``: brain.graphsearch ``search``'s document (the same
    keys, the same stores left out), ``engine`` ``meaning``, or ``words`` when the meaning could not run (``notice``
    says why)."""
    if not graphsearch.terms(question):
        raise graphsearch.SearchError("brain graphs search: no word to search (letters or digits)")
    _need_fts5()
    encode, notice = encoder()
    with _opened(root, scope, without, wait) as (con, by_key, rebuilt, hidden):
        searched = [k for k in rebuilt if graphsearch.left_out(by_key[k], confidential) is None]
        vector = None
        if encode is not None:
            try:
                encode_missing(con, searched, encode, SEARCH_SECONDS)
                have, total = coverage(con, searched)
                if have < total:
                    notice = (f"{total - have} of {total} passages are not encoded yet, found by their words only: "
                              "brain graphs meaning --apply encodes them")
                vector = _vectors(encode, [question])[0]
            except ModelError as exc:
                vector, notice = None, _words_only(exc)
        hits = _hits(con, by_key, searched, question, vector, graphsearch._layer_value(layer), limit)
        counts = dict(con.execute("SELECT key, nodes FROM stores").fetchall())
    return {"v": graphsearch.V, "query": " ".join(question.split()), "scope": "all" if every else "project",
            "engine": WORDS if vector is None else ENGINE, "notice": notice, "hits": hits,
            "stores": [{"project": by_key[k].project, "store": by_key[k].label, "class": by_key[k].cls,
                        "nodes": counts.get(k, 0), "rebuilt": rebuilt[k]} for k in searched],
            "skipped": [x for x in (graphsearch.left_out(s, confidential) for s in by_key.values()) if x] + hidden}


class _opened:
    """The index open under its lock and brought up to the scope's stores: (connection, {key: store}, {key: rebuilt},
    the ``skipped`` entries of the personal sphere)."""

    def __init__(self, root: Path, scope: list[projects.Project], without: scopes.Sphere, wait: float) -> None:
        self.root, self.scope, self.without, self.wait = root, scope, without, wait

    def __enter__(self):
        classify = graphsearch.classifier(self.root)
        kept, hidden = graphsearch._apart(self.scope, self.without)
        stores = [s for s in graphsearch.scope_stores(self.root, kept, classify) if not self.without.holds(s.path)]
        self.held = graphsearch.opened(ENGINE, self.wait)
        con = self.held.__enter__()
        try:
            index = Index(con, self.root, kept)
            rebuilt = graphsearch.refresh(con, stores, classify, replace=index.replace, stamped=index.stamped,
                                          outside=index.outside)
            with con:   # the documents a reading learnt, each as it was before it was read
                con.executemany("UPDATE stores SET stamp = ? WHERE key = ?", [(v, k) for k, v in index.stamps.items()])
        except BaseException:
            self.held.__exit__(None, None, None)
            raise
        return con, {s.key: s for s in stores}, rebuilt, hidden

    def __exit__(self, *exc) -> None:
        self.held.__exit__(*exc)


def _mb(size: int) -> str:
    return f"{size / 1e6:.0f} MB"


def setup(root: Path, scope: list[projects.Project], *, apply: bool = False,
          without: scopes.Sphere = scopes.NO_SPHERE, out=print) -> int:
    """``brain graphs meaning``: what the search by meaning still needs on this machine, done with ``apply`` (the model
    fetched, every passage encoded, the lock given back between two parts so a search never waits long). Exit 0 when
    nothing is left, or for a plan; 1 when ``apply`` could not finish."""
    _need_fts5()
    if lack := extra_missing():
        out(f"extra    missing: {', '.join(lack)}; install its locked packages in the brain's own venv: {install()}")
        return 1 if apply else 0
    out("extra    installed")
    missing = model_wrong()
    size = sum(MODEL["files"][f][1] for f in missing)
    if missing and not apply:
        out(f"model    to fetch: {MODEL['name']} ({MODEL['licence']}), {_mb(size)} from huggingface.co into "
            f"{model_dir().as_posix()}")
    elif missing:
        fetch(missing, lambda line: out(f"model    {line}"))
    if apply or not missing:
        out(f"model    {MODEL['name']} on this machine")
    encode = Encoder() if apply else None
    while True:
        with _opened(root, scope, without, graphsearch.LOCK_WAIT) as (con, _by_key, rebuilt, _hidden):
            keys = list(rebuilt)
            made = encode_missing(con, keys, encode, SEARCH_SECONDS) if apply else 0
            have, total = coverage(con, keys)
        out(f"index    {have} of {total} passages encoded, {len(keys)} store(s)")
        if not made or have == total:
            break
    if not apply and (missing or have < total):
        out("plan only: brain graphs meaning --apply does it")
    return 0
