from eval.compare import compare_results


def test_ordered_exact_match():
    result = compare_results(
        ["value"],
        [(1,)],
        ["value"],
        [(1,)],
        strict=True,
        order_matters=True,
    )
    assert result.ok


def test_unordered_ignores_row_order_but_keeps_duplicates():
    gold = [("a",), ("b",)]
    actual = [("b",), ("a",)]
    assert compare_results(["v"], gold, ["v"], actual, strict=True, order_matters=False).ok
    assert not compare_results(
        ["v"],
        [("a",), ("a",)],
        ["v"],
        [("a",)],
        strict=True,
        order_matters=False,
    ).ok


def test_numeric_tolerance():
    result = compare_results(
        ["value"],
        [(1,)],
        ["value"],
        [(1.0000001,)],
        strict=True,
        order_matters=True,
    )
    assert result.ok


def test_lenient_extra_columns():
    assert compare_results(
        ["a"],
        [(1,)],
        ["a", "b"],
        [(1, 2)],
        strict=False,
        order_matters=False,
        allow_extra_columns=True,
    ).ok
    assert not compare_results(
        ["a"],
        [(1,)],
        ["a", "b"],
        [(1, 2)],
        strict=False,
        order_matters=False,
        allow_extra_columns=False,
    ).ok


def test_null_is_not_empty_string():
    assert compare_results(
        ["v"],
        [(None,)],
        ["v"],
        [(None,)],
        strict=True,
        order_matters=False,
    ).ok
    assert not compare_results(
        ["v"],
        [(None,)],
        ["v"],
        [("",)],
        strict=True,
        order_matters=False,
    ).ok


def test_empty_result():
    assert compare_results(["v"], [], ["v"], [], strict=True, order_matters=False).ok
    assert not compare_results(["v"], [], ["v"], [(1,)], strict=True, order_matters=False).ok


def test_truncation_fails():
    result = compare_results(
        ["v"],
        [(1,)],
        ["v"],
        [(1,)],
        strict=True,
        order_matters=False,
        actual_truncated=True,
    )
    assert not result.ok
    assert result.reason == "TRUNCATED"


def test_strict_column_count():
    result = compare_results(
        ["a", "b"],
        [(1, 2)],
        ["a"],
        [(1,)],
        strict=True,
        order_matters=False,
    )
    assert not result.ok
    assert result.reason == "COLUMN_COUNT"
