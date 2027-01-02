"""``brain graphs search --meaning QUESTION`` and ``brain graphs meaning``: « do we already have something that does
X? », asked as a sentence, in the owner's language, over the features, specs, ADRs and DDRs of the stores ``brain
graphs search`` reads (wi-brain-feature-vectors; docs/graphs.md, « Searching by meaning »).

**Two arms, fused.** Words: any word of the question (a prefix each, accents folded, the French and English words that
say nothing left out), ranked by BM25. Meaning: the question and every passage turned into vectors by a small
multilingual model that runs on this machine, a document scored by its best passage. Reciprocal rank fusion joins the
two, **within each kind**: the answer is the best few features, then specs, ADRs and DDRs, never one list where the
longest texts crowd the others out.

**What is read.** A feature: its title and the props that are prose. A spec: its whole document. An ADR: its whole
entry, in the log or in its own file. A DDR: what its node holds (its title, recommendation and answer), never its
record. A text is read only through its node's anchor, inside the store's own checkout, a Markdown file, and only when
its file is classed no stricter than the store (brain.jsonld ``Declared``); otherwise the node's own words stand alone.

**The index** is a file of its own beside the other searches' (``<BRAIN_HOME>/cache/graphs-search/index-meaning.sqlite``),
under the same lock and the same rules (brain.graphsearch): a sealed store is never indexed, a store that turns sealed
or goes away has its rows and its vectors scrubbed, a confidential one is searched only with ``--confidential``. A
vector gives back part of its text: it is classed as its text. A passage keeps its vector as long as its words do not
change, so a changed store costs its changed passages only.

**The model is never fetched by a search.** ``brain graphs meaning`` says what is missing and ``--apply`` fetches the
pinned files (:data:`MODEL`, each checked against its sha256) beside the index and encodes every passage;
nothing of the owner's leaves the machine. It needs the extra ``meaning`` (onnxruntime, tokenizers, numpy). Without the
extra or the model the search answers with the words alone and says so; a search that finds a few new passages encodes
them first (:data:`SEARCH_SECONDS` at most), and says how many are left.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import unicodedata
from pathlib import Path

from . import classes, graphs, graphsearch, paths, projects, scopes

ENGINE = graphsearch.MEANING   # the index's file, and the JSON's ``engine`` when both arms ran
WORDS = "words"                # the JSON's ``engine`` when the words ran alone
EXTRA = "meaning"              # the pip extra
KINDS = ("Feature", "Spec", "ADR", "DDR")   # the node types searched, in the answer's order
TABLES = ("nodes", "passages", "files")     # what holds a store's rows
LIMIT = 5              # hits of each kind
PASSAGE_WORDS = 80     # a passage's words, under its title: the model reads 128 tokens
TITLE_WORDS = 30
MAX_TOKENS = 128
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
    """The command that installs the extra's packages, each by its hash, from this engine's own lock. Never by the
    name brain: on PyPI it is somebody else's package."""
    import sys

    from . import __version__, depslock
    url = depslock.RAW.format(repo="RoJLD/brain", ref=f"v{__version__}", group=EXTRA)
    return f'"{sys.executable}" -m pip install --require-hashes -r {url}'


def model_missing() -> list[str]:
    """The model's files not there, or not of their pinned size (their hashes are checked when they are fetched)."""
    folder = model_dir()
    return [f for f, (_, size) in MODEL["files"].items()
            if not (folder / f.rsplit("/", 1)[-1]).is_file() or (folder / f.rsplit("/", 1)[-1]).stat().st_size != size]


def fetch(out=None) -> None:
    """The model's missing files fetched at the pinned revision, each written aside, checked against its sha256, then
    renamed into place: a file that is not the pinned one is never kept."""
    import urllib.request
    folder = model_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for file in model_missing():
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
            if got.hexdigest() != want:
                raise ModelError(f"brain graphs meaning: {name} is not the pinned file (its sha256 differs): not kept")
            os.replace(tmp, folder / name)
        except OSError as exc:
            raise ModelError(f"brain graphs meaning: {name} cannot be fetched ({graphs._one(exc)})") from None
        finally:
            tmp.unlink(missing_ok=True)


class Encoder:
    """Texts to unit vectors: the model's token vectors averaged over the real tokens, on this machine's processor."""

    def __init__(self) -> None:
        import onnxruntime
        import tokenizers
        folder = model_dir()
        try:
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
        return None, f"words only: {exc}: {fix}"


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


class Texts:
    """The documents the nodes of one store are anchored at, read once each and only when they may be:
    ``seen`` holds each path asked for, for the store's stamp."""

    def __init__(self, store: graphsearch.Store, root: Path | None, declared) -> None:
        self.bases = _bases(store.path, root)
        self.rank = graphsearch._rank(store.cls)
        self.declared = declared
        self.seen: set[str] = set()
        self._text: dict[Path, str] = {}
        self._entries: dict[Path, dict[str, str]] = {}

    def file(self, anchor: str) -> Path | None:
        """The Markdown file ``anchor`` names, inside the checkout and classed no stricter than the store."""
        rel = anchor.partition("#")[0]
        if not rel.endswith(".md") or not self.bases:
            return None
        for base in self.bases:
            path = (base / rel).resolve()
            if not path.is_relative_to(self.bases[-1]):
                return None
            if path.is_file():
                self.seen.add(str(path))
                return path if self._may(path) else None
        self.seen.add(str(self.bases[-1] / rel))   # not there yet: the stamp moves when it comes
        return None

    def _may(self, path: Path) -> bool:
        if self.declared is None or path.stat().st_size > MAX_FILE:
            return False
        held = self.declared.store_of(path)[1]
        return graphsearch._rank(held.cls if held is not None else "private") <= max(self.rank, classes.RANK["private"])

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


def body_of(node: dict, texts: Texts) -> str:
    """What a node says: its document's text for a spec and an ADR that may be read, else its own prose."""
    kind, anchor = node.get("type"), str(node.get("anchor") or "")
    if kind in ("Spec", "ADR") and (path := texts.file(anchor)) is not None:
        got = texts.read(path) if kind == "Spec" else texts.entry(path, str(node["id"]), anchor.partition("#")[2])
        if got.strip():
            return " ".join(got.split())
    props = {k: v for k, v in (node.get("props") or {}).items() if k not in BOOKKEEPING}
    return " ".join(graphsearch.text(props).split())


def passages(title: str, body: str) -> list[str]:
    """The document in windows of :data:`PASSAGE_WORDS` words, each under its title, and the title alone."""
    words, head = body.split(), " ".join(title.split()[:TITLE_WORDS])
    return [title] + [f"{head}. {' '.join(words[i:i + PASSAGE_WORDS])}" for i in range(0, len(words), PASSAGE_WORDS)]


# --- the index --------------------------------------------------------------------------------------------------------

def create(con: sqlite3.Connection) -> None:
    """The index's own tables (brain.graphsearch ``_create`` adds the shared ones). ``passages.vec`` is null until the
    passage is encoded; ``files`` are the documents a store's rows were read from."""
    con.execute("CREATE VIRTUAL TABLE nodes USING fts5(store UNINDEXED, layer UNINDEXED, id UNINDEXED, type UNINDEXED, "
                "title UNINDEXED, name, head, body, tokenize='unicode61 remove_diacritics 2')")
    con.execute("CREATE TABLE passages (store TEXT, layer TEXT, id TEXT, type TEXT, n INTEGER, hash TEXT, text TEXT, "
                "vec BLOB)")
    con.execute("CREATE INDEX passages_store ON passages (store, type)")
    con.execute("CREATE TABLE files (store TEXT, path TEXT)")


def _hash(text: str) -> str:
    return hashlib.sha256(f"{MODEL['revision']}\0{text}".encode()).hexdigest()


def _stat(path: str) -> list:
    try:
        st = os.stat(path)
        return [path, st.st_size, st.st_mtime_ns]
    except OSError:
        return [path]


class Index:
    """How a store's rows are written and stamped here (brain.graphsearch ``refresh``'s two hooks)."""

    def __init__(self, con: sqlite3.Connection, root: Path, scope: list[projects.Project]) -> None:
        from . import config, jsonld
        self.con = con
        self.roots = {p.name: p.root for p in scope}
        try:
            self.declared = jsonld.Declared(config.load(root))
        except Exception:   # no class can be read, whatever it raises: no document is, the nodes' own words only
            self.declared = None

    def stamped(self, s: graphsearch.Store, salt: str) -> str:
        files = [r[0] for r in self.con.execute("SELECT path FROM files WHERE store = ? ORDER BY path", (s.key,))]
        seen = [graphsearch.stamp(s, salt), MODEL["revision"], [_stat(f) for f in files],
                self._rules()]
        return hashlib.sha256(json.dumps(seen).encode("utf-8")).hexdigest()

    def _rules(self) -> list:
        """The declared classes: a document's may change while no file of the store does."""
        return [] if self.declared is None else [repr(s) for s in self.declared.stores]

    def replace(self, con: sqlite3.Connection, s: graphsearch.Store) -> int:
        """The store's documents and passages written again, each passage whose words did not change with the vector
        it had."""
        from research_graph import layers as rg_layers
        texts = Texts(s, self.roots.get(s.project), self.declared)
        schema, _ = graphs._schema(s.path)
        by_type = graphs._type_layers(schema, rg_layers.catalogue())
        had = dict(con.execute("SELECT hash, vec FROM passages WHERE store = ? AND vec IS NOT NULL", (s.key,)))
        for table in TABLES:
            con.execute(f"DELETE FROM {table} WHERE store = ?", (s.key,))
        count = 0
        for nf in graphsearch._node_files(s.path):
            for node in graphs._yaml_list(nf) or []:
                kind, nid = str(node.get("type") or ""), str(node.get("id") or "")
                if kind not in KINDS or not nid:
                    continue
                layer, title = by_type.get(kind) or "", str(node.get("title") or node.get("name") or "")
                body = body_of(node, texts)
                con.execute("INSERT INTO nodes (store, layer, id, type, title, name, head, body) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (s.key, layer, nid, kind, title, fold(nid), fold(title), fold(body)))
                rows = [(s.key, layer, nid, kind, n, h, text, had.get(h))
                        for n, text in enumerate(passages(title, body)) for h in [_hash(text)]]
                con.executemany("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
                count += 1
        con.executemany("INSERT INTO files VALUES (?, ?)", [(s.key, f) for f in sorted(texts.seen)])
        return count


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
        vectors = encode([t for _, t in part]).astype("float16")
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
    head = " ".join(title.split()[:TITLE_WORDS]) + ". "
    text = text.removeprefix(head)
    said = text.split()
    at = next((i for i, w in enumerate(said) if any(x.startswith(q) for x in graphsearch.terms(fold(w)) for q in words)), 0)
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
            la, title = con.execute("SELECT layer, title FROM nodes WHERE store = ? AND id = ?", doc).fetchone()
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
        if encode is not None:
            encode_missing(con, searched, encode, SEARCH_SECONDS)
            have, total = coverage(con, searched)
            if have < total:
                notice = (f"{total - have} of {total} passages are not encoded yet, found by their words only: "
                          "brain graphs meaning --apply encodes them")
        vector = encode([question])[0] if encode is not None else None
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
            # a first reading learns the documents the nodes name: stamped again with them, or it would be read twice
            rebuilt = graphsearch.refresh(con, stores, classify, replace=index.replace, stamped=index.stamped)
            salt = graphsearch.engine_key()
            with con:
                con.executemany("UPDATE stores SET stamp = ? WHERE key = ?",
                                [(index.stamped(s, salt), s.key) for s in stores if rebuilt.get(s.key)])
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
    missing = model_missing()
    size = sum(MODEL["files"][f][1] for f in missing)
    if missing and not apply:
        out(f"model    to fetch: {MODEL['name']} ({MODEL['licence']}), {_mb(size)} from huggingface.co into "
            f"{model_dir().as_posix()}")
    elif missing:
        fetch(lambda line: out(f"model    {line}"))
    if not model_missing():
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
