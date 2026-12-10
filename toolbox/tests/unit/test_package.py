import toolbox


def test_package_imports_and_reports_its_version() -> None:
    assert toolbox.__version__ == "0.1.0"
