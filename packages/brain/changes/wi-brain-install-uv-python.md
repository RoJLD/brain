section: Fixes

- The installer finds a Python 3.10 or later that uv installed, and never builds the venv from an older one: `install.ps1`
  asks each Python its version and takes the first recent enough among the PATH's, uv's (`uv python find`) and the `py`
  launcher's list; its `create   venv` line names the one taken, its version and where it was found, a `skip` line each
  one passed over, and a `-Python` older than 3.10 is refused. `preflight.sh` counts uv's Python as there too
  (`wi-brain-install-uv-python`).
