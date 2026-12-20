"""Image normalization and the mutation predicate behind viewport feedback."""

import pytest

from freecad_ai.tools.registry import is_mutating_tool
from freecad_ai.utils.viewport import to_content_block


def test_to_content_block_accepts_mcp_spelling():
    block = to_content_block({"mimeType": "image/png", "data": "abc"})
    assert block == {"type": "image", "media_type": "image/png", "data": "abc"}


def test_to_content_block_accepts_conversation_spelling():
    block = to_content_block({"media_type": "image/jpeg", "data": "xyz"})
    assert block["media_type"] == "image/jpeg"
    assert block["data"] == "xyz"


def test_to_content_block_rejects_malformed_image():
    with pytest.raises(ValueError):
        to_content_block({"data": "abc"})
    with pytest.raises(ValueError):
        to_content_block({"mimeType": "image/png"})


@pytest.mark.parametrize("category", ["modeling", "file"])
def test_modeling_and_file_tools_mutate(category):
    assert is_mutating_tool("anything", category)


@pytest.mark.parametrize(
    "name", ["execute_code", "execute_code_headless", "run_macro", "undo", "redo"]
)
def test_general_coded_tools_mutate(name):
    assert is_mutating_tool(name, "general")


@pytest.mark.parametrize("name", ["capture_viewport", "measure", "get_document_state"])
def test_view_and_query_tools_do_not_mutate(name):
    assert not is_mutating_tool(name, "view")
    assert not is_mutating_tool(name, "query")
