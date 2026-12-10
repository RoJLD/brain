# The technology watch: the graph's WatchSignal nodes, fetched and matched without a model

What to watch is already in the graph: the technology layer ([tech.md](tech.md)) holds `WatchSignal` nodes, each
reached by `watched_by` from the Technology or the ResearchQuestion it serves. `brain watch` reads them, fetches
what they name into a local history, and attaches each new entry to the nodes that watch it, with no model and no
token. The module is `brain.watch`, the command `brain watch` (`brain.commands.watch`).

Its sources: GitHub releases, RSS or Atom feeds, the arXiv API, Hacker News and Hugging Face; then the matching and
the signals' actions; the digest's technology watch section. The profile rubric scored by a local model for broad
feeds comes later (« What comes later »).

## A signal

```bash
brain item add watch-click-releases --type WatchSignal --status active --title "Click's releases" \
  --prop source=github-releases --prop repo=pallets/click --prop action=revisit-question \
  --file nodes/tech.yaml --edges-file edges/tech.yaml
brain item link tech-cli-lib watched_by watch-click-releases --edges-file edges/tech.yaml
brain item add watch-peps --type WatchSignal --status active --title "New PEPs about the C API" \
  --prop source=rss --prop feed=https://peps.python.org/peps.rss --prop 'query="C API"' \
  --prop action=propose-item --file nodes/tech.yaml --edges-file edges/tech.yaml
brain item add watch-arxiv-dl --type WatchSignal --status active --title "Digital libraries on arXiv" \
  --prop source=arxiv --prop query=cat:cs.DL --prop action=library-record \
  --file nodes/tech.yaml --edges-file edges/tech.yaml
brain item add watch-gemma --type WatchSignal --status active --title "One model's changes" \
  --prop source=huggingface --prop repo=google/gemma-3-1b-it --file nodes/tech.yaml --edges-file edges/tech.yaml
```

| Prop | What |
|---|---|
| `source` (required) | `github-releases`, `rss` (RSS 2.0, RSS 1.0 or Atom), `arxiv`, `hn` (Hacker News), `huggingface`; `manual` fetches nothing |
| `repo` | `owner/name`, for `github-releases`; for `huggingface`, an organisation (its new models) or `org/model` (each change of that model) |
| `feed` | an http or https URL, for `rss` |
| `query` | for `arxiv`, the API's `search_query` (`cat:cs.DL`, `all:"graph database"`, `au:name`); for `hn`, search words; for `huggingface` without a repo, a model search; for the others, terms an entry must all hold (case folded, whole words; a quoted phrase is one term) |
| `authors` | a list, or names separated by commas: an entry by one of them matches |
| `action` | `propose-item`, `revisit-question`, `library-record` or `digest-only` (the default) |

A `source` or an `action` this engine does not know is kept as written, shown `other`, and treated as `digest-only`:
the vocabularies only grow. A retired signal is not read.

## Fetch

`brain watch fetch [--signal S]... [--force] [--json]` reads each active signal once:

- **GitHub releases** through `gh api repos/<owner>/<name>/releases` (the owner's own authenticated client, its rate
  limit; drafts left out), 30 releases a call;
- **a feed** by one conditional GET (its `ETag` and `Last-Modified` sent back, so an unchanged feed answers 304 and
  costs nothing), at most 5 MB, with a `User-Agent` that says what reads it. A feed that declares XML entities is
  refused, never expanded; a page that is not a feed (a login or challenge page) fails its signal: a block is never
  worked around;
- **arXiv** through its API (`export.arxiv.org/api/query`, newest submitted first, 30 papers a call), with three
  seconds between two of its calls in a run, as its terms ask; each paper at its `abs` URL, every author kept;
- **Hacker News** through its search API (Algolia's `search_by_date`, stories only, 30 a call): each story at the URL
  it links (its own item page for an Ask HN), its points, comments and item page in the summary;
- **Hugging Face** through its public models API, without a key: an organisation's new models (newest created first,
  each at its page), one model's current revision (at its commit page, so each change is a new entry), or a search.

**Each source's terms**: one request per signal per run, and a signal fetched in the last hour waits (`waiting`)
unless `--force`; a failed fetch may be tried again at once. Nothing installs a scheduled task: running it on a
schedule is the owner's decision (a scheduled task is one).

**The egress guard** sees each call before it leaves: the URL is judged as a `WebFetch` of it (brain.egress, when
`guards.egress.on`), so a URL that carries the brain's private content (a secret, a private id, a passage of the
rules) to a host the owner did not list is skipped with the guard's reason. **The network helper** (brain.net) runs
each call under its service's breaker (`gh:api`, `http:<host>`): a source down or slow costs one timeout per window,
said in one line, and the other signals go on.

Each row says `fetched` (`N new, M seen`), `unchanged` (304), `waiting`, `skipped` (a source not fetched yet, no repo
or feed, the egress guard) or `failed` (the source's answer in one line). The command exits 1 only when every signal
it tried failed.

## The history

One SQLite file per project, `$BRAIN_HOME/watch/<project>.sqlite` (store `watch` of brain.classes: sealed,
truth-local; `PRAGMA user_version` 1). One project's history never holds another's.

- `entries`: one row per entry (`url`, `title`, `summary` cut at 500 characters, `author`, `published` in UTC,
  `source`, the `signal` that first fetched it, `fetched`). An entry is **deduplicated** by its URL (scheme, the
  host's case and `www.`, a default port, the fragment, tracking parameters such as `utm_*`, and a trailing slash
  folded), by its DOI and by its arXiv id (its version dropped): the same release read through `gh api` and through
  the repo's Atom feed is one entry, counted `seen` by the second.
  The DOI and the arXiv id come from the entry's own URL, never from its text: a post that cites a paper is not
  that paper. A paper's later version (v2) is the same entry: only its first appearance is matched. An arXiv call
  that fails is not retried in the run (its three seconds), the next run tries again.
- `sightings`: every signal that fetched each entry, so a signal owns an entry another signal stored first.
- `matches`: one row per entry, signal and node, with the action, why it matched, when, and what applying it did.
- `runs`: each signal's last fetch, its status, and the feed's `ETag` and `Last-Modified`.

Each signal's entries are written in one transaction: a run cut between two signals keeps the first whole and the
second absent. A history written by a newer engine (`user_version` above 1) is read, never written: `fetch` and
`match --apply` refuse it (« written by a newer brain »). A file that is not SQLite is named and left as it is.

## Match

`brain watch match [--json]` lists the matches not yet recorded: a plan, nothing written. An entry belongs to a signal
when:

1. it was fetched for that signal and holds its `query`'s terms (all of them), or the signal has no query, or its
   source ran the query itself (arXiv, Hacker News, Hugging Face: `fetched for it, its query: ...`);
2. it names the signal's `repo` (its URL or text: `names owner/name`; a Hugging Face repo by its URL,
   `huggingface.co/<repo>`, never a bare word), whatever signal fetched it;
3. it holds the terms of a signal that has a `query` (`its terms: ...`);
4. one of its authors is one of the signal's `authors` (`by NAME`; an arXiv paper keeps them all).

It is attached to each node that watches the signal (`watched_by`), or to the signal itself when none does.
`brain watch match --apply` records the matches and applies each signal's action:

| Action | What it writes |
|---|---|
| `digest-only` | nothing more: the entry stays in the history for `brain watch list` and the digest |
| `propose-item` | a WorkItem `wi-watch-<slug>-<hash>` (status todo, `props.idea`, `priority_proposed: P3`, `watch_signal`, `watch_url`, `watched`), once per entry |
| `revisit-question` | `props.open` on the watching node, which the owner's queue reads (`brain queue`): « does it reopen NODE? evidence, not a switch ». Never a status or ring change: a matched release is evidence on a premise, not a decision. A node whose `open` is set keeps it |
| `library-record` | nothing yet: it waits for the reference library (`brain library`), kept unapplied so the engine that has it applies it |

A repo is named whole: `pallets/click` matches neither `pallets/clickhouse` nor `pallets/click-extra`. A run cut
between a graph write and its match's record applies nothing twice: the next `--apply` finds the item proposed or
the question open, and records that outcome.

After an `--apply` that wrote the graph, `brain sync` then `brain check`, as after any item written by a command.

## Reading

- `brain watch [signals] [--json]`: each active signal, its source and what it reads, its action, who watches it, its
  last fetch; the history's path.
- `brain watch list [--signal S] [--days N] [--limit N] [--json]`: the entries, newest first, each with its matches
  and what applying them did.
- `brain digest` (its window, `last-week` by default): the section « Technology watch », before the journal. The
  entries fetched in the window, by the node their matches reached (the nodes with the most entries first, five
  entries each at most, newest first), each with its signal's action and what applying it did (the match that acted
  shown before a `digest-only` one), then how many entries wait for `brain watch match`. Condensed under the
  digest's budget to one line per node, then to a count; a history this engine cannot read is said in one line. No
  history, no section.

## What comes later

- The profile rubric (Horizon's idea) scored by the local model for broad feeds, thresholded and deduplicated by
  topic: wi-brain-tech-watch-rubric.
- `library-record` applied by `brain library` (wi-brain-reference-library).
- A WatchSignal on a Concept or a Mechanism, and the state of the art refreshed from it: wi-brain-concept-sota.
