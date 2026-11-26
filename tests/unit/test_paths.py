def test_sanitize_strips_illegal_and_truncates_bytes():
    from sjtu_thesis.paths import sanitize_filename

    assert sanitize_filename('a/b\\c:d*e?f"g<h>i|j') == "abcdefghij"
    out = sanitize_filename("中" * 200)
    assert len(out.encode("utf-8")) <= 150
    assert out and not out.endswith(" ")


def test_pdf_name_shape():
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.paths import pdf_name

    rec = ThesisRecord(
        paperid="160315", title_zh="量子纠缠态检测", author="陆心怡", year="2025", degree="硕士"
    )
    assert pdf_name(rec) == "2025_硕士_陆心怡_量子纠缠态检测_160315.pdf"
