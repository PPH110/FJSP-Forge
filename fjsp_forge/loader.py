"""Explicit entry points: adding a helper file must never change the generator."""

from importlib import import_module


FAMILIES = ("FJSP", "YarnFlow", "YarnNetwork")


def load_generator(name: str):
    if name not in FAMILIES:
        raise ValueError(f"Unknown generator {name!r}; choose one of {FAMILIES}")
    return import_module(f"generators.{name}.Generator").Generator
