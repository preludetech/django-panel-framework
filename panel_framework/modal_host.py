"""Which of the two dialog hosts a response lands in.

The page holds `#app-modal` and, beside it, `#app-modal-stacked`, a second dialog
that opens over the first. Both swap their body, so an id a fragment renders
(its title, its after-fields region) has to say which host it is in, or two
open dialogs would share it.
"""

from __future__ import annotations

from django.http import HttpRequest

APP_MODAL_ID = "app-modal"
STACKED_MODAL_ID = "app-modal-stacked"


def modal_host_id(request: HttpRequest | None) -> str:
    """The dialog the response lands in, from the element htmx says it will swap.

    A request that names no element in the stacked dialog, a plain page load
    included, lands in `#app-modal`."""
    target = request.headers.get("HX-Target", "") if request else ""
    return (
        STACKED_MODAL_ID if target.startswith(f"{STACKED_MODAL_ID}-") else APP_MODAL_ID
    )
