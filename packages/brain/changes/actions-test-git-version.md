section: Fixes

- The test of the repository's name read from git's files passes with a git older than 2.46 too, where an empty `url =`
  line does not clear the remote's earlier addresses.
