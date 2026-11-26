import pytest


def _write_pages(tmp_path, n, size=(200, 283)):
    from PIL import Image

    for i in range(1, n + 1):
        Image.new("RGB", size, "white").save(tmp_path / f"P01_{i:05d}.jpg", "JPEG")


def test_complete_build_sets_metadata(tmp_path):
    import pymupdf

    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.models import ReadSession

    pages = tmp_path / "work"
    pages.mkdir()
    _write_pages(pages, 3)
    rs = ReadSession("f", "p", 3, 200, 283)
    res = build_pdf(
        pages,
        tmp_path / "out.pdf",
        read=rs,
        meta={"title": "题名", "author": "作者", "subject": "2025 硕士", "keywords": "导师"},
    )
    assert res.pages == 3 and res.missing == []
    with pymupdf.open(res.path) as doc:
        assert doc.page_count == 3
        assert doc.metadata["title"] == "题名"
    assert not (tmp_path / "out.pdf.tmp").exists()


def test_missing_pages_refuse_without_flag(tmp_path):
    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.errors import IncompleteThesis
    from sjtu_thesis.models import ReadSession

    pages = tmp_path / "work"
    pages.mkdir()
    _write_pages(pages, 2)
    rs = ReadSession("f", "p", 4, 200, 283)
    with pytest.raises(IncompleteThesis) as e:
        build_pdf(pages, tmp_path / "out.pdf", read=rs, meta={})
    assert e.value.missing == [3, 4]
    assert not (tmp_path / "out.pdf").exists()


def test_placeholders_keep_page_count_and_report_missing(tmp_path):
    import pymupdf

    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.models import ReadSession

    pages = tmp_path / "work"
    pages.mkdir()
    _write_pages(pages, 2)
    rs = ReadSession("f", "p", 4, 200, 283)
    res = build_pdf(pages, tmp_path / "out.pdf", read=rs, meta={}, allow_placeholders=True)
    assert res.pages == 4 and res.missing == [3, 4]
    with pymupdf.open(res.path) as doc:
        assert doc.page_count == 4
