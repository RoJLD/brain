"""The boards in the Textual cockpit (brain.boards): a tree board as a foldable tree, a page board as text at the panel's
width; a table board is a table like the others. And the what-if dialog of the Milestones tab (wi-brain-tui-trajectories:
``w``, ``S``; brain.whatif).

A tree keeps, across refreshes, what the owner folded and unfolded, and the cursor on its node (by key). ``g`` is its next
axis (kept in tui.json with the tab's view, as the plan's), ``f`` its filter, ``/`` the cockpit's search: what it finds is
unfolded. Enter opens the node's detail, or folds a node that has none; ``x`` runs its action after the same confirmation
as any other, logged as the owner's.
"""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.markup import escape
from textual.widgets import Button, Input, Label, Select, Static, Tree

from . import boards, cockpit, detail, forecast, whatif
from .cockpitwords import t
from .tui_words import Dialog

GUIDE = 3


def _shape(nodes: list[dict]) -> list:
    return [(n["key"], _shape(n["children"])) for n in nodes]


def _flat(nodes: list[dict]):
    for n in nodes:
        yield n
        yield from _flat(n["children"])


def _label(n: dict) -> Text:
    return Text(n["label"], style=boards.STYLES.get(n.get("style", ""), ""))


class BoardTree(Tree):
    """One tree board: a node's data is its document's node (its ``key``)."""

    BINDINGS = [Binding("g", "app.board_axis", "Axis"), Binding("f", "app.board_only", "Filter"),
                Binding("x", "app.board_do", "Stop"), Binding("left", "fold", "Fold", show=False),
                Binding("right", "unfold", "Unfold", show=False), Binding("space", "app.pause", "Pause", show=False)]

    def __init__(self, name: str, **kw) -> None:
        super().__init__(name, id=name, **kw)
        self.show_root = False
        self.guide_depth = GUIDE
        self.auto_expand = False
        self.moved: dict[tuple[str, str], bool] = {}   # (axis, key): folded or unfolded by the owner
        self.axis_shown = ""
        self.shape: tuple | None = None   # the axis, then each project's keys as they nest: what is drawn now
        self.placed: list = []            # its nodes, in the order they were added

    def process_label(self, label):
        return Text(label) if isinstance(label, str) else label   # plain text: a title may hold brackets

    def show(self, groups: list, axis: str) -> None:
        """``groups``: brain.boards.trees, filtered. The same nodes as before: their labels and data alone change; else the
        tree is built again, its scroll and its cursor where they were."""
        many, shape = len(groups) > 1, (axis, [(p, _shape(ns)) for p, ns in groups])
        if shape == self.shape:
            self._again([n for p, ns in groups for n in _flat(ns)])
            return
        kept = self.shape is not None and self.shape[0] == axis
        self.shape, self.placed, y = shape, [], self.scroll_offset.y
        at = (self.cursor_node.data or {}).get("key") if self.cursor_node is not None else None
        self.axis_shown = axis
        self.clear()
        target = None
        with self.prevent(Tree.NodeExpanded, Tree.NodeCollapsed):
            for project, nodes in groups:
                top = self.root
                if many and nodes:
                    top = self.root.add(Text(project, style="bold"), data={"key": f"project:{project}", "children": nodes},
                                        expand=self.moved.get((axis, f"project:{project}"), True))
                target = self._add(top, nodes, axis, at) or target
            self.root.expand()
        if target is not None:   # once its lines are counted
            self.call_after_refresh(self._back_to, target, y if kept else None)

    def _back_to(self, node, y: int | None) -> None:
        """The cursor on its node, the scroll where the owner left it."""
        self.move_cursor(node)
        if y is not None:
            self.scroll_to(y=y, animate=False, force=True)

    def _again(self, nodes: list[dict]) -> None:
        for x, n in zip(self.placed, nodes):
            x.data = n
            label = _label(n)
            if x.label != label:
                x.set_label(label)

    def _add(self, parent, nodes: list[dict], axis: str, at: str | None):
        found = None
        for n in nodes:
            if not n["children"]:
                x = parent.add_leaf(_label(n), data=n)
                self.placed.append(x)
            else:
                x = parent.add(_label(n), data=n, expand=self.moved.get((axis, n["key"]), not n.get("fold")))
                self.placed.append(x)
                found = self._add(x, n["children"], axis, at) or found
            found = x if at and n["key"] == at else found
        return found

    def _moved(self, node, is_open: bool) -> None:
        if node.data and node is not self.root:
            self.moved[(self.axis_shown, node.data["key"])] = is_open

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        self._moved(event.node, True)

    def on_tree_node_collapsed(self, event: Tree.NodeCollapsed) -> None:
        self._moved(event.node, False)

    def action_fold(self) -> None:
        node = self.cursor_node
        if node is None:
            return
        if node.is_expanded and node.children:
            node.collapse()
        elif node.parent is not None and node.parent is not self.root:
            self.move_cursor(node.parent)

    def action_unfold(self) -> None:
        node = self.cursor_node
        if node is None or not node.children:
            return
        if node.is_expanded:
            self.move_cursor(node.children[0])
        else:
            node.expand()

    def action_of(self) -> dict | None:
        return ((self.cursor_node.data or {}).get("action") if self.cursor_node is not None else None)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        event.stop()
        n = event.node.data or {}
        if n.get("detail") or n.get("open"):
            self.app.open_node(self.id, n)
        elif event.node.children:
            event.node.toggle()


class BoardPage(VerticalScroll):
    """One page board: its lines at the panel's width, drawn again when that changes."""

    def __init__(self, name: str, **kw) -> None:
        super().__init__(id=name, **kw)
        self.drawn: int | None = None

    def compose(self) -> ComposeResult:
        yield Static(id=f"{self.id}-text")

    def room(self) -> int:
        return max(40, (self.scrollable_content_region.width or self.size.width or cockpit.NARROW_COLUMNS) - 1)

    def on_resize(self) -> None:
        if self.drawn is not None and self.drawn != self.room():
            self.app.draw({self.id})


class BoardApp:
    """CockpitApp's part for the boards."""

    def _boards_init(self, tabs: dict | None) -> None:
        self.board_axes: dict[str, str] = {}   # {board: its axis}
        self.board_tags: dict[str, str] = {}   # {board: its filter}, never saved
        self.owed_drawn: set[str] = set()      # the boards on screen a probe under way has read
        for tab, v in (tabs or {}).items():
            for p in cockpit.tab_panels(tab) if tab in cockpit.TABS else ():
                if p in cockpit.TREE_BOARDS and v.get("axis") in cockpit.board_axes(p):
                    self.board_axes[p] = v["axis"]

    def _saved_axes(self, tabs: dict) -> None:
        for name, axis in self.board_axes.items():
            home = cockpit.panel_tab(name)
            if axis != cockpit.axis_of(name):
                tabs.setdefault(home, {"view": cockpit.tab_view(home)})["axis"] = axis

    def _want_boards(self, shown: tuple) -> None:
        """The boards of the view on screen asked for, and read at once when they hold nothing yet."""
        want = getattr(self.cockpit, "want", None)
        names = [n for n in shown if n in cockpit.BOARDS]
        if want is not None and want(shown):
            self.call_after_refresh(self._read_owed)
        if names:
            self.call_after_refresh(self.draw, set(names))

    def _read_owed(self) -> None:
        if self.busy:   # the read under way may have passed them; a probe reads them between two projects
            shown = {n for n in cockpit.tab_panels(self.tab, self._view()) if n in cockpit.BOARDS}
            waiting = shown & getattr(self.cockpit, "owed", set())
            if self.probing and shown - waiting & shown and shown - waiting != self.owed_drawn:
                self.draw(shown - waiting)
            self.owed_drawn = shown - waiting
            self.set_timer(0.1, self._read_owed)
        elif getattr(self.cockpit, "owed", None):
            self.tick(probe=False, force=True)

    def _draw_board(self, name: str, snap: dict) -> None:
        b, panel = cockpit.BOARDS[name], snap["panels"].get(name)
        widget = self._q(f"#{name}")
        if widget.has_class("off"):
            return
        if isinstance(widget, BoardPage):
            widget.drawn = widget.room()
            lines = b.lines(panel, widget.drawn) if panel is not None else []
            body = [*lines, *boards.notes(panel)] if lines else [cockpit.board_empty(name, snap, wait=self._wait()),
                                                                 *boards.notes(panel)]
            self._q(f"#{name}-text", Static).update(Text("\n".join(body)))
            widget.border_subtitle = escape(self._failed_note(name, snap))
            return
        axis, tag = cockpit.axis_of(name, self.board_axes.get(name)), self.board_tags.get(name, "")
        groups = [(p, boards.only(ns, tag, self.query_of(name))) for p, ns in boards.trees(panel, axis)]
        empty = not any(ns for _, ns in groups)
        if empty:
            why = cockpit.board_empty(name, snap, self.query_of(name), tag, self._wait())
            groups = [("", [boards.node("~empty", "empty", why, style="dim")])]
        widget.show(groups, axis)
        said = [self._failed_note(name, snap), *boards.notes(panel), b.axes[axis], t("filter {value}", value=tag) if tag else "",
                t("search '{words}'", words=words) if (words := self.query_of(name).strip()) else ""]
        widget.border_subtitle = escape("; ".join(x for x in said if x))

    def action_board_axis(self) -> None:
        name = self.focused.id
        axes = cockpit.board_axes(name)
        self.board_axes[name] = axes[(axes.index(cockpit.axis_of(name, self.board_axes.get(name))) + 1) % len(axes)]
        self._save()
        self.draw({name})

    def action_board_only(self) -> None:
        """f: the next value of the tree's filter, then none."""
        name = self.focused.id
        values = ("", *cockpit.BOARDS[name].only)
        self.board_tags[name] = values[(values.index(self.board_tags.get(name, "")) + 1) % len(values)]
        self.draw({name})

    def action_board_do(self) -> None:
        """x: the action of the node under the cursor, confirmed like every action of a detail."""
        a = self.focused.action_of()
        if a:
            self.start_action(node_action(a, self.cockpit))

    def open_node(self, board: str, n: dict) -> None:
        """A node's detail: another panel's record, or its own sections."""
        if n.get("open"):
            self.open_detail(n["open"]["panel"], n["open"]["row"])
        else:
            self.open_detail(board, n)

    # --- what if ---

    def action_what_if(self) -> None:
        name = next(iter(p.name for p in self.cockpit.found), "") if getattr(self.cockpit, "found", None) else ""
        if not name:
            self.notify(t("no project of this scope is on this machine"), title="what if", severity="warning")
            return
        self.push_screen(WhatIfScreen(self.cockpit, self.settings, self._save))


def node_action(a: dict, cp) -> "detail.Action":
    p = (getattr(cp, "choices", None) or {}).get(a.get("project"))
    return detail.Action(kind="apply", label=a["label"], project=a.get("project", ""), ref=a.get("ref", ""),
                         cwd=p.root if p is not None else None, steps=a["steps"], plan=a.get("plan") or [])


class WhatIfScreen(Dialog):
    """Changes typed, the two simulations run in a worker, each milestone's difference shown; a scenario is a name for a
    list of changes, kept in tui.json (settings.scenarios) and changing no item."""

    CSS = """
    WhatIfScreen { align: center middle; }
    WhatIfScreen > Vertical { width: 92%; max-width: 132; height: 88%; border: round $accent; background: $surface; padding: 0 1; }
    WhatIfScreen #whatif-out { height: 1fr; margin: 1 0; }
    WhatIfScreen Horizontal { height: 3; }
    WhatIfScreen Input, WhatIfScreen Select { width: 1fr; }
    """
    BINDINGS = [Binding("escape", "dismiss", "Close")]

    def __init__(self, cp, settings: dict, save) -> None:
        super().__init__()
        self.cp, self.settings, self.save = cp, settings, save
        self.projects = [p.name for p in cp.found]
        self.project = self.projects[0]
        self.models: dict[str, dict] = {}
        self.running = False

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(t("What if: a change of plan over the same futures (nothing is written to the graph)"))
            with Horizontal():
                yield Select([(n, n) for n in self.projects], value=self.project, allow_blank=False, id="whatif-project")
                yield Select(self._saved(), prompt=t("a saved scenario"), id="whatif-saved")
            yield Input(placeholder=t(whatif.GRAMMAR), id="whatif-changes")
            with VerticalScroll(id="whatif-out"):
                yield Static(id="whatif-text")
            with Horizontal():
                yield Input(placeholder=t("a name to keep these changes under"), id="whatif-name")
                yield Button(t("Run"), id="whatif-run", variant="primary")
                yield Button(t("Save scenario"), id="whatif-save")
                yield Button(t("Close"), id="whatif-close")

    def on_mount(self) -> None:
        self.query_one("#whatif-changes", Input).focus()

    def _saved(self) -> list[tuple[str, str]]:
        kept = (self.settings.get("scenarios") or {}).get(self.project) or {}
        return [(f"{n}: {'; '.join(c)}", n) for n, c in sorted(kept.items())]

    def _say(self, text: str) -> None:
        self.query_one("#whatif-text", Static).update(Text(text))

    def on_select_changed(self, event: Select.Changed) -> None:
        event.stop()
        if event.select.id == "whatif-project" and event.value != self.project:
            self.project = str(event.value)
            self.query_one("#whatif-saved", Select).set_options(self._saved())
        elif event.select.id == "whatif-saved" and isinstance(event.value, str):
            changes = ((self.settings.get("scenarios") or {}).get(self.project) or {}).get(event.value)
            if changes:
                self.query_one("#whatif-changes", Input).value = "; ".join(changes)
                self.query_one("#whatif-name", Input).value = event.value
                self._run()

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()   # not the cockpit's search

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._keep() if event.input.id == "whatif-name" else self._run()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        {"whatif-run": self._run, "whatif-save": self._keep, "whatif-close": self.dismiss}[event.button.id]()

    def _changes(self) -> list[str] | None:
        changes = whatif.split(self.query_one("#whatif-changes", Input).value)
        try:
            for c in changes:
                whatif.parse(c)
            if not changes:
                raise whatif.ChangeError(f"no change: {whatif.GRAMMAR}")
        except whatif.ChangeError as exc:
            self._say(str(exc))
            return None
        return changes

    def _run(self) -> None:
        changes = self._changes()
        if changes is None or self.running:
            return
        self.running = True
        self._say(f"simulating {whatif.RUNS} futures twice...")
        project, width = self.project, max(60, self.query_one("#whatif-out").size.width - 2)
        self.app.run_worker(lambda: self._thread(project, changes, width), thread=True, group="whatif", exit_on_error=False)

    def _thread(self, project: str, changes: list[str], width: int) -> None:
        try:
            if project not in self.models:
                self.models[project] = model_of(self.cp, project)
            said = "\n".join(whatif.lines(whatif.compare(self.models[project], changes), width))
        except (whatif.ChangeError, forecast.ForecastError) as exc:
            said = str(exc)
        except Exception as exc:  # shown, never fatal
            said = f"{type(exc).__name__}: {exc}"
        self.app.call_from_thread(self._done, said)

    def _done(self, said: str) -> None:
        self.running = False
        if self.is_mounted:
            self._say(said)

    def _keep(self) -> None:
        name, changes = self.query_one("#whatif-name", Input).value.strip(), self._changes()
        if changes is None:
            return
        if not name:
            self._say(t("name the scenario first"))
            return
        scenarios = self.settings.setdefault("scenarios", {})
        scenarios.setdefault(self.project, {})[name] = changes
        kept = self.save()
        self.query_one("#whatif-saved", Select).set_options(self._saved())
        self.app.notify(f"{name}: {'; '.join(changes)}" if kept else t("tui.json is not written: kept for this launch only"),
                        title="scenario")


def model_of(cp, project: str) -> dict:
    """The forecast's model of ``project`` from its graph and the ledger as it is (no transcript scanned)."""
    from datetime import datetime, timezone

    from . import cost
    p = cp.choices[project]
    return forecast.gather(p, cost.load([p], cp.root, refresh=False), datetime.now(timezone.utc))
