from pathlib import Path

import pytest


def test_open_reader_parses_hidden_inputs():
    from sjtu_thesis.reader import parse_reader

    rs = parse_reader(Path("tests/fixtures/reader.html").read_text("utf-8"))
    assert rs.page_total == 161
    assert (rs.page_width, rs.page_height) == (1000, 1414)
    assert rs.store_prefix == "__PREFIX__"
    assert rs.fid == "__FID__"


def test_null_prefix_is_resolve_error():
    from sjtu_thesis.errors import ResolveError
    from sjtu_thesis.reader import parse_reader

    html = (
        '<input type="hidden" value="null" id="sm_img_url">'
        '<input type="hidden" value="161" id="endpage">'
    )
    with pytest.raises(ResolveError):
        parse_reader(html)


def test_image_url_pads_to_five_digits():
    from sjtu_thesis.reader import image_url

    assert image_url("p", 7).endswith("/store/p/P01_00007.jpg")


def test_resolve_fid_follows_redirect_chain():
    from sjtu_thesis.reader import resolve_fid

    class Resp:
        def __init__(self, status, location=None):
            self.status_code = status
            self.headers = {"Location": location} if location else {}

    class FakeClient:
        def __init__(self, responses):
            self.responses = list(responses)
            self.urls = []

        def request(self, url, **kwargs):
            self.urls.append(url)
            return self.responses.pop(0)

    client = FakeClient(
        [
            Resp(302, "http://thesis.lib.sjtu.edu.cn:8443/online/onlinePDF?f=x"),
            Resp(302, "http://thesis.lib.sjtu.edu.cn:8443/read/pdfjavaServlet?path=y"),
            Resp(302, "pdfindex.jsp?fid=abc123"),
        ]
    )
    assert resolve_fid(client, "160315", "yanjiu") == "abc123"
    assert "paper_link.asp?paperid=160315" in client.urls[0]


def test_resolve_fid_without_fid_raises():
    from sjtu_thesis.errors import ResolveError
    from sjtu_thesis.reader import resolve_fid

    class Resp:
        status_code = 200
        headers: dict = {}

    class FakeClient:
        def request(self, url, **kwargs):
            return Resp()

    with pytest.raises(ResolveError):
        resolve_fid(FakeClient(), "1")


def test_resolve_fid_refreshes_session_on_login_redirect():
    from sjtu_thesis.reader import resolve_fid

    class Resp:
        def __init__(self, status, location=None):
            self.status_code = status
            self.headers = {"Location": location} if location else {}

    class FakeClient:
        def __init__(self):
            self.calls = 0
            self.refreshes = 0

        def request(self, url, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return Resp(302, "https://jaccount.sjtu.edu.cn/jaccount/jalogin?sid=x")
            return Resp(302, "pdfindex.jsp?fid=after-refresh")

        def refresh_session(self):
            self.refreshes += 1
            return True

    client = FakeClient()
    assert resolve_fid(client, "1") == "after-refresh"
    assert client.refreshes == 1


def test_resolve_fid_raises_auth_required_when_refresh_fails():
    from sjtu_thesis.errors import AuthRequired
    from sjtu_thesis.reader import resolve_fid

    class Resp:
        status_code = 302
        headers = {"Location": "https://jaccount.sjtu.edu.cn/jaccount/jalogin"}

    class FakeClient:
        def request(self, url, **kwargs):
            return Resp()

        def refresh_session(self):
            return False

    with pytest.raises(AuthRequired):
        resolve_fid(FakeClient(), "1")
