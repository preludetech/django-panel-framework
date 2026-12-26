"""Every subclass of a class."""

from __future__ import annotations

__all__ = ["subclasses_of"]


def subclasses_of[T](base: type[T]) -> list[type[T]]:
    """Every subclass of `base`, at any depth, in a stable order."""
    found: list[type[T]] = []
    pending = list(base.__subclasses__())
    while pending:
        cls = pending.pop(0)
        if cls not in found:
            found.append(cls)
            pending.extend(cls.__subclasses__())
    return sorted(found, key=lambda cls: f"{cls.__module__}.{cls.__qualname__}")
