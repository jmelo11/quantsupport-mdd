"""Verify the assembled editions, navigation, text and typeset mathematics."""
import fitz
from evidence import BASE, ROOT, SHA, inventory

DOCS = ROOT / "docs"


def content(page):
    return " ".join(page.get_text().split())


def uris(page):
    return {link["uri"] for link in page.get_links() if link["kind"] == fitz.LINK_URI}


def check_pages(doc):
    for page in doc:
        text = content(page)
        assert len(text) > 160 and "\ufffd" not in text and "\x00" not in text
        for word in page.get_text("words"):
            assert page.rect.contains(fitz.Rect(word[:4])), (page.number, word)
        for link in page.get_links():
            if link["kind"] == fitz.LINK_GOTO:
                assert 0 <= link["page"] < len(doc)
            else:
                assert link["kind"] == fitz.LINK_URI and SHA in link["uri"]


def main():
    items = inventory()
    master = fitz.open(DOCS/"QuantSupport-MDD.pdf")
    guide = fitz.open(DOCS/"MDD-00-guia.pdf")
    assert len(guide) == 8 and len(master) == 8+4*len(items) == 128
    assert len(list(DOCS.glob("*.pdf"))) == 32
    assert len(master.get_toc()) == 128
    check_pages(master)
    check_pages(guide)
    numbers = {l["page"] for p in (2,3) for l in master[p].get_links() if l["kind"] == fitz.LINK_GOTO}
    assert numbers == set(range(8,128,4))
    total_equations = 0
    for i, record in enumerate(items):
        key = record["id"]
        paths = list(DOCS.glob("MDD-" + key + "-*.pdf"))
        assert len(paths) == 1
        doc = fitz.open(paths[0])
        check_pages(doc)
        assert len(doc) == 4 and len(doc.get_toc()) == 4
        for j in range(4):
            panel = master[8+4*i+j]
            assert content(panel) == content(doc[j])
            assert record["title"] in content(panel)
            assert uris(panel) == uris(doc[j])
            # Render with the same scale to detect missing or divergent content.
            zoom = fitz.Matrix(1,1)
            assert panel.get_pixmap(matrix=zoom).digest == doc[j].get_pixmap(matrix=zoom).digest
        displays = [rect for _, _, parent, rect in doc[1].get_xobjects() if not parent]
        assert len(displays) == 1+len(record["math"])
        total_equations += len(displays)
        assert any("LatinModernMath" in f[3] for f in doc[1].get_fonts())
        assert not doc[1].get_images()
        for path, name, _ in record["checks"]:
            assert name in content(doc[3])
            assert any(u.startswith(BASE+path+"#L") for u in uris(doc[3]))
        assert all(BASE+source in uris(doc[3]) for source in record["source"])
    links = sum(len(p.get_links()) for p in master)
    print(f"{len(items)} documents, {total_equations} displays, {links} links, {len(master)} pages verified")


if __name__ == "__main__":
    main()
