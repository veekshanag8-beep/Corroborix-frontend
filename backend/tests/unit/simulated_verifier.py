"""TEST ONLY: simulate a future independence verifier. The product ships none."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import pytest

import corroborix.independence as independence


@contextlib.contextmanager
def simulated_verifier() -> Iterator[None]:
    """Treat DECLARED_INDEPENDENT pairs as verified, to exercise the HIGH path."""

    original = independence.classify_origins

    def classify(left, right, config):
        state, basis = original(left, right, config)
        if state == "DECLARED_INDEPENDENT":
            state = "VERIFIED_INDEPENDENT"
        return state, basis

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(independence, "classify_origins", classify)
        yield
