from app.agent.heavy import is_heavy_sql


def test_simple_select_is_not_heavy() -> None:
    assert is_heavy_sql("SELECT name FROM countries LIMIT 10") is False
    assert is_heavy_sql("SELECT 1") is False


def test_join_is_heavy() -> None:
    assert is_heavy_sql("SELECT a.id FROM a JOIN b ON a.id = b.id") is True


def test_aggregate_is_heavy() -> None:
    assert is_heavy_sql("SELECT COUNT(*) FROM countries") is True


def test_group_by_is_heavy() -> None:
    assert is_heavy_sql("SELECT country, COUNT(*) FROM countries GROUP BY country") is True


def test_subquery_is_heavy() -> None:
    assert is_heavy_sql("SELECT * FROM (SELECT id FROM countries) t") is True


def test_union_is_heavy() -> None:
    assert is_heavy_sql("SELECT id FROM countries UNION SELECT id FROM cities") is True


def test_window_function_is_heavy() -> None:
    assert is_heavy_sql("SELECT id, SUM(amount) OVER (PARTITION BY country) FROM orders") is True


def test_long_sql_is_heavy() -> None:
    sql = "SELECT name FROM countries WHERE 1 = 1 " + ("-- padding " * 400)
    assert is_heavy_sql(sql) is True
