"""The cockpit's screens in its language (brain.cockpitwords): the keys' words, in the footer and the keys' panel, are
translated where Textual reads them, whatever widget declares them, so a binding stays written once, in English."""

from __future__ import annotations

from dataclasses import replace

from textual.screen import ModalScreen, Screen

from . import cockpitwords


def spoken(bindings: dict) -> dict:
    if cockpitwords.lang() == "en":
        return bindings
    return {k: a._replace(binding=replace(a.binding, description=cockpitwords.t(a.binding.description)))
            if a.binding.description else a for k, a in bindings.items()}


class Spoken:
    @property
    def active_bindings(self) -> dict:
        return spoken(super().active_bindings)


class Base(Spoken, Screen):
    """The panels' screen."""


class Dialog(Spoken, ModalScreen):
    """Any dialog of the cockpit's."""
