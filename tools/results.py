"""Generate review pages only from the validation run and the example reconciliation."""

import json

from evidence import ROOT, SHA

REPORT = json.loads((ROOT / "evidence/validation.json").read_text())
RUN = REPORT["run"]
GROUPS = REPORT["models"]
PLANS = json.loads((ROOT / "validation/monitoring.json").read_text())
if RUN["engine"] != SHA or set(GROUPS) != set(PLANS):
    raise ValueError("Inconsistent source revisions or monitoring plans")


def numeric(value, digits=7):
    number = float(value)
    if number == 0:
        return "$0$"
    if abs(number) < 0.0001 or abs(number) >= 1e7:
        mantissa, power = f"{number:.{min(3, digits - 1)}e}".split("e")
        mantissa = mantissa.rstrip("0").rstrip(".")
        return (
            "$"
            + ("" if mantissa == "1" else mantissa + r"\!\times\!")
            + "10^{"
            + str(int(power))
            + "}$"
        )
    return "$" + f"{number:.{digits}g}" + "$"


def observations(key):
    return [t for group in GROUPS[key] for t in group["rows"]]


def measurement_table(tests, prose, *, compact=False):
    lines = [
        r"\begingroup\footnotesize\setlength{\tabcolsep}{3.3pt}",
        r"\renewcommand{\arraystretch}{" + ("1.11" if compact else "1.25") + "}",
        r"\begin{tabularx}{\linewidth}{@{}lYlrrrrl@{}}",
        r"\toprule",
        r"\textbf{ID} & \textbf{Test} & \textbf{Unit} & \textbf{Reference} & \textbf{Observed} & $|\Delta|$ & \textbf{Limit} & \textbf{Result} \\",
        r"\midrule",
    ]
    for row in tests:
        outcome = r"\textbf{FAIL}" if row["result"] == "FAIL" else "Pass"
        lines.append(
            " & ".join(
                [
                    row["id"],
                    prose(row["test"]),
                    prose(row["unit"]),
                    numeric(row["reference"]),
                    numeric(row["observed"]),
                    numeric(row["absolute_error"], 6 if row["result"] == "FAIL" else 3),
                    numeric(row["limit"], 4),
                    outcome,
                ]
            )
            + r" \\"
        )
    lines.extend([r"\bottomrule", r"\end{tabularx}\par\endgroup"])
    return "\n".join(lines)


def example_table(key):
    lines = [
        r"\begingroup\small\setlength{\tabcolsep}{5pt}\renewcommand{\arraystretch}{1.2}",
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrl@{}}",
        r"\toprule Example & Published & Recomputed & $|\Delta|$ & Limit & Result \\ \midrule",
    ]
    for line in (ROOT / "evidence/examples.txt").read_text().splitlines():
        if line.startswith(key):
            label, recomputed, published, error, tolerance, verdict = line.split()
            assert verdict == "OK"
            lines.append(
                " & ".join(
                    [label, published, recomputed, numeric(error, 3), numeric(tolerance, 4), "Pass"]
                )
                + r" \\"
            )
    lines.append(r"\bottomrule\end{tabular*}\par\endgroup")
    return "\n".join(lines)


def evidence_pages(key, prose, table):
    rows = observations(key)
    exceptions = [row["id"] for row in rows if row["result"] == "FAIL"]
    summary = f"{len(rows) - len(exceptions)} of {len(rows)} comparisons passed."
    if exceptions:
        summary += " Review required for " + " and ".join(exceptions) + "."
    text = [
        r"\nextpage",
        r"\supertitle{Quantitative evidence}",
        r"\section{Validation results}",
        r"\textbf{"
        + summary
        + "} "
        + r"Each test passes if $|\text{observed}-\text{reference}|$ is at most the stated absolute limit in the row's unit. Values are rounded for display only.",
    ]
    for group in GROUPS[key]:
        text.extend(
            [
                r"\division",
                r"\textbf{" + group["id"] + r"\quad " + prose(group["title"]) + r"}\par",
                r"{\small " + prose(group["setup"]) + r"\par}",
                r"\smallskip",
                measurement_table(group["rows"], prose),
            ]
        )
    text.extend(
        [
            r"\division",
            r"{\footnotesize\textit{Decision basis.} These synthetic cases test the stated implementation. Limits are proposed development criteria. A zero limit requires exact agreement. Full results are in \nolinkurl{evidence/validation.csv}.\par}",
            r"\nextpage",
            r"\supertitle{Review and follow-up}",
            r"\section{Interpretation and independent checks}",
        ]
    )
    for case in GROUPS[key]:
        text.append(r"\textbf{" + case["id"] + r"}\quad " + prose(case["interpretation"]) + r"\par")
    text.extend(
        [
            r"\division",
            r"\textit{Worked example on page 2.} The example is recomputed separately from the pricing engine. Its rounding allowance reflects the precision of the published result.\par",
            example_table(key),
            r"\modelsection{Proposed external validation}",
            r"\textbf{Not run.} The following review needs independent records. The proposed thresholds require approval before use.\par",
            table(
                r"0.22\linewidth",
                ["Control", "Review protocol"],
                list(zip(("Sample", "Escalation", "Response"), PLANS[key])),
            ),
            r"\division",
            r"\par\smallskip\hrule height .35pt\vspace{5pt}",
            r"{\footnotesize\textit{Run.} "
            + RUN["date"]
            + r" UTC. Rust \texttt{"
            + SHA[:10]
            + r"} and Python bindings \href{https://github.com/jmelo11/quantsupport-python/tree/"
            + RUN["bindings"]
            + r"}{\texttt{"
            + RUN["bindings"][:10]
            + r"}}.\par",
            r"\textit{Test code.} "
            + r"\quad ".join(
                r"\nolinkurl{" + s + "}" for s in dict.fromkeys(g["source"] for g in GROUPS[key])
            )
            + r"\par}",
        ]
    )
    return text
