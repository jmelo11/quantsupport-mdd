"""Assembly and rendered checks for model papers following the 47-section standard."""

import re

from evidence import ROOT

SECTIONS = (ROOT / "src/standard/sections.txt").read_text().splitlines()


def number(value, digits):
    if value == "NA":
        return "NA"
    value = float(value)
    if value == 0:
        return "$0$"
    if value.is_integer() and abs(value) < 10_000:
        return f"${int(value)}$"
    if abs(value) < 1e-4 or abs(value) >= 10**digits or (digits <= 3 and abs(value) < 1e-2):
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


def result_table(keys, rows):
    lines = [
        r"\par\begingroup\footnotesize\setlength{\tabcolsep}{2pt}\renewcommand{\arraystretch}{1.19}",
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrrrrl@{}}",
        r"\toprule ID & Reference & Observed & Abs. error & Rel. error & Limit & Status \\ \midrule",
    ]
    for key in keys.split():
        row = rows[key]
        status = row["result"]
        if status == "FAIL":
            status = r"\textbf{FAIL}"
        lines.append(" & ".join([key, *fields(row), status]) + r" \\")
    return "\n".join([*lines, r"\bottomrule\end{tabular*}\par\endgroup"])


def expand_sections(body, subsections, rows):
    """Expand each heading exactly once and account for every archived decision."""
    assert re.findall(r"\\Sec\{(\d+)\}", body) == list(map(str, range(1, 48)))
    assert re.findall(r"\\Sub\{(\d+)\}", body) == list(map(str, range(1, len(subsections) + 1)))
    keys = " ".join(re.findall(r"\\Results\{([^}]+)\}", body)).split()
    assert sorted(keys) == sorted(rows)
    body = re.sub(
        r"\\Sec\{(\d+)\}",
        lambda m: r"\section{" + SECTIONS[int(m[1]) - 1] + r"}\label{sec:" + m[1] + "}",
        body,
    )
    body = re.sub(
        r"\\Sub\{(\d+)\}", lambda m: r"\subsection{" + subsections[int(m[1]) - 1] + "}", body
    )
    body = re.sub(r"\\Results\{([^}]+)\}", lambda m: result_table(m[1], rows), body)
    return body


def verify_outline(pdf, subsections):
    titles = [(level, title) for level, title, _ in pdf.get_toc()]
    expected = [(1, f"{n} {name}") for n, name in enumerate(SECTIONS, 1)]
    expected[9:9] = [(2, f"9.{n} {name}") for n, name in enumerate(subsections, 1)]
    assert len(pdf) <= 30 and titles == expected, (
        len(pdf),
        [x for x in titles if x not in expected],
    )


def verify_tables(pdf, rows):
    """Reconcile values as printed, including exponents, errors and decisions."""
    text = re.sub(r"\s+", "", "".join(page.get_text() for page in pdf)).replace(
        "−", "-"
    )
    for key, row in rows.items():
        values = "".join(fields(row)).replace(r"\!\times\!", "×")
        values = re.sub(r"[\${}^]", "", values)
        assert text.count(key + values + row["result"]) == 1, (key, values)
    return text
