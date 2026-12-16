"""Test file system capabilities that vary by environment."""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable
from packaging.utils import canonicalize_name

from pip_check_reqs import common

from .conftest import write_dist_info

# The file system is case-insensitive when this file is found under another
# spelling of its name, as it is on macOS and Windows by default.
_CASE_INSENSITIVE_FILESYSTEM = (
    Path(__file__).with_name(name=Path(__file__).name.upper()).exists()
)


def test_pyfiles_unreadable_directory(*, tmp_path: Path) -> None:
    """A directory which cannot be read raises an error.

    Skipping it silently would hide any missing requirement which only its
    files import.
    """
    unreadable = tmp_path / "unreadable"
    unreadable.mkdir()
    (unreadable / "spam.py").touch()
    unreadable.chmod(mode=0)
    try:
        # File mode bits do not restrict reading a directory on Windows, and
        # the superuser can read a directory regardless of its mode.
        # Coverage is measured on Windows too, so the lines only one of
        # these platforms runs are excluded from it.
        if os.access(path=unreadable, mode=os.R_OK):
            pytest.skip(  # pragma: no cover
                reason="This user can read a directory with mode 0",
            )
        with pytest.raises(  # pragma: no cover
            expected_exception=PermissionError,
        ):
            list(common.pyfiles(root=tmp_path, use_gitignore=False))
    finally:
        unreadable.chmod(mode=0o755)


@pytest.mark.skipif(
    condition=platform.system() != "Windows",
    reason="Only Windows has drives, which is what this test is about",
)
def test_ignorer_other_drive() -> None:  # pragma: no cover
    """A candidate on another drive than the working directory is handled.

    Making such a path relative to the working directory is impossible, and
    that used to raise an error.
    """
    working_directory_drive = Path.cwd().drive
    other_drive = "Y:" if working_directory_drive.upper() == "Z:" else "Z:"
    ignorer = common.file_ignorer(ignore_cfg=["eggs"])

    assert not ignorer(Path(rf"{other_drive}\eggs\spam.py"))


@pytest.mark.skipif(
    condition=not _CASE_INSENSITIVE_FILESYSTEM,
    reason="Only a case-insensitive file system has two spellings of a path",
)
def test_used_packages_other_case_path(  # pragma: no cover
    *,
    tmp_path: Path,
    add_site_directory: Callable[[Path], None],
) -> None:
    """A module imported under another spelling of its path is attributed.

    On a case-insensitive file system, which macOS and Windows have by
    default, a directory on ``sys.path`` may be spelled with different case
    to how it is on disk. The module is then found at a path which differs
    by case from the one on disk, and it used to be taken for a standard
    library or local module because the installed file was recorded with
    the other spelling.
    """
    distribution_name = "case-package-12345"
    module_name = "case_package_12345"
    site_packages = tmp_path / "site-packages"
    write_dist_info(
        site_packages=site_packages,
        distribution_name=distribution_name,
        direct_url=None,
        requires=(),
    )
    module_file = site_packages / f"{module_name}.py"
    module_file.touch()
    record = site_packages / f"{module_name}-1.0.dist-info" / "RECORD"
    with record.open("a", encoding="utf-8") as record_file:
        record_file.write(f"{module_file.name},,\n")

    other_spelling = site_packages.with_name(name=site_packages.name.upper())

    source_file = tmp_path / "source.py"
    source_file.write_text(data=f"import {module_name}\n", encoding="utf-8")

    add_site_directory(other_spelling)
    common.get_packages_info.cache_clear()
    try:
        imported = common.find_imported_modules(
            paths=[source_file],
            ignore_files_function=common.file_ignorer(ignore_cfg=[]),
            ignore_modules_function=common.ignorer(ignore_cfg=[]),
            use_gitignore=False,
        )
        used = common.used_packages(
            used_modules=imported.found,
            paths=[source_file],
        )
    finally:
        common.get_packages_info.cache_clear()

    assert module_name in imported.found
    uses = used[canonicalize_name(name=distribution_name)]
    assert [info.modname for info in uses] == [module_name]
