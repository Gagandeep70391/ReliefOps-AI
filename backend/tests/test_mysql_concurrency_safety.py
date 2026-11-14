import pytest

from scripts.mysql_concurrency_check import validate_mysql_test_url


def test_mysql_runner_requires_explicit_test_url():
    with pytest.raises(ValueError, match="RELIEFOPS_MYSQL_TEST_URL"):
        validate_mysql_test_url(None)


def test_mysql_runner_rejects_non_mysql_dialects():
    with pytest.raises(ValueError, match="MySQL or MariaDB"):
        validate_mysql_test_url("sqlite:///reliefops_test_sandbox.db")


def test_mysql_runner_requires_disposable_schema_name():
    with pytest.raises(ValueError, match="reliefops_test_"):
        validate_mysql_test_url("mysql+pymysql://user:password@localhost/reliefops")


def test_mysql_runner_accepts_only_named_test_schema():
    parsed = validate_mysql_test_url(
        "mysql+pymysql://user:password@localhost/reliefops_test_concurrency"
    )
    assert parsed.database == "reliefops_test_concurrency"
    assert parsed.drivername == "mysql+pymysql"
