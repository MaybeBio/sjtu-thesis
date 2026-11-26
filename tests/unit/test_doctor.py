def test_doctor_reports_campus_network_hint():
    from sjtu_thesis.cli.doctor import run_checks
    from sjtu_thesis.errors import CampusNetworkRequired

    class C:
        def get_html(self, url):
            return "<html>共 5 条记录</html>"

        def get_image(self, url, referer):
            raise CampusNetworkRequired("需要校内网络")

    checks = run_checks(lambda: C(), probe_paperid="160315")
    by_name = {c.name: c for c in checks}
    assert by_name["image"].ok is False
    assert "VPN" in by_name["image"].hint or "代理" in by_name["image"].hint


def test_doctor_reports_expired_session():
    from sjtu_thesis.cli.doctor import run_checks
    from sjtu_thesis.errors import AuthRequired

    class C:
        def get_html(self, url):
            raise AuthRequired("需要登录")

        def get_image(self, url, referer):
            raise AuthRequired("需要登录")

    checks = run_checks(lambda: C())
    by_name = {c.name: c for c in checks}
    assert by_name["session"].ok is False
    assert "login" in by_name["session"].hint


def test_doctor_all_good_when_site_and_image_work():
    from sjtu_thesis.cli.doctor import run_checks

    class C:
        def get_html(self, url):
            return "<html>共 5 条记录</html>"

        def get_image(self, url, referer):
            return b"\xff\xd8" + b"\x00" * 6000

    checks = run_checks(lambda: C())
    by_name = {c.name: c for c in checks}
    assert by_name["site"].ok is True
    assert by_name["session"].ok is True
    assert by_name["image"].ok is True
    assert set(by_name) == {"proxy", "site", "session", "image"}
