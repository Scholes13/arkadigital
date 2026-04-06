def test_app_imports_without_missing_runtime_modules():
    from apps.api.src.main import app

    assert app is not None
