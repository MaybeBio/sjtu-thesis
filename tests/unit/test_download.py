import io


def _jpeg(size=(120, 170)) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, "JPEG")
    return buffer.getvalue()


READER_HTML = """
<html><body>
<input type="hidden" value="PREFIX" id="sm_img_url">
<input type="hidden" value="2" id="endpage">
<input type="hidden" value="120" id="pagewidth">
<input type="hidden" value="170" id="pageheight">
<input type="hidden" value="FID" id="fid">
</body></html>
"""


class _Resp:
    def __init__(self, status, location=None):
        self.status_code = status
        self.headers = {"Location": location} if location else {}


class FakeClient:
    def __init__(self, image=None, detail=""):
        self._image = image or _jpeg()
        self._detail = detail
        self.requests = 0

    def request(self, url, **kwargs):
        return _Resp(302, "pdfindex.jsp?fid=FID")

    def get_html(self, url, **kwargs):
        if "sub2.asp" in url:
            return self._detail
        return READER_HTML

    def get_image(self, url, referer):
        return self._image


class NoImageClient(FakeClient):
    def get_image(self, url, referer):
        from sjtu_thesis.errors import ImageNotReady

        raise ImageNotReady("not generated")


def test_embargoed_paper_is_recorded_not_raised(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord("1", "T", "A", "2025", "硕士", has_fulltext=False)
    out = download_one(client=None, store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path))
    assert out["status"] == "embargoed"
    assert s.get_download("1")["status"] == "embargoed"


def test_skip_when_done_and_file_exists(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord("2", "T", "A", "2025", "硕士")
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.7")
    s.upsert_thesis(rec)
    s.set_download("2", status="done", pdf_path=str(pdf))
    out = download_one(client=None, store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path))
    assert out["status"] == "done"
    assert out["pdf_path"] == str(pdf)


def test_full_pipeline_produces_pdf(tmp_path):
    import pymupdf

    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord("3", "题名", "作者", "2025", "硕士", mentor="导师")
    out = download_one(
        client=FakeClient(), store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path)
    )
    assert out["status"] == "done"
    assert out["pages"] == 2 and out["missing"] == []
    assert s.get_download("3")["status"] == "done"
    assert s.get_download("3")["sha256"]
    with pymupdf.open(out["pdf_path"]) as doc:
        assert doc.page_count == 2
    assert not (tmp_path / ".work").exists()  # scratch dirs cleaned up, parents too


def test_missing_pages_mark_failed_and_keep_images(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord("4", "题名", "作者", "2025", "硕士")
    out = download_one(
        client=NoImageClient(),
        store=s,
        rec=rec,
        opts=DownloadOptions(out_dir=tmp_path, page_timeout=0),
    )
    assert out["status"] == "failed"
    assert out["missing"] == [1, 2]
    stored = s.get_download("4")
    assert stored["status"] == "failed"
    assert stored["missing_pages"] == [1, 2]
    assert "缺少" in stored["last_error"]
    assert (tmp_path / ".work" / "4").exists()  # resumable


def test_link_type_filled_from_detail_when_missing(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    detail = '<a href="paper_link.asp?paperid=5&link_type=yanjiu">阅读全文</a>'
    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord("5", "题名", "作者", "2025", "硕士")
    download_one(
        client=FakeClient(detail=detail), store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path)
    )
    assert s.get_download("5")["status"] == "done"
