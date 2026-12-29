section: Added

- `public.published_from`, a list of public repos in `config.json`: a passage of a private repo that the default branch
  of one of them already holds is no longer a `copied` finding of `brain check --public --history`, so a new public
  repo made from a public template can make its first push. The template must be in `public.repos` and checked out on
  this machine; it is read at its own remote's default branch as last fetched. Every other check is unchanged, and a
  config without the key keeps its stamps. An older engine refuses the key in `brain config --check`: add it once
  every machine runs this version.
