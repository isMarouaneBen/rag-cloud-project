import pytest
from eki.domain.acl import allowed_scopes, can_access
from eki.domain.chunking import clean, split_text
from eki.domain.models import Role, Scope


def test_it_role_sees_public_and_it_only():
    assert allowed_scopes(Role.IT) == {Scope.PUBLIC, Scope.IT}
    assert not can_access(Role.IT, Scope.RH)


def test_rh_role_sees_public_and_rh_only():
    assert allowed_scopes(Role.RH) == {Scope.PUBLIC, Scope.RH}
    assert not can_access(Role.RH, Scope.IT)


def test_admin_sees_everything_and_unknown_role_nothing():
    assert allowed_scopes(Role.ADMIN) == set(Scope)
    assert allowed_scopes("guest") == set()  # type: ignore[arg-type]  fail closed


def test_split_text_overlap_and_coverage():
    words = [f"w{i}" for i in range(100)]
    chunks = split_text(" ".join(words), chunk_size=30, overlap=10)
    assert [len(c.split()) for c in chunks] == [30, 30, 30, 30, 20]
    assert chunks[0].split()[-10:] == chunks[1].split()[:10]
    assert chunks[-1].split()[-1] == "w99"


def test_split_text_short_and_empty():
    assert split_text("a b c", 10, 2) == ["a b c"]
    assert split_text("   ", 10, 2) == []


def test_split_text_rejects_bad_params():
    with pytest.raises(ValueError):
        split_text("a b", 0, 0)
    with pytest.raises(ValueError):
        split_text("a b", 5, 5)


def test_clean_normalises_whitespace_and_keeps_paragraphs_unicode():
    raw = "Première  ligne\r\n\r\n\r\nDeuxième\tligne  é à ç\x00\n"
    assert clean(raw) == "Première ligne\n\nDeuxième ligne é à ç"
