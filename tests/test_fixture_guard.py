import pytest

from db_env import validate_test_admin_url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://user:***@db.example.com/data",
        "postgresql://user:***@supabase.co/data",
        "postgresql://user:***@10.0.0.5/data",
    ],
)
def test_refuses_non_local_test_admin_url(url):
    with pytest.raises(ValueError):
        validate_test_admin_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://user:***@localhost/data",
        "postgresql://user:***@127.0.0.1/data",
        "postgresql://user:***@[::1]/data",
        "postgresql://user:***@postgres/data",
    ],
)
def test_allows_local_or_ci_test_admin_url(url):
    validate_test_admin_url(url)
