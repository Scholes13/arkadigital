from __future__ import annotations

from pathlib import Path
import tomllib


def _normalize_requirement_name(requirement: str) -> str:
    base = requirement.strip().split(";", 1)[0].strip()
    for marker in ("==", ">=", "<=", "~=", "!=", ">", "<"):
        if marker in base:
            base = base.split(marker, 1)[0].strip()
            break
    if "[" in base:
        base = base.split("[", 1)[0].strip()
    return base.lower().replace("_", "-")


def test_backend_requirements_cover_pyproject_runtime_dependencies():
    repo_root = Path(__file__).resolve().parents[2]
    pyproject_path = repo_root / "apps" / "api" / "pyproject.toml"
    requirements_path = repo_root / "apps" / "api" / "requirements.txt"

    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    pyproject_dependencies = {
        _normalize_requirement_name(requirement)
        for requirement in pyproject["project"]["dependencies"]
    }
    requirements_dependencies = {
        _normalize_requirement_name(line)
        for line in requirements_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }

    missing = sorted(pyproject_dependencies - requirements_dependencies)

    assert not missing, (
        "apps/api/requirements.txt is missing runtime dependencies declared in "
        f"apps/api/pyproject.toml: {missing}"
    )
