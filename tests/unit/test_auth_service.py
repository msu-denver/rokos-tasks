"""
File: test_auth_service.py
Description: Unit tests for AuthService validation rules, password hashing,
    and error reporting using an in-memory repository fake.
Author(s): Tyler Black
"""

import io
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from scripts import create_admin
from src.business.auth_service import (
    AdminProvisioningError,
    AuthService,
    RegistrationError,
    is_safe_redirect,
)
from src.data.models.user import User
from src.data.repositories.user_repository import DuplicateUsernameError

USERNAME_FORMAT_ERROR = (
    "Username must be 3\u201320 characters: letters, numbers, or underscores."
)


class FakeUserRepository:
    """In-memory repository fake for isolated AuthService testing."""

    def __init__(self, users: list[User] | None = None) -> None:
        """Initialize fake repository with optional initial users."""
        self._users: list[User] = users or []
        self.commit_count = 0

    def get_by_username(self, name: str) -> User | None:
        """Retrieve user case-insensitively from memory."""
        for user in self._users:
            if user.username.lower() == name.lower():
                return user
        return None

    def get_by_id(self, user_id: int) -> User | None:
        """Retrieve user by primary key identifier."""
        for user in self._users:
            if user.id == user_id:
                return user
        return None

    def add(self, user: User) -> User:
        """Add user or raise DuplicateUsernameError if duplicate."""
        if self.get_by_username(user.username) is not None:
            raise DuplicateUsernameError("duplicate")
        self._users.append(user)
        return user

    def commit(self) -> None:
        """Record commit operation."""
        self.commit_count += 1


def test_register_creates_user_with_hashed_password() -> None:
    """Verify successful registration hashes password and verifies."""
    repo = FakeUserRepository()
    service = AuthService(repo)

    user = service.register("valid_user", "password123", "password123")

    assert user.username == "valid_user"
    assert user.password_hash != "password123"
    assert check_password_hash(user.password_hash, "password123") is True


def test_register_trims_username() -> None:
    """Verify whitespace is trimmed from registered username."""
    repo = FakeUserRepository()
    service = AuthService(repo)

    user = service.register("   spaced_user   ", "password123", "password123")

    assert user.username == "spaced_user"


def test_register_rejects_short_username() -> None:
    """Verify username under 3 characters is rejected."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register("ab", "password123", "password123")

    assert "username" in exc_info.value.errors
    assert exc_info.value.errors["username"] == USERNAME_FORMAT_ERROR


def test_register_rejects_long_username() -> None:
    """Verify username over 20 characters is rejected."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register("a" * 21, "password123", "password123")

    assert exc_info.value.errors["username"] == USERNAME_FORMAT_ERROR


@pytest.mark.parametrize(
    "bad_name",
    [
        "user-name",
        "user.name",
        "user@name",
        "user name",
        "user#1",
    ],
)
def test_register_rejects_disallowed_characters(bad_name: str) -> None:
    """Verify username containing invalid symbols is rejected."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register(bad_name, "password123", "password123")

    assert exc_info.value.errors["username"] == USERNAME_FORMAT_ERROR


def test_register_rejects_taken_username() -> None:
    """Verify exact existing username is rejected as taken."""
    existing = User(username="taken_user", password_hash="dummy_hash")
    service = AuthService(FakeUserRepository([existing]))

    with pytest.raises(RegistrationError) as exc_info:
        service.register("taken_user", "password123", "password123")

    assert exc_info.value.errors["username"] == "That username is taken."


def test_register_rejects_case_variant_of_existing_username() -> None:
    """Verify registering Tyler after tyler is rejected as taken."""
    existing = User(username="tyler", password_hash="dummy_hash")
    service = AuthService(FakeUserRepository([existing]))

    with pytest.raises(RegistrationError) as exc_info:
        service.register("Tyler", "password123", "password123")

    assert exc_info.value.errors["username"] == "That username is taken."


def test_register_rejects_short_password() -> None:
    """Verify password shorter than 8 characters is rejected."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register("valid_user", "short", "short")

    assert (
        exc_info.value.errors["password"]
        == "Password must be at least 8 characters."
    )


def test_register_rejects_long_password() -> None:
    """Verify password longer than 128 characters is rejected."""
    service = AuthService(FakeUserRepository())
    long_password = "p" * 129

    with pytest.raises(RegistrationError) as exc_info:
        service.register("valid_user", long_password, long_password)

    assert (
        exc_info.value.errors["password"]
        == "Password must be 128 characters or fewer."
    )


def test_register_rejects_mismatched_confirmation() -> None:
    """Verify password mismatch raises confirm field error."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register("valid_user", "password123", "different_pass")

    assert exc_info.value.errors["confirm"] == "Passwords don't match."


def test_register_reports_all_failing_fields() -> None:
    """Verify multiple failing fields return one message per field."""
    service = AuthService(FakeUserRepository())

    with pytest.raises(RegistrationError) as exc_info:
        service.register("ab", "short", "mismatch")

    errors = exc_info.value.errors
    assert "username" in errors
    assert "password" in errors
    assert "confirm" in errors
    assert errors["username"] == USERNAME_FORMAT_ERROR


def test_register_commits_via_repository_on_success() -> None:
    """Verify successful registration commits through the repository."""
    repo = FakeUserRepository()
    service = AuthService(repo)

    service.register("valid_user", "password123", "password123")

    assert repo.commit_count == 1


def test_get_user_returns_user_or_none() -> None:
    """Verify get_user retrieves user by id or returns None if missing."""
    existing = User(id=42, username="existing_user", password_hash="hash")
    repo = FakeUserRepository([existing])
    service = AuthService(repo)

    assert service.get_user(42) == existing
    assert service.get_user(999) is None


def test_register_handles_race_condition_duplicate_from_repository() -> None:
    """Verify repository DuplicateUsernameError translates to taken error."""

    class DuplicateRaisingRepo:
        def __init__(self) -> None:
            self.commit_count = 0

        def get_by_username(self, name: str) -> User | None:
            return None

        def get_by_id(self, user_id: int) -> User | None:
            return None

        def add(self, user: User) -> User:
            raise DuplicateUsernameError("race collision")

        def commit(self) -> None:
            self.commit_count += 1

    repo = DuplicateRaisingRepo()
    service = AuthService(repo)

    with pytest.raises(RegistrationError) as exc_info:
        service.register("race_user", "password123", "password123")

    assert exc_info.value.errors["username"] == "That username is taken."
    assert repo.commit_count == 0


@pytest.mark.parametrize(
    "submitted_name",
    [
        "tyler",
        "TYLER",
        "Tyler",
        "tYlEr",
        "  Tyler  ",
    ],
)
def test_authenticate_success_in_any_username_case(
    submitted_name: str,
) -> None:
    """Verify authenticate succeeds regardless of username case."""
    password = "secret_password_1"
    hashed = generate_password_hash(password)
    user = User(id=1, username="Tyler", password_hash=hashed)
    service = AuthService(FakeUserRepository([user]))

    authenticated_user = service.authenticate(submitted_name, password)

    assert authenticated_user is not None
    assert authenticated_user.username == "Tyler"
    assert authenticated_user.id == 1


def test_authenticate_returns_none_for_unknown_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify authenticate returns None when username does not exist."""
    service = AuthService(FakeUserRepository())
    checked: list[str] = []

    def check_hash(password_hash: str, password: str) -> bool:
        checked.append(password_hash)
        return check_password_hash(password_hash, password)

    monkeypatch.setattr(
        "src.business.auth_service.check_password_hash", check_hash
    )

    assert service.authenticate("ghost_user", "any_password") is None
    assert len(checked) == 1


def test_authenticate_returns_none_for_wrong_password() -> None:
    """Verify authenticate returns None when password does not match hash."""
    user = User(
        id=2,
        username="SpacePlayer",
        password_hash=generate_password_hash("correct_password"),
    )
    service = AuthService(FakeUserRepository([user]))

    assert service.authenticate("SpacePlayer", "wrong_password") is None


@pytest.mark.parametrize(
    ("bad_user", "bad_pass"),
    [
        ("", "password123"),
        ("   ", "password123"),
        ("bad\x00name", "password123"),
        ("SpacePlayer", ""),
        ("", ""),
    ],
)
def test_authenticate_returns_none_for_empty_inputs(
    bad_user: str, bad_pass: str
) -> None:
    """Verify authenticate returns None for blank or empty credentials."""
    user = User(
        id=3,
        username="SpacePlayer",
        password_hash=generate_password_hash("password123"),
    )
    service = AuthService(FakeUserRepository([user]))

    assert service.authenticate(bad_user, bad_pass) is None


@pytest.mark.parametrize(
    "safe_target",
    [
        "/play/3",
        "/start",
        "/play/3?step=1",
        "/",
        "/settings/profile",
    ],
)
def test_is_safe_redirect_accepts_relative_paths(safe_target: str) -> None:
    """Verify is_safe_redirect allows valid relative path targets."""
    assert is_safe_redirect(safe_target) is True


@pytest.mark.parametrize(
    "unsafe_target",
    [
        "https://evil.com",
        "http://evil.com",
        "//evil.com",
        r"/\evil.com",
        "/\t\\evil.com",
        "/start\r\n",
        "/\\evil.com",
        "javascript:alert(1)",
        "",
        None,
        "   ",
        "evil.com",
        "ftp://evil.com/payload",
    ],
)
def test_is_safe_redirect_rejects_unsafe_targets(
    unsafe_target: str | None,
) -> None:
    """Verify is_safe_redirect blocks non-relative and invalid targets."""
    assert is_safe_redirect(unsafe_target) is False


def test_is_safe_redirect_handles_parsing_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify is_safe_redirect returns False if urlsplit raises ValueError."""
    import urllib.parse

    def broken_urlsplit(_url: str) -> urllib.parse.SplitResult:
        raise ValueError("Malformed URL")

    monkeypatch.setattr("src.business.auth_service.urlsplit", broken_urlsplit)
    assert is_safe_redirect("/some/path") is False


def test_is_safe_redirect_rejects_parsed_scheme_or_netloc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify is_safe_redirect rejects targets parsed with scheme or netloc."""
    import urllib.parse

    fake_result = urllib.parse.SplitResult(
        scheme="javascript",
        netloc="injected",
        path="/start",
        query="",
        fragment="",
    )
    monkeypatch.setattr(
        "src.business.auth_service.urlsplit", lambda _url: fake_result
    )
    assert is_safe_redirect("/start") is False


def test_upsert_admin_creates_a_new_admin() -> None:
    """Create the admin with the supplied hash."""
    repo = FakeUserRepository([])
    password_hash = generate_password_hash("replacement123")
    admin = AuthService(repo).upsert_admin("operator", password_hash)
    assert repo.get_by_username("OPERATOR") is admin
    assert admin.is_admin is True
    assert admin.password_hash == password_hash
    assert repo.commit_count == 1


def test_upsert_admin_resets_an_existing_admins_password() -> None:
    """Replace an existing admin's hash."""
    user = User(id=7, username="Operator", password_hash="old", is_admin=True)
    repo = FakeUserRepository([user])
    admin = AuthService(repo).upsert_admin("operator", "scrypt:new")
    assert admin is user
    assert admin.password_hash == "scrypt:new"
    assert repo.commit_count == 1


def test_upsert_admin_never_promotes_a_player() -> None:
    """Refuse a name a player registered, leaving the account untouched."""
    user = User(id=7, username="Operator", password_hash="old", is_admin=False)
    repo = FakeUserRepository([user])
    with pytest.raises(AdminProvisioningError, match="belongs to a player"):
        AuthService(repo).upsert_admin("operator", "scrypt:new")
    assert user.is_admin is False
    assert user.password_hash == "old"
    assert repo.commit_count == 0


@pytest.mark.parametrize(
    ("username", "password_hash", "message"),
    [
        ("invalid.name", "scrypt:dummy", "Username must be"),
        ("Valid_Name", "plaintext", "Werkzeug password hash"),
    ],
)
def test_upsert_admin_rejects_invalid_input(
    username: str, password_hash: str, message: str
) -> None:
    """Reject malformed inputs before writing to the repository."""
    repo = Mock(spec=FakeUserRepository)
    with pytest.raises(ValueError, match=message):
        AuthService(repo).upsert_admin(username, password_hash)
    assert not repo.mock_calls


def test_upsert_admin_refuses_a_name_registered_concurrently() -> None:
    """Refuse when a player claims the name between lookup and insert."""
    repo = Mock(spec=FakeUserRepository)
    repo.get_by_username.return_value = None
    repo.add.side_effect = DuplicateUsernameError("duplicate")
    with pytest.raises(AdminProvisioningError, match="belongs to a player"):
        AuthService(repo).upsert_admin("operator", "scrypt:fake")
    repo.commit.assert_not_called()


@pytest.mark.parametrize("existing", [False, True])
def test_create_admin_main_saves_account(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    existing: bool,
) -> None:
    """Read a hash from stdin and create the admin or reset its password."""
    initial = User(username="operator", password_hash="old", is_admin=True)
    repo = FakeUserRepository([initial] if existing else [])
    database = Mock()
    monkeypatch.setattr(create_admin, "db", database)
    monkeypatch.setattr(
        create_admin, "build_auth_service", lambda: AuthService(repo)
    )
    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/test")
    password_hash = generate_password_hash("test-password", method="pbkdf2")
    monkeypatch.setattr(
        create_admin.sys, "stdin", io.StringIO(password_hash + "\n")
    )

    assert create_admin.main(["operator"]) == 0
    user = repo.get_by_username("operator")
    assert user is not None and user.is_admin
    assert user.password_hash == password_hash
    if existing:
        assert user is initial
    database.init.assert_called_once_with("postgresql://test.invalid/test")
    database.remove.assert_called_once_with()
    captured = capsys.readouterr()
    assert password_hash not in captured.out + captured.err


def test_create_admin_main_rejects_plaintext(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject plaintext read from stdin and keep it out of CLI output."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/test")
    monkeypatch.setattr(create_admin, "db", Mock())
    repo = Mock(spec=FakeUserRepository)
    monkeypatch.setattr(
        create_admin, "build_auth_service", lambda: AuthService(repo)
    )
    monkeypatch.setattr(
        create_admin.sys, "stdin", io.StringIO("secret-plaintext")
    )
    assert create_admin.main(["operator"]) == 2
    captured = capsys.readouterr()
    assert "Werkzeug password hash" in captured.err
    assert "secret-plaintext" not in captured.out + captured.err
    assert not repo.mock_calls


def test_create_admin_main_hides_db_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Hide database exception details that might include the password hash."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/test")
    database = Mock()
    monkeypatch.setattr(create_admin, "db", database)
    service = Mock(spec=AuthService)
    service.upsert_admin.side_effect = SQLAlchemyError("scrypt:dummy")
    monkeypatch.setattr(create_admin, "build_auth_service", lambda: service)
    monkeypatch.setattr(create_admin.sys, "stdin", io.StringIO("scrypt:dummy"))
    assert create_admin.main(["operator"]) == 1
    captured = capsys.readouterr()
    assert "Could not save the administrator." in captured.err
    assert "scrypt:dummy" not in captured.out + captured.err
    database.remove.assert_called_once_with()
