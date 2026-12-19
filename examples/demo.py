"""Demo: the two days a year when local time lies. Run: python3 examples/demo.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from datetime import datetime
from cronfire import next_fire_detailed

for label, expr, after in [
    ("Spring forward: 02:30 does not exist", "30 2 * * *", datetime(2026,3,7)),
    ("Fall back: 01:30 happens twice", "30 1 * * *", datetime(2026,10,31)),
]:
    print(label)
    for r in next_fire_detailed(expr, after, "America/New_York", 3, overlap_policy="both"):
        print(f"  {r.instant.isoformat()}  [{r.status}] {r.note}")
