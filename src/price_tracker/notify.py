"""Optional webhook. It runs after the data is committed and never raises."""

import logging
from collections import Counter

import httpx

from .models import Change

log = logging.getLogger(__name__)
MAX_CHANGES = 50


def notify(url: str | None, site: str, run_id: int, changes: list[Change]) -> bool:
    if not url or not changes:
        return False
    counts = dict(Counter(c.kind for c in changes))
    summary = ", ".join(f"{n} {kind}" for kind, n in sorted(counts.items()))
    payload = {
        "text": f"{site}: {summary}",  # the field chat webhooks usually display
        "site": site,
        "run_id": run_id,
        "counts": counts,
        "changes": [
            {
                key: None if value is None else str(value)
                for key, value in vars(change).items()
                if key != "key"
            }
            for change in changes[:MAX_CHANGES]
        ],
    }
    try:
        httpx.post(url, json=payload, timeout=10).raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        # The URL usually carries a secret token, so only the error type is logged.
        log.warning("webhook failed: %s", type(error).__name__)
        return False
    return True
