from pathlib import Path

FIXTURE = Path("tests/fixtures/search.html")


class StubClient:
    def __init__(self, html):
        self.html = html
        self.urls: list[str] = []

    def get_html(self, url, **kwargs):
        self.urls.append(url)
        return self.html


def test_harvest_default_is_one_page(tmp_path):
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store

    client = StubClient(FIXTURE.read_text("utf-8"))
    s = Store(tmp_path / "lib.db")
    s.migrate()
    stats = harvest(client, s, "机器学习", with_detail=False)
    assert stats["pages"] == 1
    assert stats["saved"] == 20
    assert stats["embargoed"] == 3
    assert all("page=1" in u for u in client.urls)


def test_harvest_all_follows_last_page(tmp_path, monkeypatch):
    from sjtu_thesis import batch
    from sjtu_thesis.store import Store

    client = StubClient(FIXTURE.read_text("utf-8"))
    monkeypatch.setattr(batch, "parse_last_page", lambda h: 3)
    s = Store(tmp_path / "lib.db")
    s.migrate()
    stats = batch.harvest(
        client, s, "q", all_pages=True, with_detail=False, max_pages=None
    )
    assert len(client.urls) == 3
    assert stats["pages"] == 3


def test_harvest_enriches_with_detail(tmp_path):
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store

    detail = Path("tests/fixtures/detail.html").read_text("utf-8")

    class DetailClient(StubClient):
        def get_html(self, url, **kwargs):
            self.urls.append(url)
            return detail if "sub2.asp" in url else self.html

    client = DetailClient(FIXTURE.read_text("utf-8"))
    s = Store(tmp_path / "lib.db")
    s.migrate()
    harvest(client, s, "q", with_detail=True)
    rec = s.get_thesis("163041")
    assert rec is not None and rec.abstract.startswith("随着社会")


def test_harvest_marks_embargoed_rows(tmp_path):
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    harvest(StubClient(FIXTURE.read_text("utf-8")), s, "q", with_detail=False)
    assert s.get_download("163058")["status"] == "embargoed"
    assert s.get_download("163041")["status"] == "pending"


def test_harvest_queues_downloadable_rows_as_pending(tmp_path):
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    harvest(StubClient(FIXTURE.read_text("utf-8")), s, "q", with_detail=False)
    assert s.get_download("163041")["status"] == "pending"
    assert s.get_download("163058")["status"] == "embargoed"


def test_harvest_does_not_reset_a_finished_download(tmp_path):
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    harvest(StubClient(FIXTURE.read_text("utf-8")), s, "q", with_detail=False)
    s.set_download("163041", status="done", pdf_path="/tmp/x.pdf")
    harvest(StubClient(FIXTURE.read_text("utf-8")), s, "q", with_detail=False)
    assert s.get_download("163041")["status"] == "done"


def test_harvest_flags_the_safety_limit(tmp_path, monkeypatch):
    from sjtu_thesis import batch
    from sjtu_thesis.store import Store

    monkeypatch.setattr(batch, "MAX_PAGES_SAFETY", 2)
    s = Store(tmp_path / "lib.db")
    s.migrate()
    stats = batch.harvest(
        StubClient(FIXTURE.read_text("utf-8")), s, "q", all_pages=True,
        max_pages=None, with_detail=False,
    )
    assert stats["truncated"] is True
