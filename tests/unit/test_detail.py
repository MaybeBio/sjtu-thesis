from pathlib import Path

FIXTURE = Path("tests/fixtures/detail.html")


def test_abstract_is_the_cell_before_the_label():
    from sjtu_thesis.detail import parse_detail

    d = parse_detail(FIXTURE.read_text("utf-8"))
    assert len(d["abstract"]) > 100
    assert d["abstract"].startswith("随着社会")
    assert d["keywords"] and "，" in d["keywords"]


def test_link_type_recovered_from_detail():
    from sjtu_thesis.detail import parse_detail

    d = parse_detail(FIXTURE.read_text("utf-8"))
    assert d["link_type"] == "yanjiu"


def test_enrich_keeps_search_fields_when_detail_missing():
    from sjtu_thesis.detail import enrich
    from sjtu_thesis.models import ThesisRecord

    rec = ThesisRecord(paperid="1", title_zh="T", author="A", year="2025", degree="硕士", mentor="M")
    out = enrich(rec, "<html></html>")
    assert out.mentor == "M" and out.paperid == "1"


def test_parse_detail_reads_all_labelled_fields():
    from sjtu_thesis.detail import parse_detail

    d = parse_detail(FIXTURE.read_text("utf-8"))
    assert d["author"] == "王辰霈"
    assert d["degree"] == "硕士" and d["year"] == "2025"
    assert d["mentor"] == "马汝辉"
    assert d["title_en"].startswith("Federated learning")


def test_embargoed_detail_page_marks_no_fulltext():
    from sjtu_thesis.detail import parse_detail

    html = (
        "<html><body><table>"
        "<tr><td>中文题名：</td><td>某保密论文</td></tr>"
        "</table><font>论文保密</font></body></html>"
    )
    assert parse_detail(html)["has_fulltext"] is False


def test_normal_detail_page_marks_fulltext():
    from sjtu_thesis.detail import parse_detail

    data = parse_detail(FIXTURE.read_text("utf-8"))
    assert data["has_fulltext"] is True
