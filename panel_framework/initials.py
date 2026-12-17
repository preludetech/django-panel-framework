"""Initials derived from a display name, shared by the `initials` filter
and the scope switcher's default rule."""


def name_initials(name: str) -> str:
    """The first letters of the first and last words of `name`, upper-cased.

    One word gives one letter, and an empty name gives none.
    """
    words = str(name).split()
    if not words:
        return ""
    letters = words[0][0] if len(words) == 1 else words[0][0] + words[-1][0]
    return letters.upper()
