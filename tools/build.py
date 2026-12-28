"""Generate one English paper per product and method and compile it with pdfLaTeX."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
import shutil
import subprocess

import fitz

from evidence import BASE, ROOT, SHA, inventory
from reading import READING
from results import evidence_pages

LATEX = ROOT / "latex"
DOCS = ROOT / "docs"
BUILD = ROOT / "build" / "papers"
REVISION = json.loads((ROOT / "evidence/references.json").read_text())
assert REVISION["commit"] == SHA
REFERENCES = REVISION["references"]
TESTS = set((ROOT / "evidence/passed.txt").read_text().splitlines())

def paper_records():
    """The base register still covers the original revision and its 38 papers."""
    return [*inventory(), {
        "id": "39",
        "title": "Asset and Liability Management",
        "engine": "Net Interest Income Simulation and Sensitivities",
        "running_title": "Net interest income",
    }]


TITLES = {row["id"]: (row["title"], row["engine"], row["running_title"]) for row in paper_records()}

SUBJECTS = {
    "Rates": ["01", "02", "03", "04", "05", "06", "32", "07", "33", "08"],
    "Fixed income and credit": ["09", "10", "34", "11", "12", "38", "13"],
    "Foreign exchange and cross-currency rates": ["16", "17", "18", "19", "20"],
    "Equity and structured products": ["21", "22", "31", "24"],
    "Market simulation and valuation adjustments": ["14", "15", "35", "36"],
    "Calibration, market data and risk": ["25", "26", "27", "28", "29", "37", "30"],
    "Balance sheet management": ["39"],
    "Contract specification": ["23"],
}

SPECIAL = {"&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
           "−": r"\ensuremath{-}", "≤": r"\ensuremath{\le}", "≥": r"\ensuremath{\ge}",
           "×": r"\ensuremath{\times}", "≈": r"\ensuremath{\approx}", "→": r"\ensuremath{\to}",
           "±": r"\ensuremath{\pm}", "·": r"\textperiodcentered{}", "\u202f": r"\,", "\u00a0": "~", "€": r"\texteuro{}"}


def prose(value):
    """Preserve explicit inline LaTeX mathematics and quote text characters."""
    chunks = value.split("$")
    if len(chunks) % 2 == 0:
        raise ValueError(f"Unpaired math delimiter in {value}")
    for n in range(0, len(chunks), 2):
        chunks[n] = "".join(SPECIAL.get(c, c) for c in chunks[n])
    return "$".join(chunks)


def display(formula, numbered=True):
    env = "equation" if numbered else "equation*"
    return "\\begin{" + env + "}\n  " + formula + "\n\\end{" + env + "}"


def table(width, labels, rows):
    layout = r"@{}P{" + width + r"}" + "Y"*(len(labels)-1) + "@{}"
    return "\n".join([
        r"\begingroup\modeltable", r"\begin{tabularx}{\linewidth}{" + layout + "}",
        r"\toprule", " & ".join(r"\textbf{" + label + "}" for label in labels) + r" \\",
        r"\midrule",
        *[" & ".join(prose(s) for s in row) + r" \\[3pt]" for row in rows],
        r"\bottomrule", r"\end{tabularx}\par\endgroup",
    ])


def document(record):
    key = record["id"]
    if key == "26":
        from hullwhite import document as hullwhite_document
        return hullwhite_document()
    if key == "39":
        from alm import document as alm_document
        return alm_document()
    title, method, running = TITLES[key]
    is_contract = key == "23"
    doc_type = "Contract specification" if is_contract else "Model development document"
    label = ("CS-" if is_contract else "MDD-") + key
    text = [
        r"\documentclass[12pt,a4paper]{article}",
        r"\input{preamble}",
        r"\newcommand{\docnumber}{" + label + "}",
        r"\newcommand{\doctype}{" + doc_type + "}",
        r"\newcommand{\shorttitle}{" + prose(running) + "}",
        r"\hypersetup{pdftitle={" + f"{label} | {prose(title)} | {prose(method)}" + "}}",
        r"\begin{document}",
        r"\paperheading{" + prose(title) + "}{" + prose(method) + "}",
        r"\section{Purpose and intended use}", prose(record["purpose"]),
        r"\modelsection{Economic description}", prose(record["contract"]),
        r"\modelsection{Scope of implementation}", prose(record["scope"]),
        r"\modelsection{" + ("Contract assumptions" if is_contract else "Model assumptions") + "}",
        prose(record["assumptions"]), r"\division",
        r"\revisionnote{" + ", ".join(r"\nolinkurl{" + t + "}" for t in record["types"]) + "}{" + SHA + "}",
        r"\nextpage", r"\supertitle{Methodology}", r"\section{Mathematical specification}",
    ]
    for n, (equation, explanation) in enumerate(record["math"]):
        if n:
            text.append(r"\division")
        text.extend([display(equation), prose(explanation)])
    example = record["example"]
    text.extend([
        r"\modelsection{Worked example}",
        prose(example["setup"]), display(example["eq"], False), prose(example["reading"]),
        r"\division", r"\par\smallskip\hrule height .35pt\vspace{5pt}",
        r"{\footnotesize\textit{Further reading.} " + READING[key] + r"\par}",
        r"\nextpage", r"\supertitle{Implementation}", r"\section{Inputs and data quality controls}",
        table("0.204\\linewidth", ["Input", "Definition and units", "Proposed control"], record["inputs"]),
        r"\modelsection{Conventions}", prose(record["conventions"]),
        r"\modelsection{Calculation procedure}", r"\begin{enumerate}",
        *(r"\item " + prose(step) for step in record["steps"]), r"\end{enumerate}",
        r"\modelsection{Sensitivities and interpretation}", prose(record["risk"]),
        r"\nextpage", r"\supertitle{Model review}" if not is_contract else r"\supertitle{Contract review}",
        r"\section{Limitations and mitigating controls}",
        table(r"0.355\linewidth", ["Limitation", "Impact and proposed control"], record["limits"]),
        r"\modelsection{Implementation tests}",
        "The following tests passed on the source revision identified on page~1.",
    ])
    for path, name, description in record["checks"]:
        info = REFERENCES[path + "#" + name]
        assert info["test"] in TESTS
        url = BASE + path + r"\#L" + str(info["line"])
        text.append(r"\verifiedcase{" + url + "}{" + name + "}{" + prose(description) + "}")
    text.extend([
        r"\modelsection{Ongoing monitoring}", prose(record["monitor"]),
        r"\modelsection{Implementation references}",
        *(r"\codefile{" + BASE + path + "}{" + path + "}" for path in record["source"]),
        r"\division", r"\reviewnote", *evidence_pages(key,prose,table), r"\end{document}",
    ])
    return "\n".join(text) + "\n"


def file_stem(key):
    title, method, _ = TITLES[key]
    name = (title + "-" + method).replace("–", "-").replace("’", "")
    return ("CS-" if key == "23" else "MDD-") + key + "-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def compile_one(record):
    key = record["id"]
    stem = file_stem(key)
    source = LATEX / (stem + ".tex")
    target = BUILD / (stem + ".pdf")
    source.write_text(document(record), encoding="utf-8")
    command = [
        "pdflatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
        "-file-line-error", f"-output-directory={BUILD}", source.name,
    ]
    # Hyperref reads the outline from the previous pass.
    for _ in range(3 if key in {"26", "39"} else 2):
        process = subprocess.run(command, cwd=LATEX, capture_output=True,
                                 encoding="utf-8", errors="replace")
        if process.returncode:
            raise RuntimeError(f"{stem}:\n{process.stdout[-1350:]}")
    log = (BUILD/(stem+".log")).read_text(errors="replace")
    warnings = re.findall(r"^.*(?:Overfull|Missing character|LaTeX Font Warning|pdfTeX warning|undefined references|multiply defined).*$",log,re.M)
    if warnings:
        raise RuntimeError(f"{stem}: {warnings[:6]}")
    with fitz.open(target) as pdf:
        pages = len(pdf)
        if key == "26":
            from hullwhite import check_outline
            check_outline(pdf)
        elif key == "39":
            from alm import check_outline
            check_outline(pdf)
        elif pages != 7 or len(pdf.get_toc()) != 18:
            raise RuntimeError(f"{stem}: review pagination and section headings")
    shutil.copyfile(target, DOCS / target.name)
    print(f"{key}  {pages} pages", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="Two-digit document numbers, default all")
    args = parser.parse_args()
    DOCS.mkdir(exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    records = {record["id"]:record for record in paper_records()}
    if not args.ids:
        assert set(records) == {key for group in SUBJECTS.values() for key in group}
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(compile_one, [records[key] for key in args.ids or records]))


if __name__ == "__main__":
    main()
