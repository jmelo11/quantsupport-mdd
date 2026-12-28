"""Check the inventory, standalone English LaTeX sources, evidence and rendered PDFs."""

import csv
import json
import re
from collections import Counter
from hashlib import sha256
from math import isfinite

import fitz
from inventory import inventory_csv
from register import BATCHES, EXCEPTIONS, RETESTS, register_source
from results import BASELINE, GROUPS, REGRESSIONS, RUN, numeric, observations, regressions

from build import (
    BASE,
    DOCS,
    LATEX,
    REFERENCES,
    SHA,
    SUBJECTS,
    TITLES,
    document,
    file_stem,
    paper_records,
)
from evidence import ROOT, inventory


def check_page(page, internal=False):
    text = page.get_text()
    assert len(text) > 400 and "\ufffd" not in text and "\x00" not in text
    assert "Draft for independent validation" in text
    assert not page.get_images(), "Expected native text and math rather than images"
    for word in page.get_text("words"):
        assert page.rect.contains(fitz.Rect(word[:4])), (page.number, word)
    # Check every pixel, including table rules, against the monochrome design.
    raster = page.get_pixmap(matrix=fitz.Matrix(1, 1), colorspace=fitz.csRGB)
    rgb = raster.samples
    assert rgb[0::3] == rgb[1::3] == rgb[2::3]
    allowed = {fitz.LINK_URI, fitz.LINK_GOTO, fitz.LINK_NAMED} if internal else {fitz.LINK_URI}
    assert all(link["kind"] in allowed for link in page.get_links())


def verify_results(page, rows):
    """Match the four rounded numeric columns and the decision for each PDF row."""
    text = re.sub(r"\s+", "", page.get_text()).replace("−", "-")
    for row in rows:
        key = row["id"]
        values = (
            numeric(row["reference"]),
            numeric(row["observed"]),
            numeric(row["absolute_error"], 6 if row["result"] == "FAIL" else 3),
            numeric(row["limit"], 4),
        )
        expected = "".join(values).replace(r"\!\times\!", "×")
        expected = re.sub(r"[\${}^]", "", expected)
        decision = "Pass" if row["result"] == "PASS" else "FAIL"
        assert key in text, key
        row_pattern = re.escape(key) + r".{0,85}?" + re.escape(expected + decision)
        assert len(re.findall(row_pattern, text)) == 1, (key, expected, decision)


def verify_run(records):
    """Independently verify file provenance, exported observations and the test register."""
    inventory_text = (ROOT / "evidence/test-inventory.csv").read_text(encoding="utf-8-sig")
    assert inventory_text == inventory_csv()
    for name, digest in RUN["files"].items():
        assert sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    classes = json.loads((ROOT / "validation/classification.json").read_text())
    with (ROOT / "evidence/validation.csv").open(encoding="utf-8-sig", newline="") as stream:
        exported = list(csv.DictReader(stream))
    ledger = {line["id"]: line for line in exported}
    assert len(ledger) == len(exported) and ledger.keys() == classes.keys()
    assert set(GROUPS) == {record["id"] for record in records}
    for model in records:
        key = model["id"]
        for case in GROUPS[key]:
            path, function = case["source"].split("#")
            assert path in RUN["files"] and f"def {function}(" in (ROOT / path).read_text()
            for row in case["rows"]:
                test_id = row["id"]
                assert classes[test_id] == [row["test"], row["category"]]
                error = row["observed"] - row["reference"]
                assert isfinite(error) and isfinite(row["limit"]) and row["limit"] >= 0
                assert error == row["signed_error"] and abs(error) == row["absolute_error"]
                assert row["result"] == ("PASS" if abs(error) <= row["limit"] else "FAIL")
                expected = dict(
                    document=("CS-" if key == "23" else "MDD-") + key,
                    product=model["title"],
                    method=model["engine"],
                    group=case["title"],
                    run_date=RUN["date"],
                    engine=SHA[:10],
                    bindings=RUN["bindings"][:10],
                    design=case["setup"],
                    interpretation=case["interpretation"],
                    source=case["source"],
                    **row,
                )
                assert ledger.pop(test_id) == {k: str(v) for k, v in expected.items()}, test_id
    assert not ledger
    assert (LATEX / "Validation-register.tex").read_text() == register_source()
    catalogue = json.loads((ROOT / "validation/reasonableness/cases.json").read_text())
    assert len(REGRESSIONS) == len(catalogue) == 58
    assert {row["source"] for row in REGRESSIONS} == catalogue.keys()
    for number, row in enumerate(REGRESSIONS, 1):
        definition = catalogue[row["source"]]
        for field in ("criterion", "scenario", "finding", "baseline"):
            assert row[field] == definition[field]
        assert row["models"].split() == definition["models"]
        assert row["id"] == f"R{number:02}" and row["result"] in ("PASS", "FAIL")
    with fitz.open(ROOT / "evidence/Validation-register.pdf") as register:
        assert len(register) == 23 + len(BATCHES) and len(register.get_toc()) == 42 + len(BATCHES)
        for page in register:
            check_page(page)
        verify_history(register[0], RETESTS, [])
        for i, cases in enumerate(BATCHES):
            verify_history(register[23 + i], [], cases)
        for i, key in enumerate(GROUPS):
            verify_results(register[4 + i // 2], observations(key))
    print(
        f"Verified {len(exported)} comparisons including {len(EXCEPTIONS)} exceptions across CSV, JSON, source and PDF."
    )


def verify_history(page, rows, cases):
    text = re.sub(r"\s+", "", page.get_text()).replace("−", "-")
    for row in rows:
        prior = BASELINE.get(row["id"])
        old = prior["result"] if prior else "New"
        prior_value = numeric(prior["observed"]) if prior else ""
        numbers = (prior_value + numeric(row["observed"])).replace(r"\!\times\!", "×")
        expected = re.sub(r"[\${}^]", "", numbers) + old + row["result"]
        assert re.search(re.escape(row["id"]) + r".{0,95}?" + re.escape(expected), text), (
            row["id"],
            expected,
        )
    for case in cases:
        row_text = text.rsplit(case["id"], 1)[-1]
        decision = case["baseline"] + case["result"]
        assert case["id"] in text and decision in re.split(r"R[0-9]{2}", row_text)[0], case["id"]


def verify(record):
    key = record["id"]
    stem = file_stem(key)
    tex = (LATEX / (stem + ".tex")).read_text(encoding="utf-8")
    assert tex == document(record), f"Regenerate {stem}"
    assert not re.search(
        r"\b(?:vencimiento|cumplimiento|devengo|ejemplo|riesgo|curva|fecha|tasa|mercado|prima|precio)\b",
        tex,
        re.I,
    )
    assert "{,}" not in tex
    if key == "39":
        from alm import verify as verify_alm
        with fitz.open(DOCS / (stem + ".pdf")) as pdf:
            verify_alm(pdf, check_page)
            return len(pdf)
    if key == "26":
        from hullwhite import verify as verify_hullwhite
        with fitz.open(DOCS / (stem + ".pdf")) as pdf:
            verify_hullwhite(pdf, check_page)
            return len(pdf)
    assert tex.count(r"\begin{equation}") == len(record["math"])
    assert tex.count(r"\begin{equation*}") == 1
    assert len(record["steps"]) == 3 and len(record["checks"]) == 2
    with fitz.open(DOCS / (stem + ".pdf")) as pdf:
        assert len(pdf) == 7 and pdf.metadata["producer"].startswith("pdfTeX")
        assert all(t in pdf.metadata["title"] for t in TITLES[key][:2])
        outline = pdf.get_toc()
        assert [x[2] for x in outline] == [1] * 4 + [2] * 2 + [3] * 4 + [4] * 4 + [5, 6, 6, 7]
        assert [x[1].split()[0] for x in outline] == [str(i) for i in range(1, 19)]
        for page in pdf:
            check_page(page)
        verify_results(pdf[4], observations(key))
        verify_history(pdf[6], observations(key), regressions(key))
        assert "Not run." in pdf[5].get_text()
        fonts = [font[3] for font in pdf[1].get_fonts()]
        assert any("LMMath" in font for font in fonts) or any("LMMI" in font for font in fonts), (
            fonts
        )
        assert BASE.replace("/blob/", "/tree/").rstrip("/") in {
            link["uri"] for link in pdf[0].get_links()
        }
        links = {link["uri"] for link in pdf[3].get_links()}
        expected = {BASE + path for path in record["source"]}
        for path, name, _ in record["checks"]:
            line = REFERENCES[path + "#" + name]["line"]
            expected.add(BASE + path + "#L" + str(line))
        assert links == expected and all(SHA in url for url in links), (key, links ^ expected)
        return len(pdf)


def main():
    records = paper_records()
    indexed = [key for group in SUBJECTS.values() for key in group]
    assert Counter(indexed) == Counter(r["id"] for r in records)
    names = {file_stem(key) for key in indexed}
    assert {path.stem for path in DOCS.glob("*.pdf")} == names
    assert {path.stem for path in LATEX.glob("*-*.tex")} == names | {"Validation-register"}
    verify_run(inventory())
    pages = 0
    for record in records:
        try:
            pages += verify(record)
        except AssertionError as error:
            raise AssertionError(f"Document {record['id']} needs review: {error}") from error
    print(
        f"{len(records)} separate papers, {pages} pages. "
        f"Verified {len(REFERENCES)} baseline unit-test references and the MDD-26 and MDD-39 supplements."
    )


if __name__ == "__main__":
    main()
