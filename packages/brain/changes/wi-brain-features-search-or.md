section: Changes

- `brain features search` takes any word of the text, a prefix each and accents folded, where it asked for every one: a
  question typed as a sentence found nothing. Best first: the feature whose id or title it is, one whose id the text
  holds, those with every word (what the search found before), then by BM25, a word of the id or the title counting
  twice; a one-letter word ranks and finds nothing by itself. An SQLite without FTS5 follows the same rule. On 24 questions written before any
  ranking was seen, 16 in English and 8 in French, the right feature is among the first five for 13, against none; an
  id typed whole always comes first, against four times in five. The index in `<BRAIN_HOME>/features` is rebuilt at
  the next read (`wi-brain-features-search-or`).
