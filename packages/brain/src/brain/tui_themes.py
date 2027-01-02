"""The cockpit's themes in the app (brain.cockpitthemes): the shipped and the imported ones beside Textual's, three
favourites on F6, F7 and F8 (« Favourite 1, 2, 3 » in the Settings tab), and the import, from the palette. NO_COLOR is
Textual's own to honour; what a colour says is said by a sign or a word too."""

from __future__ import annotations

from textual.theme import BUILTIN_THEMES, Theme

from . import cockpitthemes
from .cockpitwords import t
from .tui_screens import AskScreen

KEYS = ("f6", "f7", "f8")


class ThemesApp:
    """A mixin of brain.tui's CockpitApp."""

    def _themes_init(self) -> None:
        self.theme_notes: list[str] = []
        themes, self.theme_notes = cockpitthemes.load()
        for one in themes:
            self._add_theme(one)

    def _add_theme(self, one: dict) -> None:
        self.register_theme(Theme(**{k: v for k, v in one.items() if k != "v"}))

    def action_favourite(self, n: str) -> None:
        name = cockpitthemes.favourites(self.settings.get("favourites")).get(n)
        if name in self.available_themes:
            self.theme = name
            self.notify(name, title=t("Favourite {n}", n=n), timeout=2)
        else:
            self.notify(t("{name}: no such theme now", name=name) if name else t(
                "none chosen: the Settings tab (the comma), favourites.{n}", n=n), title=t("Favourite {n}", n=n), severity="warning")

    def action_import_theme(self) -> None:
        try:
            start = t("from the template's copy, {path}", path=cockpitthemes.start())
        except OSError as exc:
            start = t("the template could not be copied: {error}", error=exc)
        self.push_screen(AskScreen(t("+ Import a theme"), t("the theme file's path ({start})", start=start)), self._import_theme)

    def _import_theme(self, path: str | None) -> None:
        if not path:
            return
        try:
            got = cockpitthemes.add(path, tuple(BUILTIN_THEMES))
            self._add_theme(got)
            self.theme = got["name"]
            if self.current_theme.name == got["name"]:
                self.refresh_css()   # the same name imported again
        except (cockpitthemes.ThemeError, OSError, ValueError) as exc:
            self.notify(str(exc), title=t("theme not imported"), severity="error", timeout=12)
            return
        self._draw_settings()
        self.notify(t("{name} is kept in {folder}", name=got["name"], folder=cockpitthemes.folder()),
                    title=t("theme imported"))
