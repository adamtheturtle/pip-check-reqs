"""Fixtures shared between test modules."""

from __future__ import annotations

import json
import os
import site
import sys
import textwrap
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from pip_check_reqs import common, requirements

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator

# On Python 3.10, pip reads the environment through ``pkg_resources``, whose
# working set is a snapshot taken when it was first imported. A distribution
# which a test installs is added to ``sys.path`` after that, so pip does not
# see it. Ask pip for the ``importlib.metadata`` backend, which reads
# ``sys.path`` as it is when it is asked. Python 3.14 uses that backend
# already, and pip removes the other one in version 26.3.
os.environ["_PIP_USE_IMPORTLIB_METADATA"] = "1"


@contextmanager
def working_directory(*, path: Path) -> Generator[None, None, None]:
    """Run a path-dependent test from its temporary project directory."""
    previous = Path.cwd()
    os.chdir(path=path)
    try:
        yield
    finally:
        os.chdir(path=previous)


@pytest.fixture(name="add_site_directory")
def fixture_add_site_directory() -> Iterator[Callable[[Path], None]]:
    """Register temporary installations using Python's site directory API."""
    original = sys.path.copy()

    def register(directory: Path, /) -> None:
        """Make a test install and its import hooks visible."""
        site.addsitedir(sitedir=str(directory))

    try:
        yield register
    finally:
        sys.path[:] = original


@dataclass(frozen=True, kw_only=True)
class EditableInstall:
    """A distribution installed in editable mode."""

    distribution_name: str
    module_name: str
    source_directory: Path
    """The directory of the project, which the modules are imported from."""


def write_dist_info(
    *,
    site_packages: Path,
    distribution_name: str,
    direct_url: dict[str, object] | None,
    requires: Iterable[str],
) -> None:
    """Write the ``.dist-info`` directory of an installed distribution.

    ``requires`` gives the dependencies as ``Requires-Dist`` lines.
    """
    # A ``.dist-info`` directory is named after the normalized distribution
    # name, in which a hyphen is written as an underscore.
    normalized_name = distribution_name.replace("-", "_")
    dist_info = site_packages / f"{normalized_name}-1.0.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "INSTALLER").write_text(data="pip\n", encoding="utf-8")
    requires_dist = "".join(
        f"Requires-Dist: {requirement}\n" for requirement in requires
    )
    (dist_info / "METADATA").write_text(
        data=textwrap.dedent(
            text=f"""\
            Metadata-Version: 2.1
            Name: {distribution_name}
            Version: 1.0
            """,
        )
        + requires_dist,
        encoding="utf-8",
    )
    # An editable install records the import hook which pip installed, and
    # not the modules of the distribution.
    (dist_info / "RECORD").write_text(
        data=f"{dist_info.name}/METADATA,,\n",
        encoding="utf-8",
    )
    if direct_url is not None:
        (dist_info / "direct_url.json").write_text(
            data=json.dumps(obj=direct_url),
            encoding="utf-8",
        )


@pytest.fixture
def editable_install(
    *,
    tmp_path: Path,
    add_site_directory: Callable[[Path], None],
) -> Iterator[EditableInstall]:
    """Install a distribution in editable mode, as ``pip install -e`` does.

    An editable install imports its modules from the project directory, which
    is on ``sys.path``, rather than from a copy in ``site-packages``. The
    ``.dist-info`` directory of the install records the project directory in
    ``direct_url.json``, as described by PEP 610.
    """
    distribution_name = "editable-package-12345"
    module_name = "editable_package_12345"

    source_directory = tmp_path / "editable-project"
    package_directory = source_directory / module_name
    package_directory.mkdir(parents=True)
    (package_directory / "__init__.py").touch()
    # pip only accepts a directory as a requirement when it is a project, so
    # the directory must have a ``pyproject.toml`` to be written in a
    # requirements file.
    (source_directory / "pyproject.toml").write_text(
        data=textwrap.dedent(
            text=f"""\
            [project]
            name = "{distribution_name}"
            version = "1.0"
            """,
        ),
        encoding="utf-8",
    )

    site_packages = tmp_path / "editable-site-packages"
    write_dist_info(
        site_packages=site_packages,
        distribution_name=distribution_name,
        direct_url={
            "url": source_directory.as_uri(),
            "dir_info": {"editable": True},
        },
        requires=(),
    )

    add_site_directory(source_directory)
    add_site_directory(site_packages)

    common.get_packages_info.cache_clear()
    common.editable_source_directories.cache_clear()
    requirements.direct_url_distribution_names.cache_clear()

    yield EditableInstall(
        distribution_name=distribution_name,
        module_name=module_name,
        source_directory=source_directory,
    )

    # The distribution goes away with the temporary directory, so the caches
    # must not describe it for the tests which follow.
    common.get_packages_info.cache_clear()
    common.editable_source_directories.cache_clear()
    requirements.direct_url_distribution_names.cache_clear()


@dataclass(frozen=True, kw_only=True)
class NestedInstall:
    """A distribution installed under the working directory."""

    distribution_name: str
    module_name: str


@pytest.fixture
def nested_install(
    *,
    tmp_path: Path,
    add_site_directory: Callable[[Path], None],
) -> Iterator[NestedInstall]:
    """Install a distribution in an environment inside the working directory.

    A virtual environment is often created inside the project directory, as
    ``python -m venv env`` or ``tox`` does, and the commands are run from the
    project directory. The files of an installed distribution used to be
    made relative to the working directory and then joined to the
    distribution location again, which doubled the path to the environment,
    so no import was attributed to a distribution installed there.
    """
    distribution_name = "nested-package-12345"
    module_name = "nested_package_12345"

    site_packages = tmp_path / "env" / "lib" / "site-packages"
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

    add_site_directory(site_packages)
    common.get_packages_info.cache_clear()

    yield NestedInstall(
        distribution_name=distribution_name,
        module_name=module_name,
    )

    common.get_packages_info.cache_clear()


@dataclass(frozen=True, kw_only=True)
class DependencyChain:
    """Installed distributions which depend on one another.

    The source imports ``top``, which requires ``middle``, which requires
    the ``fast`` extra of ``bottom`` and a distribution which is not
    installed. ``bottom`` requires ``top`` in turn, so the chain has a cycle.
    """

    top: str
    top_module: str
    middle: str
    bottom: str
    fast: str
    """A dependency of the ``fast`` extra of ``bottom``."""
    uninstalled: str
    """A dependency of ``middle`` which is not installed."""
    unasked_extra: str
    """A dependency of an extra of ``top`` which nothing asks for."""
    incompatible: str
    """A dependency of ``top`` whose environment marker does not hold."""


@pytest.fixture
def dependency_chain(
    *,
    tmp_path: Path,
    add_site_directory: Callable[[Path], None],
) -> Iterator[DependencyChain]:
    """Install distributions which depend on one another."""
    chain = DependencyChain(
        top="top-package-12345",
        top_module="top_package_12345",
        middle="middle-package-12345",
        bottom="bottom-package-12345",
        fast="fast-package-12345",
        uninstalled="uninstalled-package-12345",
        unasked_extra="unasked-extra-package-12345",
        incompatible="incompatible-package-12345",
    )
    site_packages = tmp_path / "chain-site-packages"

    requires = {
        chain.top: [
            chain.middle,
            f'{chain.unasked_extra}; extra == "socks"',
            f'{chain.incompatible}; python_version < "3"',
        ],
        chain.middle: [f"{chain.bottom}[fast]", chain.uninstalled],
        chain.bottom: [f'{chain.fast}; extra == "fast"', chain.top],
        chain.fast: [],
        chain.unasked_extra: [],
        chain.incompatible: [],
    }
    for distribution_name, distribution_requires in requires.items():
        write_dist_info(
            site_packages=site_packages,
            distribution_name=distribution_name,
            direct_url=None,
            requires=distribution_requires,
        )

    # The source imports a module of ``top``, so the install must record
    # the module file for the import to be attributed to the distribution.
    module_directory = site_packages / chain.top_module
    module_directory.mkdir()
    (module_directory / "__init__.py").touch()
    record = site_packages / f"{chain.top_module}-1.0.dist-info" / "RECORD"
    with record.open("a", encoding="utf-8") as record_file:
        record_file.write(f"{chain.top_module}/__init__.py,,\n")

    add_site_directory(site_packages)
    common.get_packages_info.cache_clear()

    yield chain

    common.get_packages_info.cache_clear()
