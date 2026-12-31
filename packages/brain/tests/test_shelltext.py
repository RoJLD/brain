"""A shell's quoting resolved for the public text guard (brain.shelltext): what stays bare is the shell's syntax, what is
quoted is hidden from it and comes back whole."""

import pytest
from brain import guards, shelltext

WORDS = [
    (False, "echo a#b c", [["echo", "a#b", "c"]]),
    (False, "echo a^{b} {c}/{d}; echo e", [["echo", "a^{b}", "{c}/{d}"], ["echo", "e"]]),
    (False, "echo a \\\n b", [["echo", "a", "b"]]),
    (False, "echo $'\\x41\\u00e9\\103\\\\x41'", [["echo", "Aé" "C\\\\x41"]]),
    (True, 'echo "a ""b"" c"', [["echo", 'a "b" c']]),
    (True, "echo @'\n$x \"y\"\n'@", [["echo", '$x "y"']]),
    # (PowerShell, the text, the words guards.segments splits it into, by command)
    (False, "echo 'a; b' \"c | d\" e\\ f", [["echo", "a; b", "c | d", "e f"]]),
    (False, "echo a # b\necho c", [["echo", "a"], ["echo", "c"]]),
    (False, "echo $'it\\'s'; echo x", [["echo", "it's"], ["echo", "x"]]),
    (True, "echo 'it''s; x' \"a `\"b`\"\"", [["echo", "it's; x", 'a "b"']]),
]


# (the ${...} that ends where bash ends it, whether it stands in double quotes)
ENDS = [
    ("${S%%\\{*}", False), ("${S#*{}", False), ("${S%%{*}", True), ("${S:-${S#*{}}", True), ("${S:-${S#*{}}", False),
    ("${V:-$(awk '{print $1}' VERSION)}", False), ("${V:-'{}'}", False), ("${V:-$(git log -1 --format='{%h}')}", False),
    ("${M:-$(awk '{print}' z.md)}", True), ("${V:-`awk '{print}' z.md`}", False), ('${V:-"}"}', False),
    ("${V:-$'\\'}'}", False), ("${V:-\\}}", False), ("${M:-it's}", True), ("${M#'}'}", True),
    ('${V:-"$(echo ")}")"}', True), ("${V:-$(echo ')}' a)}", False), ("${V:-$(echo a # )}\n)}", False), ("${V:-`echo }`}", False),
    ("${V:-$( (echo a) # it's }\n)}", False), ("${V:-{}", False), ("${V:-'}'}", True), ("${V:-$'}'}", True),
    ("${V:-`echo '\"{'`}", True),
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
    ("cat <<\\EOF\na $x\nEOF\necho b", "a $x\n"),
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


def test_a_heredoc_in_a_substitution_ends_at_its_tag_and_the_closing_brace():
    code, docs = _lex("echo $(cat <<EOF\na\nEOF) b")
    assert docs == ["a\n"] and code.endswith(" b")


def test_a_powershell_here_string_expands_its_variables_only_in_double_quotes():
    assert "$x" in _lex('echo @"\n$x\n"@', True)[0] and "$x" not in _lex("echo @'\n$x\n'@", True)[0]


def test_an_expansion_is_kept_up_to_its_own_brace():
    for text in ("${A:-x}", "${A:-${B}}", "${A[0]}"):
        code, _ = _lex(f"echo {text} c")
        inner = code[code.index(shelltext.SUB) + 1:code.index(shelltext.END)]
        assert inner.translate(shelltext.SHOW) + "}" == text and code.endswith(" c")
    assert shelltext.UNKNOWN in _lex("echo ${A:-x")[0]


def test_a_powershell_block_is_a_text_to_run_only_where_a_pipe_feeds_it():
    assert shelltext.SUB in _lex("gc a | % { $_ }", True)[0]
    assert _lex("gc a | % -Begin { 1 } -Process { @{ k = 2 } }", True)[0].count(shelltext.SUB) == 2
    assert shelltext.SUB not in _lex("if ($x) { a }", False)[0]
    assert "{" in _lex("while (1) { a }", True)[0]


@pytest.mark.parametrize(("text", "quoted"), ENDS)
def test_an_expansion_ends_at_its_own_brace(text, quoted):
    code, _ = _lex(f'echo "{text}"; echo b' if quoted else f"V={text}; echo b")
    held = code[code.index(shelltext.SUB) + 1:code.index(shelltext.END)]
    assert _shown(held.translate(shelltext.SHOW)) == text[:-1]
    assert code.endswith("; echo b")


def test_an_expansion_that_never_ends_hides_nothing_after_its_first_brace():
    assert _lex("V=${V:-$(echo }; echo b")[0].endswith("; echo b")
    many = "${V:-$(echo } " * 20_000   # each is looked at once, not each up to the end of the text
    assert _lex(many + "; echo b")[0].endswith("; echo b")


def test_a_heredoc_in_an_expansion_opens_no_quote_with_its_apostrophe():
    """wi-brain-message-guard-lows: the odd quote of the body paired with a later one of the call hid what is between."""
    body = "BODY=\"${BODY:-$(cat <<'EOF'\nIt's fixed.\nEOF\n)}\"; echo b; echo '{}'"
    assert _lex(body)[0].count("; echo") == 2
    assert _lex("V=\"${V:-$(cat <<A <<-'B'\nit's\nA\n\t}\"\n\tB\n)}\"; echo b")[0].endswith("; echo b")
    assert _lex("V=${V:-$(cat <<EOF\nit's\nEOF)}; echo b")[0].endswith("; echo b")
    assert _lex("V=${V:-$(echo $((1 <<2)) 'a'\n)}; echo b")[0].endswith("; echo b")   # a shift, no heredoc
    many = "${V:-$(cat <<a\n)} " * 5_000   # a tag no line closes is looked for once
    assert _lex(many + "; echo b")[0].endswith("; echo b")


def test_an_apostrophe_in_a_quoted_default_is_read_as_bash_and_as_dash():
    text = "echo \"${M:-it's}\"; echo b; echo '{}'"
    bash, dash = (shelltext.Lexer(text, False, [], dash=d) for d in (False, True))
    assert "; echo b" not in bash.code() and bash.forked
    assert dash.code().count("; echo") == 2 and dash.forked
    same = shelltext.Lexer("echo \"${M:-it}\" '${N:-it}' ${O:-'}'}", False, [])
    same.code()
    assert not same.forked   # out of double quotes both pair it


def test_the_expansions_that_never_close_are_looked_at_up_to_the_depth():
    """Past the first one the next is still read to its own brace; past DEPTH of them, to the first brace there is."""
    lexer = shelltext.Lexer("${A:-\"} ${V:-'}'}", False, [])
    lexer.code()
    assert lexer.endless == 1
    one = shelltext.Lexer("${A:-$(x } " * (shelltext.DEPTH + 3), False, [])
    one.code()
    assert one.endless == shelltext.DEPTH


def test_powershell_closes_no_brace_as_bash_does():
    code, _ = _lex("echo ${a'b}; echo b; echo 'c'", True)
    assert code.count("; echo") == 2 and shelltext.UNKNOWN in code
