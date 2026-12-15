#!/usr/bin/env python3
"""Validate the static ICT concept library.

Checks required keys, Discord field lengths, unique ids, unique titles
(normalized and fuzzy), the untouched original 47, and a minimum of 150 entries.
"""

import sys

from ict_library import (
    ORIGINAL_COUNT,
    load_static_concepts,
    validate_library,
)


def main():
    concepts = load_static_concepts()
    errors = validate_library(concepts)
    new_count = max(0, len(concepts) - ORIGINAL_COUNT)
    if errors:
        print(f"[✗] {len(errors)} concept validation error(s)")
        for err in errors[:40]:
            print(f" - {err}")
        if len(errors) > 40:
            print(f" - … {len(errors) - 40} more")
        return 1
    print(
        f"[✓] {len(concepts)} concepts ({new_count} new). "
        "Ids and titles are unique, fields fit Discord embeds, original 47 intact."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
