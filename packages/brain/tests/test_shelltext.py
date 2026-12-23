"""A shell's quoting resolved for the public text guard (brain.shelltext): what stays bare is the shell's syntax, what is
quoted is hidden from it and comes back whole."""

import pytest
from brain import guards, shelltext

WORDS = [
    # (PowerShell, the text, the words guards.segments splits it into, by command)
    (False, "echo 'a; b' \"c | d\" e\\ f", [["echo", "a; b", "c | d", "e f"]]),
    (False, "echo a # b\necho c", [["echo", "a"], ["echo", "c"]]),
    (False, "echo $'it\\'s'; echo x", [["echo", "it's"], ["echo", "x"]]),
    (True, "echo 'it''s; x' \"a `\"b`\"\"", [["echo", "it's; x", 'a "b"']]),
]


def _lex(text, powershell=False):
    docs = []
    return shelltext.Lexer(text, powershell, docs).code(), docs


def _shown(text):
    return text.translate(shelltext.SHOW).replace(shelltext.NIL, "")


@pytest.mark.parametrize(("powershell", "text", "words"), WORDS)
def test_what_is_quoted_is_no_syntax_and_comes_back_whole(powershell, text, words):
    code, _ = _lex(text, powershell)
    assert [[_shown(w) for w in command] for command in guards.segments(code, powershell, {})] == words


@pytest.mark.parametrize(("text", "body"), [
    ("cat <<'EOF'\na $x\nEOF\necho b", "a $x\n"),
    ("cat <<-EOF\n\ta\n\tEOF\necho b", "\ta\n"),
    ("cat <<\"A B\"\na\nA B\necho b", "a\n"),
])
def test_a_heredoc_is_a_here_string_of_its_body(text, body):
    code, docs = _lex(text)
    assert docs == [body]
    assert code.startswith("cat  <<< ") and code.endswith("echo b") and body in _shown(code)


def test_a_heredoc_without_its_tag_is_read_once_as_the_rest_of_the_text():
    text = "cat <<EOF\n" + "cat <<X\n" * 50
    code, docs = _lex(text)
    assert max(map(len, docs)) < len(text) and len(code) < 3 * len(text)


def test_a_substitution_is_kept_as_a_text_to_run_and_past_the_depth_it_is_unknown():
    code, _ = _lex('echo "$(cat \'a b\')"')
    inner = code[code.index(shelltext.SUB) + 1:code.index(shelltext.END)]
    assert _shown(inner.translate(shelltext.SHOW)) == "cat a b"
    deep = "$(" * (shelltext.DEPTH + 1) + "x" + ")" * (shelltext.DEPTH + 1)
    code, _ = _lex(deep)
    for _ in range(shelltext.DEPTH):   # hidden once more in each substitution
        code = code.translate(shelltext.SHOW)
    assert shelltext.UNKNOWN in code and shelltext.UNKNOWN not in inner


def test_a_powershell_block_is_a_text_to_run_only_where_a_pipe_feeds_it():
    assert shelltext.SUB in _lex("gc a | % { $_ }", True)[0]
    assert _lex("gc a | % -Begin { 1 } -Process { @{ k = 2 } }", True)[0].count(shelltext.SUB) == 2
    assert shelltext.SUB not in _lex("if ($x) { a }", False)[0]
    assert "{" in _lex("while (1) { a }", True)[0]
