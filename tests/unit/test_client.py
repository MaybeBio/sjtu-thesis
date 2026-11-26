import pytest


class FakeResp:
    def __init__(self, status=200, body=b"", url="http://thesis.lib.sjtu.edu.cn/sub.asp", history=()):
        self.status_code = status
        self.content = body
        self.url = url
        self.history = list(history)
        self.headers = {}


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, url, **kw):
        self.calls += 1
        return self.responses.pop(0)


def test_image_rejects_campus_network_stub():
    from sjtu_thesis.client import Client
    from sjtu_thesis.errors import CampusNetworkRequired

    stub = "<script type='text/javascript'>alert('不能打开！');window.close();</script>".encode()
    c = Client(FakeSession([FakeResp(200, stub)]))
    with pytest.raises(CampusNetworkRequired):
        c.get_image("http://thesis.lib.sjtu.edu.cn:8443/read/store/x/P01_00001.jpg", "http://ref")


def test_not_ready_image_raises():
    from sjtu_thesis.client import Client
    from sjtu_thesis.errors import ImageNotReady

    c = Client(FakeSession([FakeResp(404, b"")]))
    with pytest.raises(ImageNotReady):
        c.get_image("http://x/P01_00002.jpg", "http://ref")


def test_auth_required_triggers_one_refresh_retry():
    from sjtu_thesis.client import Client

    login = FakeResp(
        200, "<title>上海交通大学统一身份认证</title>".encode(),
        url="https://jaccount.sjtu.edu.cn/jaccount/jalogin",
    )
    ok = FakeResp(200, "<html><table><tr><td>1</td></tr></table>共 3 条记录</html>".encode())
    refreshed = []
    c = Client(FakeSession([login, ok]), refresh=lambda: refreshed.append(1) or True)
    html = c.get_html("http://thesis.lib.sjtu.edu.cn/sub.asp?page=1")
    assert "条记录" in html
    assert refreshed == [1]


def test_empty_result_is_not_auth_failure():
    from sjtu_thesis.client import is_empty_result

    assert is_empty_result("<html>共 0 条记录</html>") is True
    assert is_empty_result("<html>没有这句话</html>") is False


def test_expired_session_without_table_is_auth_required():
    """A 200 page with no table and no '共 0 条记录' means the session lapsed."""
    from sjtu_thesis.client import Client
    from sjtu_thesis.errors import AuthRequired

    blank = FakeResp(200, "<html><body>请登录</body></html>".encode())
    c = Client(FakeSession([blank]), refresh=lambda: False)
    with pytest.raises(AuthRequired):
        c.get_html("http://thesis.lib.sjtu.edu.cn/sub.asp?page=1", expect_table=True)


def test_empty_result_page_passes_expect_table():
    from sjtu_thesis.client import Client

    empty = FakeResp(200, "<html><body>共 0 条记录</body></html>".encode())
    c = Client(FakeSession([empty]))
    html = c.get_html("http://thesis.lib.sjtu.edu.cn/sub.asp?page=1", expect_table=True)
    assert "共 0 条记录" in html


def test_empty_result_matches_real_markup():
    """The site wraps the count in <font>, so a plain regex misses it."""
    from sjtu_thesis.client import is_empty_result

    html = '<font size="-1">主题：<font color="#990000">xyz</font>，共 <font color="#990000">0 </font> 条记录</font>'
    assert is_empty_result(html) is True
