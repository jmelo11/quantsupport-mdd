"""Consolidate numerical checks and contract tests into one filterable register."""

import csv
from io import StringIO

from evidence import ROOT
from results import BASELINE, REGRESSIONS, RUN, load_rows


def inventory_csv():
    """Preserve price and risk units, leaving non-numerical assertions unscaled."""
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "test_id",
            "documents",
            "product",
            "objective",
            "test",
            "scenario",
            "criterion",
            "unit",
            "reference",
            "prior_value",
            "observed",
            "absolute_error",
            "limit",
            "prior_result",
            "result",
            "finding",
            "source",
            "engine",
            "bindings",
        ]
    )
    measurements = load_rows("evidence/validation.csv")
    documents = {row["document"][-2:]: row["document"] for row in measurements}
    products = {row["document"][-2:]: row["product"] for row in measurements}
    for row in measurements:
        prior = BASELINE.get(row["id"], {})
        writer.writerow(
            [
                row["id"],
                row["document"],
                row["product"],
                row["category"],
                row["test"],
                row["design"],
                "Absolute error at or below limit",
                row["unit"],
                row["reference"],
                prior.get("observed", ""),
                row["observed"],
                row["absolute_error"],
                row["limit"],
                prior.get("result", "NEW"),
                row["result"],
                "",
                row["source"],
                RUN["engine"],
                RUN["bindings"],
            ]
        )
    for row in REGRESSIONS:
        keys = row["models"].split()
        writer.writerow(
            [
                row["id"],
                " | ".join(documents[k] for k in keys),
                " | ".join(products[k] for k in keys),
                "Contract and boundary checks",
                row["source"].split(".test_")[-1].replace("_", " ").capitalize(),
                row["scenario"],
                row["criterion"],
                "",
                "",
                "",
                "",
                "",
                "",
                row["baseline"],
                row["result"],
                row["finding"],
                row["source"],
                RUN["engine"],
                RUN["bindings"],
            ]
        )
    return output.getvalue()


if __name__ == "__main__":
    (ROOT / "evidence/test-inventory.csv").write_text(inventory_csv(), encoding="utf-8-sig")
