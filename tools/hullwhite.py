"""Assemble the Hull–White validation paper from prose and frozen execution evidence."""

import csv
import io
import json
import re
import subprocess
import sys

from results import BASELINE, GROUPS, RUN

from evidence import BASE, ROOT, SHA

SRC = ROOT / "src/hullwhite"
DATA = ROOT / "evidence/hullwhite"
SECTIONS = (ROOT / "src/standard/sections.txt").read_text().splitlines()
MATH = (SRC / "subsections.txt").read_text().splitlines()
CI = json.loads((DATA / "github-actions.json").read_text())
META = json.loads((DATA / "run.json").read_text())
RAW = {
    k: float(v)
    for k, v in csv.reader(
        (DATA / "measurements.tsv").read_text().splitlines(), delimiter="\t"
    )
}
ROWS = {
    row["id"]: row
    for row in csv.DictReader((DATA / "results.csv").read_text().splitlines())
}
for group in GROUPS["26"]:
    for row in group["rows"]:
        ROWS[row["id"]] = dict(
            row,
            relative_error=row["absolute_error"] / abs(row["reference"]),
            section=27,
            source=group["source"],
        )


def inventory_csv():
    """Provide one row per local decision without adding duplicates to the base register."""
    stream = io.StringIO()
    columns = (
        "id",
        "section",
        "test",
        "unit",
        "reference",
        "observed",
        "absolute_error",
        "relative_error",
        "limit",
        "result",
        "source",
        "prior_result",
        "engine",
        "date_utc",
    )
    writer = csv.DictWriter(stream, columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in sorted(
        ROWS.values(), key=lambda item: (int(item["section"]), item["id"])
    ):
        base = row["id"].startswith("26-")
        writer.writerow(
            {
                **row,
                "engine": SHA,
                "date_utc": RUN["date"] if base else META["utc"],
                "source": row["source"]
                if base
                else "validation/hullwhite/run.py#compare",
                "prior_result": BASELINE[row["id"]]["result"] if base else "NA",
            }
        )
    return stream.getvalue()


def number(value, digits):
    if value == "NA":
        return "NA"
    value = float(value)
    if value == 0:
        return "$0$"
    if abs(value) < 1e-4 or (digits <= 3 and abs(value) < 1e-2):
        mantissa, power = f"{value:.{digits - 1}e}".split("e")
        mantissa = mantissa.rstrip("0").rstrip(".")
        return (
            "$"
            + ("" if mantissa == "1" else mantissa + r"\!\times\!")
            + r"10^{"
            + str(int(power))
            + "}$"
        )
    return "$" + f"{value:.{digits}g}" + "$"


def fields(row):
    return [
        number(row[key], n)
        for key, n in [
            ("reference", 9),
            ("observed", 9),
            ("absolute_error", 3),
            ("relative_error", 3),
            ("limit", 3),
        ]
    ]


def result_table(keys):
    lines = [
        r"\par\begingroup\footnotesize\setlength{\tabcolsep}{2pt}\renewcommand{\arraystretch}{1.19}",
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrrl@{}}",
        r"\toprule ID & Reference & Observed & Abs. error & Rel. error & Limit & Status \\ \midrule",
    ]
    for key in keys.split():
        row = ROWS[key]
        status = row["result"]
        if status == "FAIL":
            status = r"\textbf{FAIL}"
        lines.append(" & ".join([key, *fields(row), status]) + r" \\")
    return "\n".join([*lines, r"\bottomrule\end{tabular*}\par\endgroup"])


def check_evidence():
    subprocess.run(
        [sys.executable, ROOT / "validation/hullwhite/run.py", "--verify"],
        check=True,
        capture_output=True,
    )
    assert len(SECTIONS) == 47 and len(MATH) == 16
    assert CI["rust"]["head_sha"] == META["engine"] == SHA == CI["python"]["core_sha"]
    assert CI["python"]["head_sha"] == RUN["bindings"]
    for job in (CI["rust"], CI["python"]):
        assert job["status"] == "completed" and job["conclusion"] == "success"
        assert (
            job["jobs_total"] == job["jobs_passed"]
            and job["head_tree"] == job["checkout_tree"]
        )
        assert all(t["status"] == "PASS" for t in job["tests"])
    assert len(CI["rust"]["tests"]) == 44 and len(CI["python"]["tests"]) == 2
    assert (
        sum(t["name"].startswith("models::hullwhite::") for t in CI["rust"]["tests"])
        == 20
    )
    assert {key for key, row in ROWS.items() if row["result"] == "FAIL"} == {
        "D1",
        "D2",
        "D3",
        "D4",
        "K1",
    }
    assert len(ROWS) == 38


def source_link(match):
    repo, path, line, label = match.groups()
    if repo == "rust":
        base = BASE
    else:
        base = f"https://github.com/jmelo11/quantsupport-python/blob/{RUN['bindings']}/"
    return r"\href{" + base + path + r"\#L" + line + "}{" + label + "}"


def test_map():
    lines = []
    with (DATA / "test-map.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len({row["test"] for row in rows}) == len(rows) == 24
    for row in rows:
        job = CI[row["suite"]]
        assert row["job_url"] == job["job_url"]
        assert any(
            t["name"] == row["test"] and t["status"] == row["status"]
            for t in job["tests"]
        )
        ref = r"\Source" + "".join(
            "{" + row[k] + "}" for k in ("suite", "path", "line", "id")
        )
        crit = re.sub(r"1e-(\d+)", r"$10^{-\1}$", row["criterion"])
        lines.append(" & ".join([ref, row["objective"], crit, row["status"]]) + r" \\")
    return "\n".join(lines)


def document():
    check_evidence()
    body = (
        "\n".join(path.read_text().rstrip() for path in sorted(SRC.glob("*.tex")))
        + "\n"
    )
    assert re.findall(r"\\Sec\{(\d+)\}", body) == list(map(str, range(1, 48)))
    assert re.findall(r"\\Sub\{(\d+)\}", body) == list(map(str, range(1, 17)))
    keys = " ".join(re.findall(r"\\Results\{([^}]+)\}", body)).split()
    assert sorted(keys) == sorted(ROWS)
    body = re.sub(
        r"\\Sec\{(\d+)\}",
        lambda m: r"\section{" + SECTIONS[int(m[1]) - 1] + r"}\label{sec:" + m[1] + "}",
        body,
    )
    body = re.sub(
        r"\\Sub\{(\d+)\}", lambda m: r"\subsection{" + MATH[int(m[1]) - 1] + "}", body
    )
    body = re.sub(r"\\Results\{([^}]+)\}", lambda m: result_table(m[1]), body)
    body = body.replace("@tests@", test_map())
    body = re.sub(
        r"\\Source\{(rust|python)\}\{([^}]+)\}\{(\d+)\}\{([^}]+)\}", source_link, body
    )
    tokens = {
        "rust": SHA,
        "python": RUN["bindings"],
        "run": META["utc"].split("+")[0].replace("T", " "),
        "rustjob": CI["rust"]["job_url"],
        "pythonjob": CI["python"]["job_url"],
        "rusturl": CI["rust"]["html_url"],
        "pythonurl": CI["python"]["html_url"],
        "rustmerge": CI["rust"]["checkout_sha"],
        "pythonmerge": CI["python"]["checkout_sha"],
        "jacobian": (r" \\" + "\n").join(
            " & ".join(f"{RAW[f'jac{i}{j}']:.7f}" for j in range(3)) for i in range(3)
        ),
        "history": "\n".join(
            " & ".join(
                [
                    key,
                    f"{float(BASELINE[key]['observed']):.6f}",
                    f"{ROWS[key]['observed']:.6f}",
                    BASELINE[key]["result"],
                    ROWS[key]["result"],
                ]
            )
            + r" \\"
            for key in ("26-B1", "26-B2", "26-B3")
        ),
    }
    for key, value in tokens.items():
        body = body.replace("@" + key + "@", value)
    assert not re.search(r"@[a-z]+@", body)
    return body


def check_outline(pdf):
    titles = [(level, title) for level, title, _ in pdf.get_toc()]
    expected = [(1, f"{n} {name}") for n, name in enumerate(SECTIONS, 1)]
    expected[9:9] = [(2, f"9.{n} {name}") for n, name in enumerate(MATH, 1)]
    assert len(pdf) <= 30 and titles == expected, (
        len(pdf),
        [x for x in titles if x not in expected],
    )


def verify(pdf, check_page):
    check_outline(pdf)
    assert (DATA / "inventory.csv").read_text() == inventory_csv()
    assert pdf.metadata["producer"].startswith("pdfTeX")
    for page in pdf:
        check_page(page, internal=True)
    text = re.sub(r"\s+", "", "".join(page.get_text() for page in pdf)).replace(
        "−", "-"
    )
    for key, row in ROWS.items():
        values = "".join(fields(row)).replace(r"\!\times\!", "×")
        values = re.sub(r"[\${}^]", "", values)
        assert text.count(key + values + row["result"]) == 1, (key, values)
    uris = {item["uri"] for page in pdf for item in page.get_links() if "uri" in item}
    for job in [CI["rust"], CI["python"]]:
        assert job["job_url"] in uris and job["html_url"] in uris
        assert job["head_sha"] in text and job["checkout_sha"] in text
    assert sum(url.startswith("https://doi.org/") for url in uris) >= 6
    assert "??" not in text and "NOTEXECUTED" in text and "run.py--verify" in text
    assert all(
        0 <= link["page"] < len(pdf)
        for page in pdf
        for link in page.get_links()
        if "uri" not in link
    )
    tests = list(csv.DictReader((DATA / "test-map.csv").read_text().splitlines()))
    module = {
        test["name"]
        for test in CI["rust"]["tests"]
        if test["name"].startswith("models::hullwhite::")
    }
    assert module == {row["test"] for row in tests if row["id"].startswith("U")}
    for row in tests:
        job = CI[row["suite"]]
        url = f"https://github.com/{job['repo']}/blob/{job['head_sha']}/{row['path']}#L{row['line']}"
        assert url in uris and row["id"] in text, row["test"]


if __name__ == "__main__":
    check_evidence()
    (DATA / "inventory.csv").write_text(inventory_csv())
