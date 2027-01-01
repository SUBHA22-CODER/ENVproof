import service


def test_settings():
    assert service.settings("a: 1") == {"a": 1}


def test_revision():
    assert service.revision()


def test_session():
    assert service.session()
