"""Re-run the published contract and boundary cases against the freshly built wheel."""

import csv
import json
import unittest
from pathlib import Path

HERE = Path(__file__).parent
CASES = HERE / "reasonableness"


class Outcomes(unittest.TestResult):
    """Record each test once, including failures from subtests."""

    def __init__(self):
        super().__init__()
        self.decisions = {}

    def startTest(self, test):
        super().startTest(test)
        if test.id() in self.decisions:
            raise ValueError(f"Duplicate test {test.id()}")
        self.decisions[test.id()] = "FAIL"

    def addSuccess(self, test):
        super().addSuccess(test)
        self.decisions[test.id()] = "PASS"


def run(output, models):
    import sys

    catalogue = json.loads((CASES / "cases.json").read_text())
    suite = unittest.defaultTestLoader.discover(str(CASES))
    results = Outcomes()
    suite.run(results)
    for test, detail in [*results.failures, *results.errors]:
        print(test, detail, file=sys.stderr)
    if results.decisions.keys() != catalogue.keys() or results.skipped:
        raise ValueError("Incomplete regression inventory or skipped test")
    rows = []
    for number, (name, spec) in enumerate(catalogue.items(), 1):
        if not spec["models"] or set(spec["models"]) - set(models):
            raise ValueError(f"Unknown product for {name}")
        rows.append(dict(id=f"R{number:02}", **spec, result=results.decisions[name], source=name))
        rows[-1]["models"] = " ".join(spec["models"])
    with (output / "reasonableness.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    failures = sum(row["result"] == "FAIL" for row in rows)
    print(f"{len(rows)} contract and boundary tests, {len(rows) - failures} pass, {failures} fail")
    return 3 if failures else 0
