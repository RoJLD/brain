"""The public text guard (brain.publictext, wi-brain-owner-name-in-public): a commit's message and a pull request's
text never carry the owner's name, nor another private term, into a public repo; and the owner's formats' fixtures
name invented people only."""

import io
import json
import re
import time
from pathlib import Path

import pytest
from brain import calltext, config, guards, public, publictext

from conftest import run_git

FORMATS = Path(__file__).parent / "fixtures" / "formats"
OWNER_FORMATS = ("owner-card", "owner-dossier")
# the owner is only in identity.owner: no list written by hand names them (brain.denylist derives it)
CFG = {"v": 1, "identity": {"owner": "Zebulon"}, "public": {"repos": ["acme/engine"], "deny": {"repos": ["zeb-notes"]}}}


@pytest.fixture
def pub(tmp_path, monkeypatch, make_repo):
    cfg = tmp_path / "their-brain" / config.FILE
    cfg.parent.mkdir()
    cfg.write_text(json.dumps(CFG), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    monkeypatch.setattr(guards, "gitleaks", lambda repo: None)
    repo = make_repo("engine", {"README.md": "# engine\n"})
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/engine.git")
    return repo


def _refused(repo, command, tool="Bash"):
    p = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(repo)}
    return [reason for g, check, reason, _ in guards.refusals(p) if (g, check) == ("public", "message")]


@pytest.mark.parametrize("command", [
    'git commit -m "The cap, asked by Zebulon"',
    'git commit -am "The cap, asked by Zebulon"',
    'git commit -m"The cap" -m "Zebulon, 2026-11-10"',
    'git commit --message="Zebulon asked"',
    'git commit --mess "Zebulon asked"',
    'git commit -m "The cap" --trailer "Asked-by: Zebulon"',
    "git commit -F - <<'EOF'\nThe cap\n\nZebulon, 2026-11-10\nEOF",
    "git commit -m \"$(cat <<'EOF'\nThe cap\n\nZebulon asked\nEOF\n)\"",
    "cat > msg.txt <<'EOF'\nZebulon asked\nEOF\ngit commit -F msg.txt",
    "bash -c 'git commit -m \"for Zebulon\"'",
    'git merge topic -m "as Zebulon said"',
    'git tag -a v1 -m "Zebulon\'s release"',
    'git notes add -m "Zebulon"',
    'gh pr create --title "For Zebulon" --body x',
    'gh pr create -t x -b "Zebulon asked"',
    'gh pr edit 7 --body "from zeb-notes"',
    'gh pr comment 7 -b "Zebulon says yes"',
    'gh pr merge 7 --merge --subject "Zebulon"',
    'gh issue create --title x --body "Zebulon"',
    'gh release create v1 --notes "Zebulon"',
    "gh pr create -t x --body-file - <<'EOF'\nZebulon asked\nEOF",
])
def test_the_owners_name_in_a_text_a_public_repo_gets_is_refused(pub, command):
    (reason,) = _refused(pub, command)
    assert "acme/engine, a public repo" in reason and "term '" in reason and "Reword it" in reason


def test_a_file_that_holds_the_text_is_read_and_its_line_named(pub, tmp_path):
    (tmp_path / "body.md").write_text("What changes.\n\nZebulon asked.\n", encoding="utf-8")
    (reason,) = _refused(pub, f"gh pr create -t x --body-file {(tmp_path / 'body.md').as_posix()}")
    assert "<text>:3: denied: people term 'Zebulon'" in reason
    (reason,) = _refused(pub, f'git commit -m "$(cat {(tmp_path / "body.md").as_posix()})"')
    assert "git commit refused" in reason


def test_a_stale_file_the_call_rewrites_is_judged_by_what_the_call_writes(pub):
    (pub / "msg.txt").write_text("The cap\n", encoding="utf-8")
    assert _refused(pub, "cat > msg.txt <<'EOF'\nZebulon asked\nEOF\ngit commit -F msg.txt")


# --- where the text comes from: z.md holds the owner's name, ok.md does not; DOC is a heredoc that holds it ---

DOC = "<<'EOF'\nThe cap\n\nZebulon asked\nEOF"


@pytest.fixture
def files(pub, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    monkeypatch.delenv("NOWHERE", raising=False)
    (pub / "z.md").write_text("The cap\n\nZebulon asked\n", encoding="utf-8")
    (pub / "ok.md").write_text("The cap\n", encoding="utf-8")
    return pub


BASH_SOURCES = [
    # a variable
    f'BODY=$(cat {DOC}\n)\ngh pr create -t x --body "$BODY"',
    f'BODY="$(cat {DOC}\n)"\ngh pr create -t x --body "$BODY"',
    'MSG="Zebulon asked"; git commit -m "$MSG"',
    'MSG=ok; MSG+=", Zebulon"; git commit -m "${MSG}"',
    'BODY="$(cat z.md)"; gh pr create -t x --body "$BODY"',
    f'read -r -d \'\' BODY {DOC}\ngh pr create -t x --body "$BODY"',
    f'IFS= read -r -d \'\' BODY {DOC}\ngh pr create -t x --body "$BODY"',
    'F=z.md; gh pr create -t x --body "$(cat "$F")"',
    'gh pr create -t x --body "`cat z.md`"',
    'gh pr create -t x --body "$(cat ok.md z.md)"',
    'gh pr create -t x --body "$(printf \'%s\\n\' \'Zebulon asked\')"',
    # stdin
    'echo "Zebulon asked" | git commit -F -',
    "printf 'feat\\n\\nZebulon asked\\n' | git commit -F -",
    'git commit -F - <<< "Zebulon asked"',
    "git commit -F - < z.md",
    "cat z.md | git commit -F -",
    "cat z.md | head -20 | git commit -F -",
    "cat <<'EOF' | git commit -F -\nThe cap\n\nZebulon asked\nEOF",
    "(echo ok; cat z.md) | git commit -F -",
    "{ echo ok; echo Zebulon; echo ok; } | gh pr create -t x -F -",
    "git commit -F <(echo Zebulon)",
    # a file the call writes, whatever its spelling, over an older one
    'echo "Zebulon asked" > ok.md; git commit -F ok.md',
    "printf 'Zebulon asked' > new.md && git commit -F new.md",
    'echo ok > new.md; echo "Zebulon asked" >> new.md; git commit -F new.md',
    f"cat > ./ok.md {DOC}\ngit commit -F ok.md",
    f"cat > ok.md {DOC}\ngit commit -F ./ok.md",
    f"cat > @PUB@/ok.md {DOC}\ngit commit -F ok.md",
    f'D=@PUB@; cat > "$D/ok.md" {DOC}\ngit commit -F "$D/ok.md"',
    f"tee ok.md {DOC}\ngit commit -F ok.md",
    f"tee ok.md > /dev/null {DOC}\ngit commit -F ok.md",
    "cat <<'EOF' | tee ok.md\nZebulon asked\nEOF\ngit commit -F ok.md",
    f'F=$(mktemp)\ncat > "$F" {DOC}\ngh pr create -t x --body-file "$F"',
    "cp z.md ok.md && git commit -F ok.md",
    "{ echo ok; echo Zebulon; } > ok.md; git commit -F ok.md",
    # a shell in the shell
    "bash -c 'echo Zebulon | git commit -F -'",
    "bash <<'EOF'\nMSG=Zebulon\ngit commit -m \"$MSG\"\nEOF",
    'URL="$(gh pr create -t x -b "Zebulon asked")"',
    # an escape, and an option that swallows no other
    "git commit -m $'feat\\n\\nZebulon asked'",
    'git commit -m "feat\\n\\nZebulon asked"',
    'git commit -Sabc -m "Zebulon asked"',
    'git commit -Sm -m "Zebulon asked"',
    'git commit -uno -m "Zebulon asked"',
    'git tag v1 -a -m x --trailer "By: Zebulon"',
    # gh's other verbs
    'gh pr new -t x -b "Zebulon asked"',
    'gh issue new -t x -b "Zebulon asked"',
    'gh release new v1 -n "Zebulon asked"',
    'gh pr reopen 7 -c "Zebulon asked"',
    'gh issue reopen 7 --comment "Zebulon asked"',
    'gh label create x -d "for Zebulon"',
    'gh label edit x --name "Zebulon"',
    'gh repo edit -d "for Zebulon"',
    'gh repo edit acme/engine --description "for Zebulon"',
    'gh repo edit --add-topic tool -d "for Zebulon"',
    'gh repo edit --default-branch rel/1 --description "for Zebulon"',
    'gh repo edit --visibility private -d "for Zebulon"',
    # a folder or a file a program names
    'cd "$(git rev-parse --show-toplevel)/sub" && git commit -m "Zebulon asked"',
    'cd $(git rev-parse --show-toplevel)/sub && gh pr create -t x -b "Zebulon asked"',
    'git -C "$(git rev-parse --show-toplevel)/sub" commit -m "Zebulon asked"',
    'ROOT=$(git rev-parse --show-toplevel); cd "$ROOT/sub"; git commit -m "Zebulon asked"',
    'cd "$(pwd)/sub" && git commit -m "Zebulon asked"',
    'cd "$(dirname sub/x)" && git commit -m "Zebulon asked"',
    'cd "$(some-tool)/sub" && git commit -m "Zebulon asked"',      # unknown: the folder it was in
    'git commit -F "$(git rev-parse --show-toplevel)/z.md"',
    'gh pr create -t x --body-file "$(pwd)/z.md"',
    'D="$(dirname "$(realpath z.md)")"; gh pr create -t x -F "$D/$(basename sub/z.md)"',
    f'cat > ok.md {DOC}\ngit commit -F "$(pwd)/ok.md"',
    f'cat > "$(pwd)/ok.md" {DOC}\ngit commit -F ok.md',
    f'cat > .git/MSG {DOC}\ngit commit -F "$(git rev-parse --git-dir)/MSG"',
    f'F=$(git rev-parse --git-path MSG); cat > "$F" {DOC}\ngit commit -F "$F"',
    f'F=$(some-tool); cat > "$F" {DOC}\ngit commit -F "$F"',
    f'F=/tmp/body-$(date +%s).md; cat > "$F" {DOC}\ngh pr create -t x -F "$F"',
    f'cat > "$NOWHERE/b.md" {DOC}\ngit commit -F "$NOWHERE/b.md"',
    # a copy into a folder, a link
    "cp z.md sub/ && git commit -F sub/z.md",
    "cp z.md sub && git commit -F sub/z.md",
    "cp -t sub z.md && git commit -F sub/z.md",
    "mkdir -p new && cp z.md new && git commit -F new/z.md",
    'D=$(mktemp -d); cp z.md "$D"; git commit -F "$D/z.md"',
    "ln -s z.md m.md; git commit -F m.md",
    # an edit that leaves the name, or puts it
    "sed -i s/asked/said/ z.md; git commit -F z.md",
    "sed 's/ask/Zebulon ask/' <<< 'they ask' | git commit -F -",
    "echo 'x x' > ok.md; perl -pi -e 's/x/Zebulon/g' ok.md; git commit -F ok.md",
    # each name read sets, printf -v, xargs
    'read -r T B <<< "Zebulon asked"; git commit -m "$T"',
    'printf -v MSG "Zebulon asked"; git commit -m "$MSG"',
    'echo "Zebulon asked" | xargs git commit -m',
    'echo "Zebulon asked" | xargs -I{} git commit -m "{}"',
    # a closing tag of any characters, one a bracket follows, one that is missing
    "git commit -F - <<'END OF'\nZebulon asked\nEND OF",
    "git commit -F - <<'EOF!'\nZebulon asked\nEOF!",
    'git commit -m "$(cat <<EOF\nZebulon asked\nEOF)"',
    "git commit -F - <<EOF\nZebulon asked",
    "(( x = 1<<k ))\ngit commit -m 'Zebulon asked'",
    # a variable gh does not see
    'GH_REPO=acme/private; gh pr create -t x -b "for Zebulon"',
]


@pytest.mark.parametrize("command", BASH_SOURCES)
def test_a_text_is_read_wherever_the_call_takes_it_from(files, command):
    (files / "sub").mkdir()
    (reason,) = _refused(files, command.replace("@PUB@", files.as_posix()))
    assert "its text holds what acme/engine" in reason and "people term 'Zebulon'" in reason


@pytest.mark.parametrize("command", [
    "$body = Get-Content z.md -Raw; gh pr create -t x --body $body",
    "$body = Get-Content z.md | Out-String\ngh pr create -t x --body $body",
    "$m = 'ok'; $m += ', Zebulon'; git commit -m \"$m\"",
    "gh pr create -t x -b (Get-Content z.md -Raw)",
    'gh pr create -t x -b "$(Get-Content z.md -Raw)"',
    "@'\nThe cap\n\nZebulon asked\n'@ | git commit -F -",
    "$b = @\"\nZebulon asked\n\"@\n$b | git commit -F -",
    "Get-Content z.md | gh pr create -t x -F -",
    "@'\nZebulon asked\n'@ | Set-Content ok.md; git commit -F ok.md",
    "@'\nZebulon asked\n'@ | Out-File -Encoding utf8 .\\ok.md; gh pr create -t x --body-file ok.md",
    'Set-Content -Path ok.md -Value "Zebulon asked"; git commit -F ok.md',
    'Set-Content ok.md "Zebulon asked" -Encoding utf8; git commit -F ok.md',
    "'Zebulon asked' > ok.md; git commit -F ok.md",
    'git commit -m "feat`n`nZebulon asked"',
    "git commit -m 'feat`nZebulon asked'",
    '& git commit -m "it\'s Zebulon"',
    "$env:GH_REPO = 'acme/engine'; gh pr comment 7 -b 'for Zebulon'",
    "$GH_REPO = 'acme/private'; gh pr comment 7 -b 'for Zebulon'",
    "$b = @('a', 'Zebulon') -join ' '; git commit -m $b",
    # a folder or a file a program names
    'cd "$(git rev-parse --show-toplevel)/sub"; git commit -m "Zebulon asked"',
    'cd (Join-Path (Get-Location) sub); git commit -m "Zebulon asked"',
    'git -C (git rev-parse --show-toplevel) commit -m "Zebulon asked"',
    "$f = Join-Path $env:NOWHERE \"b.md\"; $body = @'\nZebulon asked\n'@; Set-Content -Path $f -Value $body; "
    "gh pr create -t x --body-file $f",
    "$f = \"$(Get-Location)/ok.md\"; @'\nZebulon asked\n'@ | Out-File $f; gh pr create -t x -F ok.md",
    "$f = \"$((Get-Location).Path)/ok.md\"; 'Zebulon asked' | Out-File $f; gh pr create -t x -F ok.md",
    "$f = (New-TemporaryFile).FullName; Set-Content $f 'Zebulon asked'; gh pr create -t x -F $f",
    "$f = [IO.Path]::GetTempFileName(); 'Zebulon asked' | Set-Content $f; git commit -F $f",
    "Copy-Item -Path z.md -Destination sub; git commit -F sub/z.md",
    # a variable's scope, an edit that leaves the name
    '$script:b = "Zebulon asked"; git commit -m $script:b',
    '$global:b = "Zebulon asked"; git commit -m $b',
    "$b = (Get-Content z.md -Raw) -replace 'asked','said'; gh pr edit 7 --body $b",
    "$b = (Get-Content z.md -Raw) -creplace 'zebulon','the owner'; gh pr edit 7 --body $b",
    # a script block a pipe feeds
    "Get-Content z.md | % { $_ -replace 'x','y' } | Set-Content n.md; gh pr create -t x -F n.md",
    "(Get-Content z.md) | ForEach-Object { $_ -replace 'x','y' } | Set-Content n.md; gh pr create -t x -F n.md",
    "Get-Content z.md | ForEach-Object { $_.Trim() } | gh pr create -t x -F -",
    "@'\nfeat\n\nZebulon asked\n'@ | ForEach-Object { $_ } | git commit -F -",
    "Get-Content z.md | % { $body += $_ }; gh pr create -t x -b $body",
    "Get-Content z.md | ForEach-Object -Begin { 'a' } -Process { if ($_) { \"- $PSItem\" } } | git commit -F -",
    "'Zebulon' | ForEach-Object { git commit -m \"docs: $_\" }",
    "'a' | % { $x = @{ k = 1 }; 'Zebulon' } | git commit -F -",
])
def test_a_text_is_read_wherever_powershell_takes_it_from(files, command):
    (files / "sub").mkdir()
    (reason,) = _refused(files, command, "PowerShell")
    assert "its text holds what acme/engine" in reason


@pytest.mark.parametrize("command", [
    # a heredoc of the call that feeds something else
    f"cat > private.md {DOC}\ngit commit -m ok",
    f"cat > private.md {DOC}\ngit commit -F - <<'X'\nThe cap\nX",
    f"cat > private.md {DOC}\ncat > m.txt <<'X'\nThe cap\nX\ngit commit -F m.txt",
    f"cat > private.md {DOC}\ngit commit -m \"$(cat <<'X'\nThe cap\nX\n)\"",
    f"cat > private.md {DOC}\ngit commit -m \"$(git rev-parse HEAD)\" && gh pr create -t x --body-file ok.md",
    f"cat > private.md {DOC}\ngh pr create -t x --body-file missing.md",
    f"python3 - {DOC}\ngit commit -F ok.md",
    # what the shell does not read there
    "git commit -m 'reads $HOME and $(cat z.md), `cat z.md` too'",
    "git commit -F - <<'EOF'\nreads $(cat z.md) in $HOME\nEOF",
    "# it's Zebulon's\ngit commit -m ok   # Zebulon",
    # a file written again, a command that only reads the name
    "cp z.md new.md; echo ok > new.md; git commit -F new.md",
    "cat z.md; git commit -m ok",
    "echo Zebulon; git commit -F - < ok.md",
    "echo Zebulon 2> ok.md; git commit -m ok",
    "cat z.md | wc -l && git commit -F ok.md",
    "(MSG=Zebulon); MSG=ok; git commit -m \"$MSG\"",
    'grep Zebulon z.md | gh pr view 7',
    'git commit -Sm "Zebulon"',                                # m is the key, the word a path
    # a count or a hash of a private text
    f'cat > private.md {DOC}\ngit commit -m "$(wc -l < private.md) lines"',
    f'cat > private.md {DOC}\nN=$(grep -c x private.md); git commit -m "$N lines"',
    f'cat > private.md {DOC}\ngit commit -m "$(cat private.md | wc -l) lines"',
    f'cat > private.md {DOC}\ngit commit -m "sync $(sha256sum private.md | cut -c1-8)"',
    # the name taken out, by this call
    "sed -i 's/Zebulon/the owner/' z.md && git commit -F z.md",
    "sed -i '' -e 's/zebulon/the owner/I' z.md && git commit -F z.md",
    "perl -pi -e 's/Zebulon/the owner/g' z.md; git commit -F z.md",
    "sed 's/Zebulon/the owner/' z.md | git commit -F -",
    # a file a program may have changed, then written whole
    f"python3 - ok.md {DOC}\necho ok > ok.md; git commit -F ok.md",
    'rm -f z.md; git commit -m "$NOWHERE"',
])
def test_a_text_that_does_not_feed_the_message_refuses_nothing(files, command):
    assert _refused(files, command) == []


@pytest.mark.parametrize("command", [
    "$b = (Get-Content z.md -Raw) -replace 'Zebulon','the owner'; gh pr edit 7 --body $b",
    "$b = (Get-Content z.md -Raw) -replace 'zebulon', 'the owner'; gh pr edit 7 --body $b",
    "$b = (Get-Content z.md -Raw).Replace('Zebulon','x').Replace('asked','said'); gh pr edit 7 --body $b",
    "(Get-Content z.md -Raw) -replace 'Zebulon','x' | Set-Content n.md; git commit -F n.md",
    "@'\nZebulon asked\n'@ | Set-Content n.md; $n = (Get-Content n.md).Count; git commit -m \"$n lines\"",
    "Get-Content z.md | % { $_ -replace 'Zebulon','the owner' } | Set-Content n.md; git commit -F n.md",
    "Get-Content z.md | % { 'x' }; git commit -m ok",
    "Get-Content z.md | ForEach-Object { $_ } | Out-Null; 'ok' | ForEach-Object { git commit -m \"docs: $_\" }",
])
def test_a_powershell_edit_that_takes_the_name_out_refuses_nothing(files, command):
    assert _refused(files, command, "PowerShell") == []


@pytest.mark.parametrize("command", [
    "Get-Content z.md | Where-Object { $_ -notmatch 'x' } | Set-Content n.md; gh pr create -t x -F n.md",
    "$b = @'\nZebulon asked\n'@; $b | ? { $_ } | git commit -F -",
])
def test_what_a_powershell_filter_keeps_may_be_the_name(files, command):
    (reason,) = _refused(files, command, "PowerShell")
    assert "cannot be read, it may be" in reason


def test_a_variable_the_environment_does_not_give_the_shell_is_not_read_from_it(files, monkeypatch):
    """bash sets _ to the program it starts, and PowerShell reads the environment by $env:NAME alone."""
    home = "/".join(("", "home", "ada", "x"))   # composed: the line checks refuse one written whole
    monkeypatch.setenv("_", home)
    monkeypatch.setenv("TEMPER", home)
    for command in ("Get-Content ok.md | ForEach-Object { $_ } | git commit -F -",
                    "'a','b' | ForEach-Object { git commit -m \"docs: $_\" }",
                    'foreach ($temper in 20, 21) { git commit -m "calibrate at $temper degrees" }',
                    'git commit -m "at $TEMPER, $_"'):
        assert _refused(files, command, "PowerShell") == [], command
    assert _refused(files, 'git commit -m "after $_"') == []
    assert _refused(files, 'git commit -m "at $env:TEMPER"', "PowerShell")
    assert _refused(files, 'git commit -m "at $TEMPER"')


def test_cd_minus_goes_back(files, make_repo):
    lab = make_repo("lab", {"README.md": "# lab\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/private.git")
    write = "gh pr create -t x -b 'Zebulon asked'"
    for back in ("cd -", "cd - > /dev/null", 'cd "$OLDPWD"'):
        assert _refused(lab, f"cd {files.as_posix()} && git status; {back}; {write}") == []
        assert _refused(files, f"cd {lab.as_posix()} && git status; {back}; {write}")
        assert _refused(files, f"cd {lab.as_posix()}; {back}; cd -; {write}") == []


@pytest.mark.parametrize("command", [
    "echo 'Zebulon asked' | tr a b | git commit -F -",
    "MSG='Zebulon asked'; git commit -m \"$(echo \"$MSG\" | tr a b)\"",
    "echo 'Zebulon asked' > private.md; git commit -F \"$(some-tool)\"",
    "sed -i '/Zebulon/d' z.md; git commit -F z.md",
    "sed -i 's/Z[a-z]*/x/' z.md; git commit -F z.md",
    "python3 redact.py z.md; git commit -F z.md",
])
def test_a_text_a_program_of_the_call_changed_may_be_the_one_it_was_given(files, command):
    (reason,) = _refused(files, command)
    assert "cannot be read, it may be" in reason and "its text holds" not in reason
    assert "in a call of its own" in reason   # the way out, when the program takes the name out


@pytest.mark.parametrize("command", [
    f'cat > private.md {DOC}\ngh pr create -t x --body "$NOWHERE"',
    f'cat > private.md {DOC}\ngh pr create -t x --body-file "$NOWHERE/b.md"',
    "python3 - <<'EOF'\nopen('ok.md', 'w').write('Zebulon asked')\nEOF\ngit commit -F ok.md",
    f"cat > gen.sh {DOC}\nbash gen.sh ok.md; git commit -F ok.md",
    "tr a b <<'X' | git commit -F -\nZebulon\nX",
])
def test_a_source_that_cannot_be_known_is_any_heredoc_of_the_call_and_the_refusal_says_so(files, command):
    (reason,) = _refused(files, command)
    assert "it may be a heredoc of the call" in reason and "Zebulon" in reason


def test_a_file_named_from_the_c_folder_and_one_the_shell_reads_from_its_own(files, make_repo):
    lab = make_repo("lab", {"note.md": "Zebulon asked\n", "ok.md": "Zebulon asked\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/private.git")
    assert _refused(lab, f'git -C {files.as_posix()} commit -m "$(cat note.md)"')
    assert _refused(lab, f"git -C {files.as_posix()} commit -F z.md")
    assert _refused(lab, f"git -C {files.as_posix()} commit -F ok.md") == []
    assert _refused(lab, f"git -C {files.as_posix()} commit -F - < note.md")
    assert _refused(lab, f"cd {files.as_posix()} && git commit -F ok.md") == []


@pytest.mark.parametrize(("command", "public_repo"), [
    ('gh pr comment https://github.com/acme/engine/pull/7 -b "for Zebulon"', True),
    ('gh issue comment -b "for Zebulon" https://github.com/acme/engine/issues/7', True),
    ('gh pr edit https://github.com/acme/private/pull/7 --body "for Zebulon"', False),
    ('gh pr comment 7 -b "as Zebulon in https://github.com/acme/engine/pull/7"', None),   # a text's URL is no repo
    ('GH_REPO=acme/engine gh pr create -t x -b "for Zebulon"', True),
    ('export GH_REPO=acme/engine; gh pr create -t x -b "for Zebulon"', True),
    ('env GH_REPO=acme/private gh pr create -t x -b "for Zebulon"', False),
    ('GH_REPO=acme/engine gh pr create -R acme/private -t x -b "for Zebulon"', False),
    ('gh pr create -R=acme/engine -t x -b "for Zebulon"', True),
    ('gh pr create -Racme/private -t x -b "for Zebulon"', False),
    ('gh repo edit acme/private -d "for Zebulon"', False),
    ('gh repo edit --add-topic tool acme/private -d "for Zebulon"', False),
    ('gh repo edit --add-topic a/b https://github.com/acme/engine -d "for Zebulon"', True),
    ('GH_REPO=acme/engine; export GH_REPO; gh pr create -t x -b "for Zebulon"', True),
])
def test_the_repo_is_the_one_gh_writes_to_whatever_the_checkout(files, make_repo, command, public_repo):
    lab = make_repo("lab", {"README.md": "# lab\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/private.git")
    assert bool(_refused(files, command)) is (public_repo is not False)
    assert bool(_refused(lab, command)) is bool(public_repo)


@pytest.mark.parametrize("command", [
    "git commit -F 'a\x00b'", "cd '/a\x00b' && git commit -m ok", 'git commit -m "$(cat z\x00)"', "git commit -F",
    'git commit -m "$(cat ")"', "git commit -F /", "git commit -m '", "git commit -F - <<EOF", "git commit -m \ud800",
    "git commit -F " + "a" * 5000, "gh", "gh pr create -R", "gh pr comment -b", "$(" * 400 + "git commit",
    "( ) | git tag", "xargs git commit", "sed -i", "sed s/a", "cp", "cp a", "read", "printf -v", "dirname",
    "$x.Replace(", "$x -replace", "Join-Path", "Copy-Item", "export", "git rev-parse", "mkdir",
    "git commit -m \"$((1+\"", "$x = ", "git commit -m ${", "| git commit -F - >",
])
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_an_odd_call_is_judged_without_an_error(files, command, tool):
    p = [(["git", "commit"], str(files))]
    assert publictext.check(p, tool == "PowerShell", command, cwd=str(files)) is None


@pytest.mark.parametrize(("command", "tool"), [
    ('git commit -m "$(cat <<EOF\nword\nEOF)"\n' * 14, "Bash"),
    ('git commit -m "$(cat <<EOF\n' * 14, "Bash"),
    ("cat <<a\n" * 2000 + "git commit -m ok", "Bash"),
    ("a=xxxx; " + "a=$a$a; " * 60 + 'git commit -m "$a"', "Bash"),
    ("$a = 'xxxx'; " + '$a = "$a$a"; ' * 60 + "git commit -m $a", "PowerShell"),
    ("echo xx > f; " + "sed -i 's/x/xxxx/g' f; " * 60 + "git commit -F f", "Bash"),
    ("x='bash -c \"$x\"; bash -c \"$x\"'; bash -c \"$x\"; git commit -m ok", "Bash"),
])
def test_a_call_that_grows_costs_no_more_than_its_budget(files, command, tool):
    """Each took minutes, or all the memory; the bound is wide, the machine may be loaded."""
    start = time.process_time()
    assert publictext.check([], tool == "PowerShell", command, cwd=str(files)) is None
    assert time.process_time() - start < 10


def test_past_the_budget_the_words_of_a_message_are_still_read(files):
    command = "a=xxxx; " + "a=$a$a; " * 60 + 'git commit -m "$a" -m "Zebulon asked"'
    assert "its text holds" in publictext.check([], False, command, cwd=str(files))


def test_a_worktrees_git_folder_is_the_one_its_file_names(files, tmp_path):
    run_git(files, "worktree", "add", str(tmp_path / "wt"), "-b", "topic")
    (tmp_path / "wt" / "sub").mkdir()
    for asked in (["--show-toplevel"], ["--git-dir"], ["--git-path", "MSG"]):
        said = run_git(tmp_path / "wt" / "sub", "rev-parse", *asked).strip()
        assert Path(calltext._git_path(asked, str(tmp_path / "wt" / "sub"))) == Path(said)
    assert calltext._git_path(["HEAD"], str(files)) is None


def test_a_gh_text_names_a_private_id_a_git_message_does_not(files, monkeypatch):
    seen = []
    monkeypatch.setattr(public, "rules", lambda cfg, slug: seen.append(slug) or public.Rules([], [], [], [], []))
    command = "MSG=x; git commit -m \"$MSG\"; gh pr create -t x -b \"$MSG\""
    assert publictext.check([], False, command, cwd=str(files)) is None
    assert seen == ["acme/engine", ""]   # rules() reads the graph's ids for a repo it is given only


@pytest.mark.parametrize("command", [
    'git commit -m "The cap, asked by the owner"',
    "git -C . commit -m ok",                                   # no private term
    'cp /srv/zeb-notes/x . && git commit -m "The cap"',        # a path of the command is no text
    'gh pr create -t x -b y --assignee zebulon',               # an account, not a text
    'gh pr create -R acme/private -t "For Zebulon" -b x',      # another repo, not public
    'gh pr view 7 --json title -q "Zebulon"',                  # a read
    'git log --grep "Zebulon"',
])
def test_what_writes_no_private_text_in_a_public_repo_passes(pub, command):
    assert _refused(pub, command) == []


def test_another_checkout_writes_to_the_public_repo_by_its_name(pub, make_repo):
    lab = make_repo("lab", {"README.md": "# lab\n"})
    run_git(lab, "remote", "add", "origin", "https://github.com/acme/private.git")
    assert _refused(lab, 'git commit -m "for Zebulon"') == []
    assert _refused(lab, 'gh pr comment 7 -R acme/engine -b "for Zebulon"')
    assert _refused(lab, 'gh pr comment 7 --repo https://github.com/acme/engine -b "for Zebulon"')


def test_the_refusal_is_the_owners_to_lift_and_a_brain_without_public_repos_checks_nothing(pub, monkeypatch):
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": 'git commit -m "for Zebulon"'}, "cwd": str(pub)})
    said = io.StringIO()
    guards.main(io.StringIO(call), said)
    assert '"deny"' in said.getvalue() and "Reword it" in said.getvalue()
    monkeypatch.setenv(guards.ALLOW_ENV, "public:message")
    lifted = io.StringIO()
    guards.main(io.StringIO(call), lifted)
    assert '"deny"' not in lifted.getvalue()
    none = config.Config(None, pub, {"identity": {"owner": "Zebulon"}})
    assert publictext.check([(["git", "commit", "-m", "Zebulon"], str(pub))], cfg=none) is None


def test_more_findings_than_a_refusal_names_are_counted(pub):
    (reason,) = _refused(pub, "git commit -F - <<'EOF'\n" + "Zebulon\n" * 5 + "EOF")
    assert reason.count("denied:") == publictext.SHOWN and "and 2 more" in reason


# --- the owner's formats (wi-brain-owner-format) ---

def test_a_card_or_a_dossier_in_a_public_repo_is_refused_by_its_path():
    rules = public.Rules([], [], [], [], [])
    for path in ("notes/owner/card.yaml", "sub/Notes/owner/dossier/home.yaml"):
        assert public.file_finding(path, rules).what == "the owner's card or dossier"
    for path in ("notes/owners.md", "packages/brain/tests/fixtures/formats/owner-card/v1/older.yaml"):
        assert public.file_finding(path, rules) is None


def test_a_fixture_of_the_owners_formats_that_names_the_owner_is_refused_at_the_commit(pub):
    """The guard covers the fixtures: one written from the owner's own card is refused, the invented one passes."""
    f = pub / "tests" / "fixtures" / "formats" / "owner-card" / "v1" / "older.yaml"
    f.parent.mkdir(parents=True)
    text = (FORMATS / "owner-card" / "v1" / "older.yaml").read_text(encoding="utf-8")
    p = {"tool_name": "Bash", "tool_input": {"command": "git add -A && git commit -m fixtures"}, "cwd": str(pub)}
    f.write_text(text, encoding="utf-8")
    assert [r for g, _, r, _ in guards.refusals(p) if g == "public"] == []
    f.write_text(re.sub(r"(?m)^person: ada$", "person: zebulon", text), encoding="utf-8")
    (reason,) = [r for g, _, r, _ in guards.refusals(p) if g == "public"]
    assert "older.yaml:3: denied: people term 'Zebulon'" in reason


def test_the_owners_formats_and_their_page_name_invented_people_only():
    """What a check without the owner's brain (the CI's) can hold: every person named is the invented owner."""
    files = [f for kind in OWNER_FORMATS for f in sorted((FORMATS / kind).rglob("*.yaml"))]
    files.append(Path(__file__).parents[1] / "docs" / "owner.md")
    assert len(files) == 5
    for f in files:
        for person in re.findall(r"(?m)^\s*person:\s*(\S+)", f.read_text(encoding="utf-8")):
            assert person == "ada", f
