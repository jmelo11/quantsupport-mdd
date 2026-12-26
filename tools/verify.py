"""Check the inventory, standalone English LaTeX sources, evidence and rendered PDFs."""
from collections import Counter
import re

import fitz

from build import BASE, DOCS, LATEX, REFERENCES, SHA, SUBJECTS, TITLES, document, file_stem
from evidence import inventory


def check_page(page):
    text = page.get_text()
    assert len(text) > 400 and "\ufffd" not in text and "\x00" not in text
    assert "Draft for independent validation" in text
    assert not page.get_images(), "Expected native text and math rather than images"
    for word in page.get_text("words"):
        assert page.rect.contains(fitz.Rect(word[:4])), (page.number, word)
    # Check every pixel, including table rules, against the monochrome design.
    raster = page.get_pixmap(matrix=fitz.Matrix(1,1), colorspace=fitz.csRGB)
    rgb = raster.samples
    assert rgb[0::3] == rgb[1::3] == rgb[2::3]
    assert all(link["kind"] == fitz.LINK_URI for link in page.get_links())


def verify(record):
    key = record["id"]
    stem = file_stem(key)
    tex = (LATEX/(stem+".tex")).read_text(encoding="utf-8")
    assert tex == document(record), f"Regenerate {stem}"
    assert not re.search(r"\b(?:vencimiento|cumplimiento|devengo|ejemplo|riesgo|curva|fecha|tasa|mercado|prima|precio)\b",tex,re.I)
    assert "{,}" not in tex
    assert tex.count(r"\begin{equation}") == len(record["math"])
    assert tex.count(r"\begin{equation*}") == 1
    assert len(record["steps"]) == 3 and len(record["checks"]) == 2
    with fitz.open(DOCS/(stem+".pdf")) as pdf:
        assert len(pdf) == 4 and pdf.metadata["producer"].startswith("pdfTeX")
        assert all(t in pdf.metadata["title"] for t in TITLES[key][:2])
        outline = pdf.get_toc()
        assert [x[2] for x in outline] == [1]*4+[2]*2+[3]*4+[4]*4
        assert [x[1].split()[0] for x in outline] == [str(i) for i in range(1,15)]
        for page in pdf:
            check_page(page)
        fonts = [font[3] for font in pdf[1].get_fonts()]
        assert any("LMMath" in font for font in fonts) or any("LMMI" in font for font in fonts), fonts
        assert BASE.replace("/blob/", "/tree/").rstrip("/") in {link["uri"] for link in pdf[0].get_links()}
        links = {link["uri"] for link in pdf[3].get_links()}
        expected = {BASE+path for path in record["source"]}
        for path, name, _ in record["checks"]:
            line = REFERENCES[path+"#"+name]["line"]
            expected.add(BASE+path+"#L"+str(line))
        assert links == expected and all(SHA in url for url in links), (key, links ^ expected)


def main():
    records = inventory()
    indexed = [key for group in SUBJECTS.values() for key in group]
    assert Counter(indexed) == Counter(r["id"] for r in records)
    names = {file_stem(key) for key in indexed}
    assert {path.stem for path in DOCS.glob("*.pdf")} == names
    assert {path.stem for path in LATEX.glob("*-*.tex")} == names
    for record in records:
        try:
            verify(record)
        except AssertionError as error:
            raise AssertionError(f"Document {record['id']} needs review: {error}") from error
    count = sum(len(row["math"])+1 for row in records)
    print(f"{len(records)} separate papers, {len(records)*4} pages, {count} displays, "
          f"{len(REFERENCES)} distinct unit-test references verified.")


if __name__ == "__main__":
    main()
