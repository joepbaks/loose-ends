"""List the mailboxes in a maildir with their file counts, largest first.
    python scripts/mailboxes.py data/maildir"""
import os
import sys

root = sys.argv[1]
rows = []
for name in os.listdir(root):
    p = os.path.join(root, name)
    if os.path.isdir(p):
        rows.append((sum(len(f) for _, _, f in os.walk(p)), name))
for n, name in sorted(rows, reverse=True):
    print(f"{n:7d}  {name}")
