"""A command line read as the shell cuts it (brain.shellread), for the items a session wrote and the programs it waits for."""

import random
import subprocess
import time

import pytest
from test_capture import _bash

from brain import shellread
from brain.shellread import INNER, read, runs


@pytest.mark.parametrize("line, commands", [
    ("a b; c && d || e | f & g", [["a", "b"], ["c"], ["d"], ["e"], ["f"], ["g"]]),
    ("a 'b; c' \"d | e\" f\\ g", [["a", "b; c", "d | e", "f g"]]),
    ("a 'don'\\''t' && b", [["a", "don't"], ["b"]]),
    ('a "say \\"b; c\\" \\n" d', [["a", 'say "b; c" \\n', "d"]]),
    ("a $'it\\'s' b", [["a", "it's", "b"]]),
    ("a  # the item's tree\nb  # c; d\ne #", [["a"], ["b"], ["e"]]),
    ("a b#c \"x\n\n#63\" && d", [["a", "b#c", "x\n\n#63"], ["d"]]),
    ("a \\\n  b\r\nc", [["a", "b"], ["c"]]),
    ("a > f.txt 2>&1 | b 2>/dev/null >&2 &> g; c < d >> e", [["a"], ["b"], ["c"]]),
    ("cat > n.md <<'END-MSG' && b\nit's; c\nEND-MSG\nd", [["cat"], ["b"], ["d"]]),
    ("cat <<-\\EOF <<X; b\n\tc\n\tEOF\nd\nX\ne", [["cat"], ["b"], ["e"]]),
    ("grep '<<<<<<<' f; b", [["grep", "<<<<<<<", "f"], ["b"]]),
    ('jq . <<< "$x"; b', [["jq", "."], ["b"]]),
    ("x=$((1 << 2)); ((i++)); b", [["x=$" + INNER], ["b"]]),
    ("URL=$(a b --t 'c'); echo $URL", [["URL=$" + INNER], ["a", "b", "--t", "c"], ["echo", "$URL"]]),
    ("a --body \"$(cat <<'EOF'\nsay \"b\" (it's)\nEOF\n)\" --title 'c'", [["a", "--body", "$" + INNER, "--title", "c"], ["cat"]]),
    ("(a; b c) 2>&1 | d", [["a"], ["b", "c"], ["d"]]),
    ("A=(b c); d <(e f) `g h`", [["A=" + INNER], ["d", INNER], ["e", "f"], ["g", "h"]]),
    ("f() { a; }; for i in x y; do b $i; done", [["{", "a"], ["}"], ["for", "i", "in", "x", "y"], ["do", "b", "$i"], ["done"]]),
    ("a '' \"\"", [["a", "", ""]]), ("", []), ("  \n;", []),
    ("if [[ $f =~ \\.(py|sh)$ && -f x ]]; then a; fi", [["if", "[[", "$f", "=~", ".(py|sh)$", "&&", "-f", "x", "]]"], ["then", "a"], ["fi"]]),
    ('x=$(case "$1" in py|node) a;; (*) b ;; esac); c', [["x=$" + INNER], ["case", "$1", "in"], ["a"], ["b"], ["esac"], ["c"]]),
])
def test_what_bash_would_run(line, commands):
    assert read(line) == (commands, True)


@pytest.mark.parametrize("line, commands", [
    ("a `\n  b 'it''s' \"x \"\"y\"\" `\"z`\"\"", [["a", "b", "it's", 'x "y" "z"']]),
    ("$b = @'\nit's (c); d\n'@\ne --body $b", [["$b", "=", "@it's (c); d"], ["e", "--body", "$b"]]),
    ("& C:\\x\\python.exe -m a; b | % { c $_ }", [["C:\\x\\python.exe", "-m", "a"], ["b"], ["%"], ["c", "$_"]]),
    ("a ${env:X} b", [["a", "${env:X}", "b"]]),
    ("$f = @(\n 'a.ps1'\n 'b.ps1'\n)\nc $f", [["$f", "=", "@" + INNER], [""], [""], ["c", "$f"]]),
    ("$h = @{ python = '3'; node = '2' }; a <# b\nc #> d", [["$h", "=", "@"], ["a", "d"]]),
    ("a | ? { $_ -in @{ b = 1 } } | c", [["a"], ["?"], ["$_", "-in", "@"], ["c"]]),
])
def test_what_powershell_would_run(line, commands):
    assert read(line, powershell=True) == (commands, True)


@pytest.mark.parametrize("line", ["a 'b", 'a "b', "a $(b", "a `b", "cat <<EOF\nb", "cat <<EOF", "a $((1", "$(" * 40, "a <<"])
def test_a_line_left_open_says_so(line):
    assert read(line)[1] is False


@pytest.mark.parametrize("words, got", [
    ("X=1 Y+=2 a b", "a b"), ("timeout -k 5 60 nice -n 10 a b", "a b"), ("env -u X Y=1 a", "a"), ("do ! a", "a"),
    ("command -v a", ""), ("command a b", "a b"), ("$x = a b", "a b"), ("$env:X=1 a", "a"), ("timeout 60", "timeout 60"), ("X=1", ""), ("xargs -n 1 a b", "a b")])
def test_the_program_a_command_runs(words, got):
    assert runs(words.split()) == got.split()


@pytest.mark.parametrize("line, got", [
    ("B=~/.local/bin/brain; $B --root $PWD item close x", ["~/.local/bin/brain --root $PWD item close x"]),
    ('cd /x && R="--root C:/y" && "${B}" $R item && brain $R item', ["cd /x", "${B} --root C:/y item", "brain --root C:/y item"]),
    ("T='a b'; gh --title \"$T\" \"on $T\"", ["gh --title [a b] [on $T]"]), ('B="uv run brain"; $B sync', ["uv run brain sync"]),
    ("B=a; B=b; $B c", ["$B c"]), ("B=$(which a); $B c", ["which a", "$B c"]), ("for B in a b; do $B; done", ["for B in a b", "$B"]),
    ("export B=a; $B", ["export B=a", "a"]), ('G="/c/Program Files/gh"; "$G" pr', ["[/c/Program Files/gh] pr"]),
    ("T=a; read -r T < f; b $T", ["read -r T", "b $T"]), ("B=" + "x" * 500 + "; $B", ["$B"])])
def test_a_variable_the_line_sets_once_is_followed(line, got):
    said = [" ".join(f"[{w}]" if " " in w else w for w in words) for words in shellread.programs(read(line)[0]) if words]
    assert said == got


def test_powershells_names_have_no_case():
    assert [w for w in shellread.ran("$t = 'a'\n$T = 'b'\nc $t", True)[0]] == [["c", "$t"]]
    assert shellread.ran('$G = "C:\\a b\\gh.exe"\n& $g pr', True)[0] == [["C:\\a b\\gh.exe", "pr"]]


def test_powershells_variable_is_followed():
    line = '$b = "C:\\x\\brain.exe"\n& $b item close x'
    assert [w for w in shellread.programs(read(line, True)[0], True) if w] == [["C:\\x\\brain.exe", "item", "close", "x"]]


@pytest.mark.parametrize("line, got", [
    ("bash -lc 'cd /x && a \"b c\"'; d", (["cd /x", "a b c", "d"], True)), ("sh x.sh -c 'a'", (["sh x.sh -c a"], True)),
    ('pwsh -NoProfile -Command "a; b `$x"', (["pwsh -NoProfile -Command"], False)), ("bash -c 'a \"b'", (["a"], False)),
    ("timeout 60 bash -c a", (["a"], True)), ("bash -euo pipefail -c 'a b'", (["a b"], True)), ("bash -c", (["bash -c"], True)),
    ("bash -c \"bash -c 'bash -c \\\"bash -c a\\\"'\"", (["bash -c a"], True))])
def test_a_line_handed_to_another_shell_is_read(line, got):
    said, whole = shellread.ran(line)
    assert ([" ".join(w) for w in said], whole) == got


def test_a_line_handed_to_powershell_is_read_its_way():
    assert shellread.ran("pwsh -NoProfile -Command \"a 'it''s'; b\"") == ([["a", "it's"], ["b"]], True)


def test_names_and_options():
    assert [shellread.name_of(w) for w in ("C:\\x\\Python.EXE", "./run.sh", "/usr/bin/git", "gh")] == ["python", "run.sh", "git", "gh"]
    assert shellread.without(["-q", "--with", "x", "--with=y", "a", "-b"], ("--with",)) == ["a", "-b"]


def test_a_long_or_odd_line_is_read_in_a_moment():
    rng = random.Random(5)
    bits = list(" \n;|&()<>'\"`\\#$={}@") + ["a", "<<", "<<<", "$(", "$((", "2>&1", "EOF", "é", "\x0b", "\u00a0", "\x00"]
    t0 = time.perf_counter()
    for _ in range(3_000):
        line = "".join(rng.choice(bits) for _ in range(rng.randint(1, 30)))
        for powershell in (False, True):
            commands, whole = read(line, powershell)
            assert all(commands) and isinstance(whole, bool)
    for bit in ("a\"b\"", "'\\''", "$(", "`", "<<", "\\\"", "a ", "(", "cat <<E\nE\n", "((", "$'"):
        read(bit * 30_000), read(bit * 30_000, True)
    assert time.perf_counter() - t0 < 20


@pytest.mark.skipif(not _bash(), reason="no bash here")
def test_the_words_are_bashs_own():
    """Each word as bash itself hands it over, on lines made of quotes, escapes and comments."""
    rng = random.Random(3)
    bits = ["a", "b c", " ", " ", "'", "'", '"', '"', "\\'", '\\"', "\\\\", "#", " # it's", "\n", "'\\''", "'x; y'", '"x | y"']
    lines = ["".join(rng.choice(bits) for _ in range(rng.randint(2, 12))) for _ in range(400)]
    lines = [x for x in lines if read(x)[1] and len(read("p " + x)[0]) == 1]
    script = "p() { printf '<%s>' \"$@\"; printf '\\n--\\n'; }\n" + "".join(f"p {x}\necho ==\n" for x in lines)
    out = subprocess.run([_bash(), "-s"], input=script.encode(), capture_output=True, timeout=60).stdout.decode()
    assert len(lines) > 100
    got = [part.split("\n--\n")[0].lstrip("\n") for part in out.split("==\n")[:len(lines)]]
    want = ["".join(f"<{w}>" for w in read("p " + x)[0][0][1:]) or "<>" for x in lines]
    assert [(x, g) for x, g, w in zip(lines, got, want) if g != w.lstrip("\n")] == []
