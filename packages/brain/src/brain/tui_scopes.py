"""The cockpit's scope selector (wi-brain-tui-scope-selector, SCOPE-7): ``p`` opens the scope tree, and the header's
breadcrumb opens any node above the one shown (brain.scopepick has the data).

Arrows fold and unfold, ``/`` filters, ``h`` shows the archived nodes, Enter shows a node: a project, or everything a
container holds added up. ``i`` says what a node is; ``+`` prepares the line that declares a new container under it: the
cockpit never writes scopes.yaml, which changes by a branch and a PR like the brain's other files. Without a scope tree,
``p`` opens the list of projects as before.
"""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.widgets import Input, Label, Select, Static, Tree

from . import agenda, boards, cockpit, cockpitroots, scopepick, scopes
from .cockpitwords import t
from .tui_boards import BoardTree
from .tui_words import Dialog

BRAIN = "brain:"   # the selector's answer for another brain: its path after it


class ScopeTree(BoardTree):
    BINDINGS = [Binding("g", "nothing", show=False), Binding("f", "nothing", show=False), Binding("x", "nothing", show=False),
                Binding("h", "screen.hidden", "Archived"), Binding("i", "screen.about", "Info"),
                Binding("plus", "screen.new", "New", key_display="+"), Binding("slash", "screen.find", "Search", key_display="/")]

    def action_nothing(self) -> None:
        """A board's key that means nothing here."""

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        event.stop()
        self.screen.choose(event.node.data or {})


class ScopeScreen(Dialog):
    """The scope tree; the node chosen is the answer (None: nothing changes)."""
    BINDINGS = [Binding("escape", "close", "Close")]
    CSS = """
    ScopeScreen { align: center middle; }
    #scopes { width: 92%; max-width: 130; height: 85%; border: round $accent; background: $surface; padding: 0 1; }
    #scopes ScopeTree { height: 1fr; }
    #scopes Input { display: none; }
    #scopes Input.on { display: block; }
    #scope-note { height: auto; max-height: 8; color: $text-muted; }
    """

    def __init__(self, cp, tree: scopes.Tree) -> None:
        super().__init__()
        self.cp, self.tree_, self.archived, self.words = cp, tree, False, ""
        self.per: dict = {}
        self.brains: list[dict] = []   # the other brains' nodes, read once in the worker
        self.making = ""   # the parent of the container + prepares

    def compose(self) -> ComposeResult:
        with Vertical(id="scopes"):
            yield Label(t("The scope tree: Enter shows a node and all it holds"))
            yield Input(id="scope-words")
            yield ScopeTree("scope-tree")
            yield Static(id="scope-note")

    def on_mount(self) -> None:
        self._draw()
        self.query_one(ScopeTree).focus()
        self._note("counting...")
        self.app.run_worker(self._count, thread=True, group="scopes", exit_on_error=False)
        if self.app.other_brains() or self.app.away:
            self.app.run_worker(self._roots, thread=True, group="scopes", exit_on_error=False)

    def _count(self) -> None:
        try:
            per, note = scopepick.counts(self.cp), ""
        except Exception as exc:  # noqa: BLE001 - the tree without its counts
            per, note = {}, f"no counts: {type(exc).__name__}: {exc}"
        self.app.call_from_thread(self._counted, per, note)

    def _roots(self) -> None:
        briefs = [cockpitroots.brief(r) for r in self.app.other_brains()]
        self.app.call_from_thread(self._rooted, cockpitroots.nodes(briefs, self.app.away))

    def _rooted(self, nodes: list[dict]) -> None:
        if self.is_mounted:
            self.brains = nodes
            self._draw()

    def _counted(self, per: dict, note: str) -> None:
        if self.is_mounted:
            self.per = per
            self._draw()
            self._note(note)

    def _note(self, text: str) -> None:
        self.query_one("#scope-note", Static).update(Text(text))

    def _draw(self) -> None:
        nodes = scopepick.nodes(self.tree_, self.per, self.cp.choices, cockpit.lang(), self.archived,
                                agenda.unseen(self.cp.root).names)
        nodes = [*nodes, *self.brains]
        if self.words.strip():
            nodes = boards.only(nodes, words=self.words)
        tree = self.query_one(ScopeTree)
        first = tree.cursor_node is None
        tree.show([("", nodes)], "")
        if first:
            at = f"scope:{scopes.GLOBAL if self.cp.every else self.cp.scope}"
            self.call_after_refresh(lambda: [tree.move_cursor(n) for n in _under(tree.root) if (n.data or {}).get("key") == at])

    def _here(self) -> dict:
        node = self.query_one(ScopeTree).cursor_node
        return (node.data or {}) if node is not None else {}

    def choose(self, n: dict) -> None:
        if n.get("kind") == "brain" and n.get("chosen"):
            self.dismiss(f"{BRAIN}{n.get('id', '')}")
            return
        if n.get("kind") == "shortcut":
            n = {"id": n["id"], "chosen": bool(self._loads(n["id"]))}
        if n.get("chosen") and n["id"] != scopes.GLOBAL and n["id"] not in self.app.offered():
            self._note(t("{name} is archived: it is shown here and not opened; brain scopes says what it holds", name=n["id"]))
        elif n.get("chosen"):
            self.dismiss(cockpit.ALL if n["id"] == scopes.GLOBAL else n["id"])
        elif n:
            self._note(f"{n.get('id', '')}: nothing this cockpit can show under it on this machine")

    def _loads(self, nid: str) -> list[str]:
        return [x for x in self.tree_.projects_under(nid, False) if x in self.cp.choices]

    def action_hidden(self) -> None:
        self.archived = not self.archived
        self._draw()
        self._note("the archived nodes are shown" if self.archived else "")

    def action_about(self) -> None:
        n = self._here()
        if n:
            self._note("\n".join(scopepick.about(self.tree_, n["id"], self.per, cockpit.lang())))

    def _ask(self, placeholder: str) -> None:
        box = self.query_one("#scope-words", Input)
        box.placeholder, box.value = placeholder, "" if self.making else self.words
        box.add_class("on")
        box.focus()

    def action_find(self) -> None:
        self.making = ""
        self._ask(t("words: an id, a title, a type"))

    def action_new(self) -> None:
        self.making = self._here().get("id") or scopes.GLOBAL
        types = ", ".join(self.tree_.types)
        self._ask(t("a container under {node}: id type title (types: {types})", node=self.making, types=types))

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        if not self.making and event.value != self.words:
            self.words = event.value
            self._draw()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if self.making:
            nid, type_, title = [*event.value.split(None, 2), "", "", ""][:3]
            line, why = scopepick.new_node(self.tree_, nid, type_, title, self.making)
            if why:
                self._note("; ".join(why))
                return
            self.making = ""
            self.app.copy_to_clipboard(line)
            self._note(f"Copied, nothing is written. Under scopes: in {self.tree_.file or scopes.FILE}, on a branch:\n{line}\n"
                       "then brain check, and a PR")
        event.input.remove_class("on")
        self.query_one(ScopeTree).focus()

    def action_close(self) -> None:
        """Escape, one step at a time: the box, the words, then the screen."""
        box = self.query_one("#scope-words", Input)
        if box.has_class("on") or self.words:
            self.making, self.words = "", ""
            box.value = ""
            box.remove_class("on")
            self._draw()
            self.query_one(ScopeTree).focus()
        else:
            self.dismiss(None)


def _under(node):
    for c in node.children:
        yield c
        yield from _under(c)


class ScopeApp:
    """CockpitApp's part for the scope tree."""

    def _scope_init(self) -> None:
        self.scopes_tree: scopes.Tree | None = None
        try:
            tree = scopes.load(getattr(self.cockpit, "root", None)) if hasattr(self.cockpit, "node") else None
            self.scopes_tree = tree if tree is not None and tree.present else None
        except Exception:  # noqa: BLE001 - a brain without a readable registry keeps the list of projects
            self.scopes_tree = None

    # --- several brains (wi-brain-cockpit-multi-root) ---

    def other_brains(self) -> list[cockpitroots.Root]:
        """The brains beside the one shown: tui.json's and --brain's."""
        return cockpitroots.roots(self.settings.get("brains") or [], getattr(self.cockpit, "root", None))

    def show_brain(self, path: str) -> None:
        """Another brain's cockpit in this one's place, or one's own again (''): brain.commands.tui starts it once this one
        has left the screen."""
        def go() -> None:
            self.next_brain = path
            self.exit()
        self.leave(go)

    def _containers(self) -> list[tuple[str, str]]:
        """The selector's options for the tree's containers: (its words, its id)."""
        t = self.scopes_tree
        if t is None:
            return []
        out = []
        for nid in t.subtree(scopes.GLOBAL, False):
            held = [] if t.nodes[nid].is_project else [x for x in t.projects_under(nid, False) if x in self.cockpit.choices]
            if held:
                out.append((f"{nid}/ ({len(held)})", nid))
        return out

    def offered(self) -> set[str]:
        """The scopes the selector can show."""
        return {str(v) for _, v in self._scopes()}

    def _crumbs(self) -> None:
        """The header's breadcrumb: each node above the scope opens it."""
        label = self._q("#crumb", Label)
        if self.scopes_tree is None:
            label.update("Project")
            return
        parts = [f"{Path(self.away).name}: "] if self.away else []
        first = len(parts)
        for nid, word in scopepick.crumbs(self.scopes_tree, self.scope):
            ref = cockpit.ALL if nid == scopes.GLOBAL else nid
            parts += ["›", (word, f"@click=app.pick_node('{ref}')")] if len(parts) > first else [(word, f"@click=app.pick_node('{ref}')")]
        label.update(Content.assemble(*parts))

    def action_pick_scope(self) -> None:
        if self.scopes_tree is None and not (self.away or self.other_brains()):
            select = self._q("#scope", Select)
            select.focus()
            select.expanded = True
            return
        self._scope_init()   # the tree as it is declared now
        tree = self.scopes_tree or scopes.load(getattr(self.cockpit, "root", None))
        if self.scopes_tree is not None or self.away or self.other_brains():
            self.push_screen(ScopeScreen(self.cockpit, tree), self._picked)

    def _picked(self, nid: str | None) -> None:
        if nid and nid.startswith(BRAIN):
            self.show_brain(nid.removeprefix(BRAIN))
        elif nid:
            self.action_pick_node(nid)

    def action_pick_node(self, nid: str) -> None:
        select = self._q("#scope", Select)
        if nid not in [v for _, v in select._options]:   # a container declared since the options were drawn
            self._scope_counts()
        if nid not in [v for _, v in select._options]:
            self.notify(t("{scope}: not a scope this cockpit can show", scope=nid), title="scope", severity="warning")
            return
        select.value = nid   # as a pick in the selector: on_select_changed
