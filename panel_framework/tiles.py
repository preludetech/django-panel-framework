"""What a tile grid shows for one object."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Tile"]


@dataclass(frozen=True)
class Tile:
    """The picture and meta line of one tile. An empty `image_url` draws a
    placeholder."""

    image_url: str
    meta: str = ""
