"""Publish the cross-model test list without merging the individual papers."""

import re
import subprocess
from collections import Counter

import fitz
from results import GROUPS, RUN, measurement_table, observations

from build import LATEX, ROOT, TITLES, prose

NAME = "Validation-register"
OUTPUT = ROOT / "evidence"
TESTS = [row for key in GROUPS for row in observations(key)]
EXCEPTIONS = [row for row in TESTS if row["result"] == "FAIL"]

CHECKLIST = {
    "Contract terms and position direction": "Reconstruct legs, principal, payment dates, multipliers and direction. Reverse positions and isolate the effect of leg ordering.",
    "Independent valuation and cash flows": "Price from a separate cash flow calculation, closed form or quadrature. Match currency, discounting and day count first.",
    "Parity, replication and identities": "Recover par values, put–call parity, signed exposure identities or the pathwise payoff using the same inputs.",
    "Market construction and scenarios": "Reproduce market nodes, interpolated values, horizon discount ratios and projected fixings. Verify restoration after shocks.",
    "Calibration and repricing": "Recover input quotes and reprice the basket with final parameters. Test the final instrument residuals separately from solver convergence.",
    "Sensitivities and hedge units": "Compare derivatives to an analytic result or reprice after a symmetric quote shock. Check signs, basis points and volatility units.",
    "Boundary and limiting cases": "Apply zero rates, zero volatility, trigger equality, recovery or prepayment bounds where the product permits them.",
    "Market and parameter stress": "Change rates, spreads, FX, volatility, refinancing incentives or recovery. Assess stressed values against a defined comparator.",
    "Convergence and sampling error": "Refine grids, compare with integration or a limiting value and assess Monte Carlo errors against the sampling distribution.",
    "Input validation and API integration": "Reject missing or impossible inputs, test out-of-range queries and check that supported interfaces deliver usable values.",
}


def opening():
    count = len(TESTS)
    total_failures = len(EXCEPTIONS)
    affected = len({row["id"][:2] for row in EXCEPTIONS})
    return [
        r"\documentclass[12pt,a4paper]{article}",
        r"\input{preamble}",
        r"\newcommand{\docnumber}{0.3}",
        r"\newcommand{\doctype}{Validation register}",
        r"\newcommand{\shorttitle}{Model validation tests}",
        r"\hypersetup{pdftitle={QuantSupport | Validation tests and measured results}}",
        r"\begin{document}",
        r"\pdfbookmark[1]{Review outcome}{review}",
        r"\paperheading{Model validation tests}{Test inventory and measured results}",
        r"\section*{Review outcome}",
        rf"\textbf{{{count - total_failures} of {count} comparisons passed.}} {total_failures} exceptions affect {affected} documents. The scope covers 37 model documents and one equity futures contract specification. All market scenarios are synthetic.",
        r"\division",
        r"\textbf{Open exceptions}\par\smallskip",
        measurement_table(EXCEPTIONS, prose),
        r"\textit{Flag.} One means the Python interface delivered the expected native price. Zero records an unsuccessful valuation.",
        r"\division",
        r"\textbf{04-A2\quad Basis swap direction}\par",
        r"Changing the Python position to \texttt{PayShort} preserves the original cash flow direction. Interchanging the named legs and moving the spread reverses the value. Reconcile confirmations by leg and resolve the interface contract before relying on position reversal.",
        r"\division",
        r"\textbf{20-B3\quad European FX option}\par",
        r"The native call and put agree with the analytical benchmark. The Python builder supplies the currencies but omits the required pair. Pricing stops before valuation. Restrict this route until a call and a put reproduce the native premiums.",
        r"\division",
        r"\textbf{26-B2 and 26-B3\quad Hull--White calibration}\par",
        r"All three single-expiry fits pass. The final schedule understates the one-year and eighteen-month premiums beyond the proposed USD 10 per million limit. Restrict exact-fit use and test a jointly fitted schedule against the same basket.",
        r"\division",
        r"\reviewnote",
    ]


def controls():
    counts = Counter(t["category"] for t in TESTS)
    exceptions = Counter(t["category"] for t in EXCEPTIONS)
    assert set(counts) == set(CHECKLIST)
    lines = [
        r"\nextpage",
        r"\pdfbookmark[1]{Required checks}{checklist}",
        r"\supertitle{Test design}",
        r"\section*{Required checks by applicability}",
        "Select the checks that correspond to the product, numerical method and proposed use. Each comparison is counted once under its primary purpose.",
        r"\par\medskip\begingroup\small\setlength{\tabcolsep}{4pt}",
        r"\begin{tabularx}{\linewidth}{@{}P{.226\linewidth}Yrr@{}}",
        r"\toprule \textbf{Test family} & \textbf{What to demonstrate} & \textbf{Pass} & \textbf{Fail} \\ \midrule",
    ]
    for title, purpose in CHECKLIST.items():
        lines.append(
            prose(title)
            + " & "
            + prose(purpose)
            + f" & {counts[title] - exceptions[title]} & {exceptions[title]}"
            + r" \\[6pt]"
        )
    lines.extend(
        [
            r"\bottomrule\end{tabularx}\par\endgroup",
            r"\division",
            r"{\small\textit{Scope.} A price without optionality does not need a volatility convergence test. A calibrated simulation needs both fit and sampling diagnostics. The next page describes evidence still needed for a decision on use.\par}",
        ]
    )
    return lines


def protocol():
    return [
        r"\nextpage",
        r"\pdfbookmark[1]{How to review a test}{protocol}",
        r"\supertitle{Evidence and governance}",
        r"\section*{How to review a test}",
        r"Each identifier combines the document number, the test group and the observation. For example, 26-B2 is the second observation in the final schedule test for Hull--White calibration. The corresponding MDD specifies the inputs on page 5 and interprets the results on page 6.",
        r"\division",
        r"\textbf{Decision rule}\par",
        r"Given reference $b$, measured output $y$ and absolute tolerance $L$ in the same units, record the signed difference and use the unrounded values to decide.",
        r"\[\Delta=y-b,\qquad \mathrm{Pass}\iff |\Delta|\le L.\]",
        r"The register reports absolute errors. The CSV retains both signs and full numerical precision. Zero tolerance denotes an exact check. Non-finite measurements stop the run. A flag is one when the specified event occurs and zero otherwise.",
        r"\division",
        r"\textbf{What the limits mean}\par",
        r"Numerical tolerances address rounding, solver precision, grid resolution, finite differences or sampling error. Economic materiality is assessed separately. The schedule limit in 26-B is a proposed development threshold of 0.1 basis point of principal. No limit in this register is presented as a regulatory requirement.",
        r"\division",
        r"\textbf{Evidence still required before approval}\par",
        r"\begin{enumerate}",
        r"\item Reconcile a representative set of live contracts and independent prices. Align valuation time, collateral terms, quote units and bid--ask ranges.",
        r"\item Reserve observations outside calibration. Backtest predicted exposures, cash flows, prepayments or hedging results against realised outcomes where applicable. Assess adverse regimes separately.",
        r"\item Approve thresholds, investigate exceptions, document use restrictions and obtain independent validation. Record the owner, review date and retest evidence. The individual papers propose sampling and escalation rules.",
        r"\end{enumerate}",
        r"\division",
        r"{\small\textit{Additional evidence.} 930 Rust library tests passed. The papers cite 75 distinct tests. All 39 worked-example calculations reconcile. These checks are outside the "
        + str(len(TESTS))
        + r" measured comparisons above.\par}",
        r"\smallskip\hrule\smallskip",
        r"{\footnotesize\textit{Run.} "
        + RUN["date"]
        + r" UTC. "
        + prose(RUN["platform"])
        + ", Python "
        + RUN["python"]
        + ", "
        + RUN["rust"].split(" (")[0]
        + r".\par",
        r"\textit{Sources.} Rust \texttt{"
        + RUN["engine"][:12]
        + r"} and Python bindings \texttt{"
        + RUN["bindings"][:12]
        + r"}. Run \nolinkurl{validation/run.py}.\par}",
    ]


def coverage():
    """Summarise the executed comparisons by document and primary test purpose."""
    lines = [
        r"\nextpage",
        r"\pdfbookmark[1]{Coverage by document}{coverage}",
        r"\supertitle{Coverage by document}",
        r"\section*{Tests run for each product and method}",
        r"{\small Each column corresponds to a test family on page 2, in the same order. Numbers count comparisons. A dash means no separate comparison was assigned to that family. Review applicability before accepting a gap.\par}",
        r"\smallskip",
        r"\begingroup\footnotesize\setlength{\tabcolsep}{3.35pt}\renewcommand{\arraystretch}{1.08}",
        r"\begin{tabularx}{\linewidth}{@{}lY*{10}{r}rr@{}}",
        r"\toprule ID & Product or method & 1 & 2 & 3 & 4 & 5 & 6 & 7 & 8 & 9 & 10 & Fail & Page \\ \midrule",
    ]
    for i, key in enumerate(GROUPS):
        rows = observations(key)
        counts = Counter(t["category"] for t in rows)
        failures = sum(t["result"] == "FAIL" for t in rows)
        cells = [key, prose(TITLES[key][2])]
        cells.extend(str(counts[title] or "--") for title in CHECKLIST)
        cells.extend([rf"\textbf{{{failures}}}" if failures else "0", str(5 + i // 2)])
        lines.append(" & ".join(cells) + r" \\")
        if (i + 1) % 10 == 0:
            lines.append(r"\addlinespace[3pt]")
    totals = Counter(t["category"] for t in TESTS)
    lines += [
        r"\midrule & Total & "
        + " & ".join(str(totals[t]) for t in CHECKLIST)
        + " & "
        + str(len(EXCEPTIONS))
        + r" & \\ \bottomrule",
        r"\end{tabularx}\par\endgroup",
        r"\division",
        r"{\footnotesize\textit{Columns.} 1 Contract terms. 2 Independent values. 3 Replication. 4 Market construction. 5 Calibration. 6 Sensitivities. 7 Boundary cases. 8 Stress. 9 Convergence. 10 Input and interface checks.\par}",
    ]
    return lines


def register_source():
    if {t["id"] for t in EXCEPTIONS} != {"04-A2", "20-B3", "26-B2", "26-B3"}:
        raise ValueError("Update the exception analysis before issuing a new register.")
    lines = opening() + controls() + protocol() + coverage()
    for i, key in enumerate(GROUPS):
        if i % 2 == 0:
            lines.append(r"\nextpage")
        else:
            lines.extend([r"\division", r"\medskip\hrule\medskip", r"\division"])
        label = ("CS-" if key == "23" else "MDD-") + key
        title = prose(TITLES[key][2])
        lines.append(r"\section*{" + label + r"\quad " + title + "}")
        lines.append(r"\pdfbookmark[1]{" + label + " " + title + "}{model" + key + "}")
        for group in GROUPS[key]:
            lines.extend(
                [
                    r"{\small\textit{"
                    + group["id"]
                    + r"\quad "
                    + prose(group["title"])
                    + r"}\par}",
                    measurement_table(group["rows"], prose, compact=True),
                    r"\smallskip",
                ]
            )
        if i % 2 == 1:
            lines.append(r"\division")
    return "\n".join([*lines, r"\end{document}"]) + "\n"


def main():
    source = LATEX / (NAME + ".tex")
    source.write_text(register_source())
    target = ROOT / "build/register"
    target.mkdir(exist_ok=True, parents=True)
    for _ in range(2):
        result = subprocess.run(
            [
                "pdflatex",
                "-no-shell-escape",
                "-halt-on-error",
                "-interaction=nonstopmode",
                f"-output-directory={target}",
                source.name,
            ],
            cwd=LATEX,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise RuntimeError(result.stdout[-1000:])
    log = (target / (NAME + ".log")).read_text()
    warnings = re.findall(
        r"^.*(?:Overfull|Missing character|LaTeX Font Warning|pdfTeX warning).*$", log, re.M
    )
    if warnings:
        raise RuntimeError(str(warnings[:6]))
    pdf = target / (NAME + ".pdf")
    with fitz.open(pdf) as doc:
        assert len(doc) == 23 and len(doc.get_toc()) == 42, (len(doc), len(doc.get_toc()))
        for i, k in enumerate(GROUPS):
            page = doc[4 + i // 2].get_text()
            assert all(t["id"] in page for t in observations(k)), k
    (OUTPUT / pdf.name).write_bytes(pdf.read_bytes())
    print(f"Register ready with {len(TESTS)} comparisons and {len(EXCEPTIONS)} exceptions.")


if __name__ == "__main__":
    main()
