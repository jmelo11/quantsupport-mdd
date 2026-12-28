"""Assemble MDD-39 from the evidence for its own pair of feature revisions."""

from bisect import bisect_right
import csv
import json
import re
import subprocess
import sys

from evidence import ROOT
from standard import expand_sections, verify_outline, verify_tables

SRC = ROOT / "src/alm"
DATA = ROOT / "evidence/alm"
MATH = (SRC / "subsections.txt").read_text().splitlines()
RUN = json.loads((DATA / "run.json").read_text())
CI = json.loads((DATA / "github-actions.json").read_text())
BASE = "https://github.com/jmelo11/quantsupport-mdd/blob/feat/alm-stochastic/"


def records(name):
    with (DATA / name).open(newline="") as stream:
        return list(csv.DictReader(stream))


ROWS = {row["id"]: row for row in records("inventory.csv")}
TESTS = {row["id"]: row for row in records("test-map.csv")}


def check_evidence():
    subprocess.run(
        [sys.executable, ROOT / "validation/alm/run.py", "--verify"],
        check=True, stdout=subprocess.PIPE,
    )
    assert len(ROWS) == 130 and all(row["result"] == "PASS" for row in ROWS.values())
    assert {key for key, row in ROWS.items() if row["prior_result"] == "FAIL"} == {"I04", "I06", "I07", "J02", "J03", "J04"}
    prior = records("precision.csv")
    assert len([r for r in prior if r["paths"] == "4096" and r["result"] == "FAIL"]) == 9
    assert len(TESTS) == 173 and all(row["status"] == "PASS" for row in TESTS.values())
    history = (DATA / "regressions.txt").read_text()
    regressions = [row for row in TESTS.values() if row["prior"] == "FAIL"]
    assert len(regressions) == 5
    assert all(row["test"] + " ... FAILED" in history for row in regressions)
    for language, sha in RUN["source"].items():
        assert CI[language]["head_sha"] == sha
        events = CI[language]["runs"]
        assert set(events) == {"push", "pull_request", "workflow_dispatch", "workflow_call"}
        assert not any(events.values()), "New official evidence requires review"


def hyperlink(url, title):
    return r"\href{" + url.replace("#", r"\#") + "}{" + title + "}"


def source_link(match):
    language, path, line, title = match.groups()
    repo = CI[language]["repo"]
    revision = RUN["source"][language]
    return hyperlink(f"https://github.com/{repo}/blob/{revision}/{path}#L{line}", title)


def test_links(match):
    prefix, first, last = match.groups()
    keys = [f"{prefix}{number:02}" for number in range(int(first), int(last) + 1)]
    return r"\enspace ".join(hyperlink(TESTS[key]["url"], key) for key in keys)


def distribution_chart():
    """Evaluate the empirical distribution of all paths on a EUR 100 display grid."""
    paths = records("study/scenarios.csv")
    assert len(paths) == 1024
    lines = []
    for field, style in [("nii_plan", "semithick"), ("nii_stress", "very thick,dashed")]:
        income = sorted(float(row[field]) / 1000 for row in paths)
        assert 105 < income[0] and income[-1] < 130 and 110 not in income
        grid = (tenths / 10 for tenths in range(1050, 1301))
        coords = [f"({x},{100 * bisect_right(income, x) / len(paths):.7f})" for x in grid]
        lines.append(r"\draw[" + style + "] plot coordinates {")
        for first in range(0, len(coords), 6):
            lines.append("    " + " ".join(coords[first:first + 6]))
        lines.append("};")
    return "\n".join(lines)


def earnings_cone():
    """Center each date at the mean to show the spread of a closely matched book."""
    dates = records("study/nii_cone.csv")
    assert len(dates) == 13

    def deviation(row, field):
        return (float(row[field]) - float(row["Mean"])) / 1000

    def points(field, reverse=False):
        coords = [f"({month},{deviation(row, field):.7f})" for month, row in enumerate(dates)]
        return " -- ".join(reversed(coords) if reverse else coords)

    lines = [r"\node[anchor=west,font=\small\bfseries] at (-.4,4.35) "
             r"{Cumulative NII less the mean across paths, EUR thousands};"]
    for lower, upper, shade in [("P05", "P95", 16), ("P25", "P75", 34)]:
        lines.append(r"\fill[black!" + str(shade) + "] " + points(lower) + " -- "
                     + points(upper, True) + " -- cycle;")
    for amount in (-3, -2, -1, 0, 1, 2, 3):
        style = "black" if amount == 0 else "black!24,thin"
        lines.append(rf"\draw[{style}] (0,{amount}) -- (12,{amount});")
        lines.append(rf"\node[anchor=east] at (0,{amount}) {{${amount}$}};")
    for month, name in [(0, "Jan 26"), (3, "Apr"), (6, "Jul"), (9, "Oct"), (12, "Jan 27")]:
        lines.append(rf"\node[anchor=north] at ({month},-3.1) {{{name}}};")
    lines.append(r"\draw[thick,dashed] " + points("selected") + ";")
    for field in ("P05", "P25", "Mean", "P75", "P95"):
        endpoint = deviation(dates[-1], field)
        lines.append(rf"\node[right] at (12,{endpoint:.7f}) {{{field}}};")
    return "\n".join(lines)


def precision_panel():
    """Contrast the same tests and limits at both sample sizes, by scramble."""
    panel = {(int(r["paths"]), int(r["seed"]), r["id"]): r for r in records("precision.csv")}
    lines = []
    for seed in sorted({key[1] for key in panel}):
        fields = [str(seed)]
        for count in (4096, 65536):
            for key in ("I04", "I06", "I07"):
                row = panel[count, seed, key]
                value = f"{float(row['signed_error']):+.3f}"
                if row["result"] == "FAIL":
                    value = r"\mathbf{" + value + "}"
                fields.append("$" + value + "$")
        lines.append(" & ".join(fields) + r" \\")
    return "\n".join(lines)


def document():
    check_evidence()
    body = "\n".join(file.read_text().rstrip() for file in sorted(SRC.glob("*.tex"))) + "\n"
    section = None
    for match in re.finditer(r"\\Sec\{(\d+)\}|\\Results\{([^}]+)\}", body):
        if match[1]:
            section = match[1]
        else:
            assert all(ROWS[key]["section"] == section for key in match[2].split()), match[2]
    body = expand_sections(body, MATH, ROWS)
    body = re.sub(r"\\Source\{(rust|python)\}\{([^}]+)\}\{(\d+)\}\{([^}]+)\}", source_link, body)
    body = re.sub(r"\\Tests\{([RPY])(\d+)-(\d+)\}", test_links, body)
    body = re.sub(r"\\Test\{(\w+)\}", lambda m: hyperlink(TESTS[m[1]]["url"], m[1]), body)
    body = re.sub(r"\\File\{([^}]+)\}\{([^}]+)\}", lambda m: hyperlink(BASE + m[1], m[2]), body)
    values = {
        **RUN["source"],
        "clock": RUN["utc"].split("+")[0].replace("T", " "),
        "queried": CI["observed_utc"],
        "rustjob": CI["rust"]["workflow"],
        "pythonjob": CI["python"]["workflow"],
        "curves": distribution_chart(),
        "cone": earnings_cone(),
        "precision": precision_panel(),
    }
    for key, value in values.items():
        body = body.replace("@" + key + "@", value)
    assert not re.search(r"@[a-z]+@", body)
    return body


def check_outline(pdf):
    verify_outline(pdf, MATH)


def verify(pdf, check_page):
    check_outline(pdf)
    assert pdf.metadata["producer"].startswith("pdfTeX")
    assert pdf.metadata["title"].startswith("MDD-39")
    for page in pdf:
        check_page(page, internal=True)
    text = verify_tables(pdf, ROWS)
    urls = {link["uri"] for page in pdf for link in page.get_links() if "uri" in link}
    for key, row in TESTS.items():
        assert key in text and row["url"] in urls, key
    for language, revision in RUN["source"].items():
        assert revision in text and CI[language]["workflow"] in urls
    for name in ("inventory.csv", "test-map.csv", "run.json", "regressions.txt", "precision.csv"):
        assert BASE + "evidence/alm/" + name in urls
    assert "??" not in text and "NOTEXECUTED" in text and "run.py--verify" in text
    assert all(0 <= link["page"] < len(pdf) for page in pdf for link in page.get_links() if "uri" not in link)
