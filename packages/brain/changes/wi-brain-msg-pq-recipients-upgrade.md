section: Upgrade

**A post-quantum message key is declared after every machine runs this release with age 1.3 or later.** An older
engine fails to seal to a post-quantum recipient mixed with classic ones and cannot open a body sealed to both; an
age older than 1.3 cannot seal to one: install this release and check `age --version` on every machine before
`brain msg key add` declares a machine whose key is `age1pq1...`. From age 1.4.0 on, `brain msg key init` and
`--rotate` make such a key: `age-keygen` defaults to it.
