section: Added

- **A review signed by the machine that recorded it**: with `config.json` `merge.review_proof` `signed`, `brain review
  stamp --pr N --note FILE` also writes a signed line on the seat stream (the head, the counts and the note's digest),
  and the merge gate of another machine reads that line instead of the commit status `brain/review`. Off by default
  (`login`): nothing changes until the key is set (docs/review.md, « The signed review »; `wi-brain-review-stamp-proof`).
