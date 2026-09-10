#!/usr/bin/env python3
"""Print COMMS_LOG entries added since the last acknowledged read position.

The position file lives outside version control (.claude/state/). Run with
--ack to advance the position to the current end of file. This exists because
tail-window checks twice missed mid-file entries from the parallel design
session (see the 2026-08-04 retraction and the 2026-08-06 alarm-ruling miss);
the rule is now mechanical: no log-dependent action without a clean run of
this script.
"""
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOG = REPO / "COMMS_LOG.md"
POS = REPO / ".claude" / "state" / "comms_read_position"


def entry_lines(text):
    return [(i, l) for i, l in enumerate(text.splitlines(), 1) if l.startswith("### ")]


def main():
    text = LOG.read_text()
    entries = entry_lines(text)
    digests = [hashlib.sha256(l.encode()).hexdigest()[:16] for _, l in entries]
    seen = POS.read_text().splitlines() if POS.exists() else []
    unseen = [(ln, l) for (ln, l), d in zip(entries, digests) if d not in seen]
    if "--ack" in sys.argv:
        POS.parent.mkdir(parents=True, exist_ok=True)
        POS.write_text("\n".join(digests))
        print(f"acknowledged {len(entries)} entries")
        return 0
    if not unseen:
        print("no unread entries")
        return 0
    print(f"{len(unseen)} UNREAD entries:")
    for ln, l in unseen:
        print(f"  line {ln}: {l}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
