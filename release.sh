#!/usr/bin/env bash

set -euo pipefail

git checkout master
git pull
rm -rf build dist

if [[ -n "$(git status --porcelain)" ]]; then
    echo "The working tree must be clean before creating a release." >&2
    exit 1
fi

version="$(
    uv run python -c \
        "from pip_check_reqs import __version__; print(__version__)"
)"

if git rev-parse --verify --quiet "refs/tags/${version}" > /dev/null; then
    echo "The tag ${version} already exists." >&2
    exit 1
fi

uv build --no-sources
uvx twine@7.0.0 check --strict dist/*

pypi_token="${UV_PUBLISH_TOKEN:-}"
if [[ -z "$pypi_token" ]]; then
    read -r -s -p "PyPI API token: " pypi_token
    printf '\n' >&2
fi
if [[ -z "$pypi_token" ]]; then
    echo "A PyPI API token is required." >&2
    exit 1
fi
UV_PUBLISH_TOKEN="$pypi_token" uv publish --trusted-publishing never dist/*
git tag --annotate "${version}" --message "Release ${version}"
git push origin "${version}"
