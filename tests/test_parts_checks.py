from collections import Counter
import json
from pathlib import Path
from tools.parts_check_faults import study


def test_fault_study_reproduces_measurements():
    rows = study()
    assert rows == json.loads(Path("docs/parts_check_faults.json").read_text())
    assert len(rows)==24
    hits = Counter(r["fault"] for r in rows if r["caught"])
    assert hits["deleted"] == hits["merged"] == hits["gap"] == 6
    assert hits["split"] >= 3
    assert all(not r["clean_flags"] for r in rows)
