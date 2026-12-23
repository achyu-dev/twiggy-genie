from app.security import hash_password, hash_token, new_token, password_matches


def test_password_is_hashed_with_its_own_salt() -> None:
    first, second = hash_password("correct horse"), hash_password("correct horse")

    assert "correct horse" not in first
    assert first != second
    assert password_matches("correct horse", first)
    assert not password_matches("wrong horse", first)


def test_no_password_works_without_an_account() -> None:
    assert not password_matches("anything", None)


def test_tokens_are_unique_and_stored_as_hashes() -> None:
    token = new_token()

    assert token.startswith("twiggy_")
    assert token != new_token()
    assert hash_token(token) == hash_token(token)
    assert token not in hash_token(token)
