section: Fixes

- The installer and `preflight.sh` pass over a Python that cannot make a venv: on Debian and Ubuntu, a `python3` without
  `python3-venv` was taken before uv's, and the venv step then failed. The `skip` line says why, and names the package
  (`wi-brain-installer-python-without-venv`).
