from workflowtrim.fetch import valid_repo


def test_valid_repository_names():
    assert valid_repo("pallets/flask")
    assert valid_repo("a-b_c.d/e.f-g")


def test_invalid_repository_names_are_rejected():
    for bad in ["", "flask", "a/b/c", "../etc/passwd", "a/..", "a/b?x=1", "a b/c", "a/b#frag", None]:
        assert not valid_repo(bad), bad
