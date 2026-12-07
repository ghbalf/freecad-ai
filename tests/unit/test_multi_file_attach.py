"""Several files attach in one drop/paste/pick (#multi-file).

The drop and paste handlers used to stop at the first URL, so a multi-file
drop attached only that file. Every path must now be routed independently:
images as vision blocks, text as document chips, binaries through the
file_attach hook.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

try:
    import PySide6  # noqa: F401
except ImportError:
    try:
        import PySide2  # noqa: F401
    except ImportError:
        pytest.skip("PySide6/PySide2 not available", allow_module_level=True)

from freecad_ai.ui import chat_widget as cw  # noqa: E402

W = cw.ChatDockWidget


def _fake_url(path):
    return SimpleNamespace(toLocalFile=lambda: path)


def _fake_mime(paths, *, has_image=False):
    return SimpleNamespace(
        hasImage=lambda: has_image,
        hasUrls=lambda: bool(paths),
        urls=lambda: [_fake_url(p) for p in paths],
    )


def _fake_event(paths, *, has_image=False):
    return SimpleNamespace(
        mimeData=lambda: _fake_mime(paths, has_image=has_image),
        acceptProposedAction=MagicMock(),
    )


def _fake_dock(*, images_enabled=True):
    dock = SimpleNamespace(
        input_edit=SimpleNamespace(
            _images_enabled=images_enabled,
            _process_image_file=MagicMock(),
        ),
        _attachment_strip=SimpleNamespace(add_document=MagicMock()),
        _process_file_with_hook=MagicMock(),
        _append_html=MagicMock(),
        _IMAGE_EXTENSIONS=W._IMAGE_EXTENSIONS,
    )
    # Real text/binary detection, mocked attach side effects.
    dock._read_text_file = lambda path: W._read_text_file(dock, path)
    return dock


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return str(p)


class TestAttachMediaRoutesEveryPath:
    def test_mixed_files_all_attach(self, tmp_path):
        dock = _fake_dock()
        img1 = _write(tmp_path, "a.png", b"\x89PNG\r\n\x1a\n")
        img2 = _write(tmp_path, "b.jpg", b"\xff\xd8\xff")
        txt1 = _write(tmp_path, "c.txt", "hello")
        txt2 = _write(tmp_path, "d.py", "print('x')")
        binary = _write(tmp_path, "e.bin", b"\x00\x01\x02")

        W._attach_media(dock, [img1, img2, txt1, txt2, binary])

        assert [c.args[0] for c in dock.input_edit._process_image_file.call_args_list] == [img1, img2]
        names = [c.args[0] for c in dock._attachment_strip.add_document.call_args_list]
        assert names == ["c.txt", "d.py"]
        dock._process_file_with_hook.assert_called_once()
        assert dock._process_file_with_hook.call_args.args[0] == binary

    def test_images_blocked_still_attach_documents(self, tmp_path):
        dock = _fake_dock(images_enabled=False)
        img = _write(tmp_path, "a.png", b"\x89PNG")
        txt = _write(tmp_path, "c.txt", "hello")

        W._attach_media(dock, [img, txt])

        dock.input_edit._process_image_file.assert_not_called()
        dock._attachment_strip.add_document.assert_called_once()
        # One message for the blocked image, not one per file.
        dock._append_html.assert_called_once()

    def test_empty_and_missing_paths_are_skipped(self, tmp_path):
        dock = _fake_dock()
        txt = _write(tmp_path, "c.txt", "hello")

        W._attach_media(dock, ["", None, txt])

        dock.input_edit._process_image_file.assert_not_called()
        dock._attachment_strip.add_document.assert_called_once()


class TestDropHandlersForwardEveryUrl:
    def test_dock_drop_routes_all_urls(self):
        dock = SimpleNamespace(
            input_edit=SimpleNamespace(_images_enabled=True),
            _attach_media=MagicMock(),
        )
        event = _fake_event(["/a.png", "/b.txt", "/c.step"])

        W.dropEvent(dock, event)

        dock._attach_media.assert_called_once_with(["/a.png", "/b.txt", "/c.step"])
        event.acceptProposedAction.assert_called_once()

    def test_text_edit_drop_routes_all_urls(self):
        chat_dock = SimpleNamespace(_attach_media=MagicMock())
        fake = SimpleNamespace(_images_enabled=True, _chat_dock=lambda: chat_dock)
        event = _fake_event(["/a.png", "/b.txt"])

        cw._ImageAwareTextEdit.dropEvent(fake, event)

        chat_dock._attach_media.assert_called_once_with(["/a.png", "/b.txt"])
        event.acceptProposedAction.assert_called_once()

    def test_text_edit_paste_routes_all_urls(self):
        chat_dock = SimpleNamespace(_attach_media=MagicMock())
        fake = SimpleNamespace(_images_enabled=True, _chat_dock=lambda: chat_dock)

        cw._ImageAwareTextEdit.insertFromMimeData(
            fake, _fake_mime(["/a.png", "/b.txt"]))

        chat_dock._attach_media.assert_called_once_with(["/a.png", "/b.txt"])
