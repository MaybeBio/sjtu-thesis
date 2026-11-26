def _seed(tmp_path, rows):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    for r in rows:
        s.upsert_thesis(ThesisRecord(**r))
    return s


ROWS = [
    dict(paperid="1", title_zh="基于机器学习的方法研究", author="A", year="2025", degree="硕士"),
    dict(paperid="2", title_zh="量子纠缠态检测", author="B", year="2024", degree="博士"),
]


def test_long_query_uses_trigram(tmp_path):
    s = _seed(tmp_path, ROWS)
    assert [r.paperid for r in s.search("机器学习")] == ["1"]


def test_short_query_falls_back_to_like(tmp_path):
    s = _seed(tmp_path, ROWS)
    assert [r.paperid for r in s.search("量子")] == ["2"]
    assert [r.paperid for r in s.search("数学")] == []


def test_search_matches_author_and_mentor(tmp_path):
    s = _seed(
        tmp_path,
        [
            dict(paperid="3", title_zh="某题目", author="陆心怡", year="2025", degree="硕士"),
            dict(paperid="4", title_zh="另一题目", author="某人", year="2025", degree="硕士", mentor="张小群"),
        ],
    )
    assert [r.paperid for r in s.search("陆心怡")] == ["3"]
    assert [r.paperid for r in s.search("张小群")] == ["4"]


def test_search_survives_quotes_and_orders_by_year(tmp_path):
    s = _seed(
        tmp_path,
        [
            dict(paperid="5", title_zh='机器学习"引号"测试', author="A", year="2020", degree="硕士"),
            dict(paperid="6", title_zh="机器学习另一篇", author="B", year="2025", degree="硕士"),
        ],
    )
    hits = s.search('机器学习"引号')
    assert [r.paperid for r in hits] == ["5"]
    assert [r.paperid for r in s.search("机器学习")] == ["6", "5"]  # year DESC


def test_update_refreshes_index(tmp_path):
    from sjtu_thesis.models import ThesisRecord

    s = _seed(tmp_path, ROWS)
    s.upsert_thesis(
        ThesisRecord("2", "量子纠缠态检测与数学工具", "B", "2024", "博士")
    )
    assert [r.paperid for r in s.search("数学工具")] == ["2"]


def test_rows_written_before_triggers_can_still_be_deleted(tmp_path):
    """A library whose rows predate the FTS triggers must stay usable.

    Deleting such a row runs FTS5's 'delete' command for an entry the index
    never had, which SQLite reports as "database disk image is malformed".
    ``migrate`` has to rebuild the index so this cannot happen.
    """
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    s.conn.execute("DROP TRIGGER theses_fts_ai")
    s.conn.execute(
        "INSERT INTO theses(paperid, title_zh, title_norm, title_en, keywords, author, "
        "mentor, abstract) VALUES ('old', '旧数据', '旧数据', 'x', 'y', 'z', 'w', '摘要内容')"
    )
    s.conn.commit()

    s.migrate()  # must notice the index is short and rebuild it

    s.conn.execute("DELETE FROM theses WHERE paperid = 'old'")
    s.conn.commit()
    assert s.get_thesis("old") is None
