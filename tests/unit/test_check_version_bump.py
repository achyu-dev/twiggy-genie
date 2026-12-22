import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "check_version_bump.py"
spec = importlib.util.spec_from_file_location("check_version_bump", SCRIPT)
assert spec is not None
assert spec.loader is not None
check_version_bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_version_bump)


def run(tmp_path: Path, base: str, head: str, locked: str | None) -> int:
    base_file = tmp_path / "base.toml"
    head_file = tmp_path / "head.toml"
    lock_file = tmp_path / "uv.lock"
    base_file.write_text(f'[project]\nversion = "{base}"\n')
    head_file.write_text(f'[project]\nversion = "{head}"\n')
    lock_file.write_text(f'[[package]]\nname = "twiggy-genie"\nversion = "{locked}"\n' if locked else "version = 1\n")
    result: int = check_version_bump.main(
        ["--base-pyproject", str(base_file), "--head-pyproject", str(head_file), "--head-lock", str(lock_file)]
    )
    return result


@pytest.mark.parametrize("head", ["1.2.4", "1.3.0", "2.0.0"])
def test_one_step_up_passes(tmp_path: Path, head: str) -> None:
    assert run(tmp_path, "1.2.3", head, head) == 0


@pytest.mark.parametrize("head", ["1.2.3", "1.2.2", "1.2.5", "1.3.1", "1.4.0", "3.0.0"])
def test_unchanged_lower_or_skipped_versions_fail(tmp_path: Path, head: str) -> None:
    assert run(tmp_path, "1.2.3", head, head) == 1


@pytest.mark.parametrize("locked", ["1.2.3", None])
def test_stale_or_missing_lock_entry_fails(tmp_path: Path, locked: str | None) -> None:
    assert run(tmp_path, "1.2.3", "1.3.0", locked) == 1


def test_malformed_version_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="MAJOR.MINOR.PATCH"):
        run(tmp_path, "1.2.3", "1.3", "1.3")
