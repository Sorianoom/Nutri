"""Whether the user trained today, read from VBrain's gym habit. Optional: without NUTRI_VBRAIN_URL, or with
VBrain off, the app works the same and just does not know.

It never changes the target: the energy balance and the activity level already include the training.
"""

import os
from datetime import date

import requests

HABIT = "gimnasio"
TIMEOUT = 1.5


def trained_today() -> bool | None:
    """True if today's gym habit is marked, False if it is not (yet), None when it cannot be known."""
    url = os.environ.get("NUTRI_VBRAIN_URL", "").rstrip("/")
    if not url:
        return None
    try:
        data = requests.get(f"{url}/api/m/habitos", timeout=TIMEOUT).json()
        if data["today"] != date.today().isoformat():
            return None
        habit = next(h for h in data["habits"] if h["slug"] == HABIT)
        return None if habit["private"] else bool(habit["done_today"])
    except (requests.RequestException, ValueError, KeyError, TypeError, StopIteration):
        return None
