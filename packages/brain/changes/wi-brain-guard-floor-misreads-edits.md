section: Fixes

- The locked floor no longer takes for shell code the text of a Bash call that no shell runs
  (`wi-brain-guard-floor-misreads-edits`, `wi-brain-guard-word-function-false-positive`). A call it refuses on its whole
  text is read once more without that text (`brain.floortext`): the body of `cat > FILE` in a call that runs nothing but
  readers it knows, a message given to git, gh or brain, a pattern of grep; in Python code, `x() if y` defines no shell
  function, `text.replace("a", b)` is no .NET method that moves the interpreter, « linked » is no link name in pieces and
  a variable called `link` makes no link. A word that only starts like a shell's builtin (`w-read-alike`) sets no
  variable. At the first construct, program, option or file name the reader does not know, the refusal stands: a script
  the same call runs, a shell profile, a file named by a variable, code that hands a function to a shell.
- `git merge-tree` passes in the checkout that holds config.json: it writes no file of it and moves no ref.
