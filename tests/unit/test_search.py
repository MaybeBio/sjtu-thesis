from pathlib import Path

import lxml.html as LH

from sjtu_thesis.search import build_url, parse_last_page, parse_results, parse_total

FIXTURE = Path("tests/fixtures/search.html")


def test_parse_results_skips_header_and_marks_embargoed():
    recs = parse_results(FIXTURE.read_text("utf-8"))
    assert len(recs) == 20
    assert recs[0].paperid and recs[0].title_zh
    assert any(not r.has_fulltext for r in recs)


def test_parse_total_and_last_page():
    html = FIXTURE.read_text("utf-8")
    assert parse_total(html) == 2027
    assert parse_last_page(html) == 102


def test_mentor_maps_to_teacher_token():
    assert "choose_key=teacher" in build_url("张三", by="mentor")


def test_empty_result_page_yields_no_records():
    assert parse_results("<html>共 0 条记录</html>") == []


def test_embargoed_row_still_has_paperid_from_detail_link():
    recs = parse_results(FIXTURE.read_text("utf-8"))
    embargoed = [r for r in recs if not r.has_fulltext]
    assert embargoed
    assert all(r.paperid.isdigit() for r in embargoed)


def test_row_fields_are_parsed():
    recs = parse_results(FIXTURE.read_text("utf-8"))
    first = recs[0]
    assert first.link_type == "yanjiu"
    assert first.degree in {"硕士", "博士"}
    assert first.year.isdigit() and len(first.year) == 4
    assert first.mentor and first.department.startswith("(")
