def test_app_module_imports_and_version():
    import app.main
    from app.version import VERSION

    assert app.main.create_app is not None
    assert VERSION
