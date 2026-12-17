"""Package metadata: the version, the label, and the LlamaHub table."""

from __future__ import annotations

from pathlib import Path

import tomllib
from llama_index.retrievers.relevan import INTEGRATION, __version__

PYPROJECT = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text("utf-8"))


def test_version_matches_pyproject() -> None:
    assert __version__ == PYPROJECT["project"]["version"]
    assert f"llama-index/{__version__}" == INTEGRATION


def test_llamahub_metadata() -> None:
    llamahub = PYPROJECT["tool"]["llamahub"]
    assert llamahub["import_path"] == "llama_index.retrievers.relevan"
    assert set(llamahub["class_authors"]) == {
        "RelevanRetriever",
        "RelevanToolSpec",
        "RelevanFeedbackHandler",
    }
