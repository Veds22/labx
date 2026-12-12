"""KB validator: fail on missing fields or sources, or on embedded reference ranges."""

from __future__ import annotations


def validate_entries() -> list[str]:
    """Return a list of KB problems (empty means all entries are valid)."""
    raise NotImplementedError


def main() -> int:
    """CLI entry point: print problems and return a non-zero exit code if any."""
    raise NotImplementedError


if __name__ == "__main__":
    raise SystemExit(main())
