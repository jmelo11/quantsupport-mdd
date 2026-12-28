"""Assemble MDD-39 from the evidence for its own pair of feature revisions."""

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
    assert len(ROWS) == 77 and all(row["result"] == "PASS" for row in ROWS.values())
    assert {key for key, row in ROWS.items() if row["prior_result"] == "FAIL"} == {"I04", "I06", "I07"}
    prior = records("precision.csv")
    assert len([r for r in prior if r["paths"] == "4096" and r["result"] == "FAIL"]) == 9
    assert len(TESTS) == 117 and all(row["status"] == "PASS" for row in TESTS.values())
    history = (DATA / "regressions.txt").read_text()
    for key in ("R12", "R28", "R35"):
        assert TESTS[key]["prior"] == "FAIL" and TESTS[key]["test"] + " ... FAILED" in history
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
    """Trace both empirical CDFs as step functions, retaining all observations."""
    paths = records("study/scenarios.csv")
    assert len(paths) == 512
    lines = []
    for tenor, style in [("3M", "semithick"), ("6M", "very thick,dashed")]:
        income = sorted(float(row["nii_" + tenor]) / 1000 for row in paths)
        lines.append(r"\draw[" + style + "] (30,0)")
        for rank, amount in enumerate(income, 1):
            lines.append(f" -| ({amount:.5f},{100 * rank / len(paths):.7f})")
        lines.append(" -- (150,100);")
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
    body = re.sub(r"\\Tests\{([RXP])(\d+)-(\d+)\}", test_links, body)
    body = re.sub(r"\\Test\{(\w+)\}", lambda m: hyperlink(TESTS[m[1]]["url"], m[1]), body)
    body = re.sub(r"\\File\{([^}]+)\}\{([^}]+)\}", lambda m: hyperlink(BASE + m[1], m[2]), body)
    values = {
        **RUN["source"],
        "clock": RUN["utc"].split("+")[0].replace("T", " "),
        "queried": CI["observed_utc"],
        "rustjob": CI["rust"]["workflow"],
        "pythonjob": CI["python"]["workflow"],
        "curves": distribution_chart(),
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
