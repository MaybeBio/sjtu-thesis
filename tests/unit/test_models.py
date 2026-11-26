def test_incomplete_thesis_carries_missing_pages():
    from sjtu_thesis.errors import IncompleteThesis

    err = IncompleteThesis("缺页", missing=[12, 13])
    assert err.missing == [12, 13]
    assert "缺页" in str(err)


def test_thesis_record_defaults():
    from sjtu_thesis.models import ThesisRecord

    rec = ThesisRecord(paperid="160315", title_zh="题名", author="作者", year="2025", degree="硕士")
    assert rec.has_fulltext is True
    assert rec.link_type == ""
