"""Offline unit and widget integration tests for local Ollama right-click actions."""
from __future__ import annotations

import base64
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QTextCursor
from PySide6.QtWidgets import QApplication, QMenu, QTextEdit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TIMESPACE_NO_STARTUP_SYNC", "1")

import src.storage as storage_mod
from src.gui import ScratchpadEditor, TimerRendezVousWidget
from src.ollama_service import (
    ALL_OLLAMA_ACTIONS,
    DOCUMENT_MAX_CHARS,
    FINAL_TEXT_ONLY_SUFFIX,
    NO_SELECTION_ACTIONS,
    OLLAMA_ACTIONS_BY_ID,
    OLLAMA_MODEL,
    OLLAMA_NUM_CTX,
    SELECTION_ACTIONS,
    OllamaClient,
    OllamaClientError,
)
from src.ollama_ui import (
    EditorSnapshot,
    OllamaContextMenuController,
    OllamaPreviewDialog,
)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def isolated_storage(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Redirect all TimeSpace persistence away from live data/*.json into tmp_path."""
    data_dir = tmp_path / "data"
    reports_dir = tmp_path / "reports"
    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("TIMESPACE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("TIMESPACE_NO_STARTUP_SYNC", "1")

    monkeypatch.setattr(storage_mod, "DATA_DIR", str(data_dir))
    monkeypatch.setattr(storage_mod, "REPORTS_DIR", str(reports_dir))
    monkeypatch.setattr(storage_mod, "SETTINGS_FILE", str(data_dir / "settings.json"))
    monkeypatch.setattr(storage_mod, "REMINDERS_FILE", str(data_dir / "reminders.json"))
    monkeypatch.setattr(storage_mod, "HISTORY_FILE", str(data_dir / "history.json"))
    monkeypatch.setattr(storage_mod, "SCRATCHPAD_FILE", str(data_dir / "scratchpad.json"))
    monkeypatch.setattr(storage_mod, "HOTSTRINGS_FILE", str(data_dir / "hotstrings.json"))
    monkeypatch.setattr(storage_mod, "DEFAULT_AHK_SCRIPT_FILE", str(data_dir / "hotstrings.ahk"))
    return data_dir


def _wait_for_signal(signal, timeout_ms: int = 3000) -> Tuple[bool, Tuple[Any, ...]]:
    """Spin a local Qt event loop until *signal* fires or *timeout_ms* elapses."""
    loop = QEventLoop()
    captured: Dict[str, Any] = {"fired": False, "args": ()}

    def _on_fire(*args):
        captured["fired"] = True
        captured["args"] = args
        loop.quit()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    signal.connect(_on_fire)
    timer.start(timeout_ms)
    loop.exec()
    timer.stop()
    try:
        signal.disconnect(_on_fire)
    except (RuntimeError, TypeError):
        pass
    QApplication.processEvents()
    return bool(captured["fired"]), captured["args"]


def _get_ollama_submenu(menu: QMenu) -> QMenu:
    for action in menu.actions():
        sub = action.menu()
        if sub is not None and "Ollama" in action.text():
            return sub
    raise AssertionError("Ollama submenu was not found in context menu")


def _select_span(editor: QTextEdit, start: int, end: int) -> None:
    cursor = editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def _clear_clipboard() -> None:
    clipboard = QGuiApplication.clipboard()
    assert clipboard is not None
    clipboard.clear()
    QApplication.processEvents()


def test_action_registry_prompts_and_counts() -> None:
    assert len(SELECTION_ACTIONS) == 6
    assert len(NO_SELECTION_ACTIONS) == 5
    assert len(ALL_OLLAMA_ACTIONS) == 11
    for action in ALL_OLLAMA_ACTIONS:
        assert action.system_prompt.endswith(FINAL_TEXT_ONLY_SUFFIX), action.id


def test_submenu_switching_selection_document_and_clipboard(qapp: QApplication) -> None:
    editor = ScratchpadEditor()
    editor.setPlainText("Line one\nLine two with Ticket #402")
    controller = OllamaContextMenuController(
        editor=editor,
        client=OllamaClient(transport=lambda *_args: {"message": {"content": "ok"}}),
        menu_builder=editor.build_base_context_menu,
    )

    try:
        # 1. With selection -> 6 selection actions only, plus standard menu & Schedule item
        _select_span(editor, 0, 8)
        menu_sel = controller.build_context_menu()
        top_texts = [a.text() for a in menu_sel.actions() if a.text()]
        assert any("Schedule Highlighted" in t for t in top_texts)
        assert any("Copy" in t for t in top_texts)
        ollama_sel = _get_ollama_submenu(menu_sel)
        sel_ids = [a.data() for a in ollama_sel.actions() if a.data()]
        assert sel_ids == [a.id for a in SELECTION_ACTIONS]

        # 2. Without selection & empty clipboard -> 3 document actions only
        cursor = editor.textCursor()
        cursor.clearSelection()
        editor.setTextCursor(cursor)
        _clear_clipboard()
        menu_doc = controller.build_context_menu()
        doc_ids = [a.data() for a in _get_ollama_submenu(menu_doc).actions() if a.data()]
        assert doc_ids == [a.id for a in NO_SELECTION_ACTIONS if a.scope == "document"]

        # 3. Without selection & clipboard text -> 3 document + clean_paste_clipboard
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("Rough copied email\n--\nSignature")
        QApplication.processEvents()
        menu_clip_text = controller.build_context_menu()
        clip_text_ids = [a.data() for a in _get_ollama_submenu(menu_clip_text).actions() if a.data()]
        assert "clean_paste_clipboard" in clip_text_ids
        assert "triage_clipboard_image" not in clip_text_ids

        # 4. Without selection & clipboard QImage -> 3 document + triage_clipboard_image
        img = QImage(8, 8, QImage.Format.Format_RGBA8888)
        img.fill(QColor(10, 120, 220))
        clipboard.clear()
        clipboard.setImage(img)
        QApplication.processEvents()
        if not clipboard.image().isNull():
            menu_clip_img = controller.build_context_menu()
            clip_img_ids = [a.data() for a in _get_ollama_submenu(menu_clip_img).actions() if a.data()]
            assert "triage_clipboard_image" in clip_img_ids
            assert "clean_paste_clipboard" not in clip_img_ids
        else:
            pytest.skip("Qt offscreen clipboard backend did not retain QImage")
    finally:
        _clear_clipboard()
        controller.shutdown()
        editor.deleteLater()


def test_native_api_chat_payload_normalization_and_cap(qapp: QApplication) -> None:
    calls: List[Tuple[str, Optional[Dict[str, Any]], float]] = []

    def fake_transport(url: str, payload: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
        calls.append((url, payload, timeout))
        return {"message": {"content": "Cleaned result"}}

    client = OllamaClient(transport=fake_transport)
    action_fix = OLLAMA_ACTIONS_BY_ID["fix_grammar"]
    result = client.run_action(action_fix, text="First line\u2029Second line\r\nThird line")
    assert result == "Cleaned result"

    url, payload, _timeout = calls[-1]
    assert url.endswith("/api/chat")
    assert "/v1/chat/completions" not in url
    assert payload is not None
    assert payload["model"] == OLLAMA_MODEL == "qwen3.5:4b"
    assert payload["think"] is False
    assert payload["stream"] is False
    assert payload["options"] == {"num_ctx": OLLAMA_NUM_CTX, "temperature": action_fix.temperature}
    assert payload["options"]["num_ctx"] == 16384
    assert payload["messages"][0] == {"role": "system", "content": action_fix.system_prompt}
    assert payload["messages"][1]["role"] == "user"
    assert "\u2029" not in payload["messages"][1]["content"]
    assert payload["messages"][1]["content"] == "First line\nSecond line\nThird line"
    assert "images" not in payload["messages"][1]

    # Document scope caps at 24,000 chars
    action_sum = OLLAMA_ACTIONS_BY_ID["summarize_scratchpad"]
    long_doc = "A" * (DOCUMENT_MAX_CHARS + 5000)
    client.run_action(action_sum, text=long_doc)
    _url2, payload2, _timeout2 = calls[-1]
    assert payload2 is not None
    assert len(payload2["messages"][1]["content"]) == DOCUMENT_MAX_CHARS
    assert payload2["options"]["num_ctx"] == 16384


def test_clipboard_screenshot_triage_encodes_png_base64(qapp: QApplication) -> None:
    clipboard = QGuiApplication.clipboard()
    assert clipboard is not None
    img = QImage(10, 10, QImage.Format.Format_RGBA8888)
    img.fill(QColor(220, 40, 80))
    clipboard.clear()
    clipboard.setImage(img)
    QApplication.processEvents()
    if clipboard.image().isNull():
        pytest.skip("Qt offscreen clipboard backend did not retain QImage")

    captured: List[Dict[str, Any]] = []

    def fake_transport(url: str, payload: Optional[Dict[str, Any]], timeout: float) -> Dict[str, Any]:
        assert url.endswith("/api/chat")
        assert payload is not None
        captured.append(payload)
        return {"message": {"content": "Dialog shows timeout error."}}

    preview_calls: List[Tuple[str, str]] = []
    editor = QTextEdit()
    controller = OllamaContextMenuController(
        editor=editor,
        client=OllamaClient(transport=fake_transport),
        preview_handler=lambda act, res, _snap, _notice: (preview_calls.append((act.id, res)) or None),
    )

    try:
        req_id = controller.trigger_action(OLLAMA_ACTIONS_BY_ID["triage_clipboard_image"])
        assert req_id is not None
        fired, args = _wait_for_signal(controller.actionCompleted)
        assert fired is True
        assert args == ("triage_clipboard_image", "cancelled")
        assert len(captured) == 1
        images = captured[0]["messages"][1].get("images")
        assert isinstance(images, list) and len(images) == 1
        raw_png = base64.b64decode(images[0])
        assert raw_png.startswith(b"\x89PNG\r\n\x1a\n")
        assert preview_calls == [("triage_clipboard_image", "Dialog shows timeout error.")]
    finally:
        _clear_clipboard()
        controller.shutdown()
        editor.deleteLater()


def test_replace_insert_below_and_insert_at_cursor_single_undo(qapp: QApplication) -> None:
    def fake_transport(_url: str, payload: Optional[Dict[str, Any]], _timeout: float) -> Dict[str, Any]:
        assert payload is not None
        prompt = payload["messages"][0]["content"]
        if "copy editor" in prompt:
            return {"message": {"content": "Fixed sentence."}}
        if "3 to 5 concise bullet" in prompt:
            return {"message": {"content": "- Bullet one\n- Bullet two"}}
        return {"message": {"content": "Cleaned clipboard text"}}

    editor = QTextEdit()
    controller = OllamaContextMenuController(
        editor=editor,
        client=OllamaClient(transport=fake_transport),
    )

    try:
        # 1. Replace selection + single Ctrl+Z
        original_doc = "Header\nrough sentnce\nFooter"
        editor.setPlainText(original_doc)
        _select_span(editor, 7, 20)
        assert controller.trigger_action(OLLAMA_ACTIONS_BY_ID["fix_grammar"]) is not None
        fired, args = _wait_for_signal(controller.actionCompleted)
        assert fired and args == ("fix_grammar", "replace")
        assert editor.toPlainText() == "Header\nFixed sentence.\nFooter"
        editor.undo()
        assert editor.toPlainText() == original_doc

        # 2. Insert below + single Ctrl+Z
        editor.setPlainText("First line\nSecond line")
        _select_span(editor, 0, 10)
        assert controller.trigger_action(OLLAMA_ACTIONS_BY_ID["summarize_bullets"]) is not None
        fired, args = _wait_for_signal(controller.actionCompleted)
        assert fired and args == ("summarize_bullets", "insert_below")
        assert editor.toPlainText() == "First line\n- Bullet one\n- Bullet two\nSecond line"
        editor.undo()
        assert editor.toPlainText() == "First line\nSecond line"

        # 3. Insert at cursor (clipboard text) + single Ctrl+Z
        clipboard = QGuiApplication.clipboard()
        clipboard.setText("Dirty\n-- sig")
        editor.setPlainText("Before After")
        cursor = editor.textCursor()
        cursor.setPosition(7)
        editor.setTextCursor(cursor)
        assert controller.trigger_action(OLLAMA_ACTIONS_BY_ID["clean_paste_clipboard"]) is not None
        fired, args = _wait_for_signal(controller.actionCompleted)
        assert fired and args == ("clean_paste_clipboard", "insert_at_cursor")
        assert editor.toPlainText() == "Before Cleaned clipboard textAfter"
        editor.undo()
        assert editor.toPlainText() == "Before After"
    finally:
        _clear_clipboard()
        controller.shutdown()
        editor.deleteLater()


def test_stale_selection_falls_back_to_preview_without_corruption(qapp: QApplication) -> None:
    gate = threading.Event()
    started = threading.Event()

    def delayed_transport(_url: str, _payload: Optional[Dict[str, Any]], _timeout: float) -> Dict[str, Any]:
        started.set()
        gate.wait(timeout=3.0)
        return {"message": {"content": "STALE_REPLACEMENT"}}

    preview_events: List[Tuple[str, str, EditorSnapshot, str]] = []

    def fake_preview(action, result_text, snapshot, notice):
        preview_events.append((action.id, result_text, snapshot, notice))
        return None  # user dismisses preview

    editor = QTextEdit()
    controller = OllamaContextMenuController(
        editor=editor,
        client=OllamaClient(transport=delayed_transport),
        preview_handler=fake_preview,
    )

    try:
        editor.setPlainText("Original note line")
        _select_span(editor, 0, 18)
        req_id = controller.trigger_action(OLLAMA_ACTIONS_BY_ID["fix_grammar"])
        assert req_id is not None
        assert started.wait(timeout=2.0)

        # Simulate user pressing Ctrl+T timestamp insertion mid-flight
        cursor = editor.textCursor()
        cursor.setPosition(0)
        cursor.insertText("[2026-12-20 12:00:00] ")
        expected_text = editor.toPlainText()

        gate.set()
        fired, args = _wait_for_signal(controller.actionCompleted)
        assert fired and args == ("fix_grammar", "cancelled")
        assert editor.toPlainText() == expected_text
        assert "STALE_REPLACEMENT" not in editor.toPlainText()
        assert len(preview_events) == 1
        assert "changed" in preview_events[0][3].lower()
    finally:
        gate.set()
        controller.shutdown()
        editor.deleteLater()


def test_offline_ollama_emits_clean_status_error(qapp: QApplication) -> None:
    def failing_transport(_url: str, _payload: Optional[Dict[str, Any]], _timeout: float) -> Dict[str, Any]:
        raise OllamaClientError("Connection refused")

    statuses: List[Tuple[str, str]] = []
    editor = QTextEdit()
    editor.setPlainText("Important untouched note")
    _select_span(editor, 0, 9)

    controller = OllamaContextMenuController(
        editor=editor,
        client=OllamaClient(transport=failing_transport),
        status_callback=lambda msg, lvl: statuses.append((msg, lvl)),
    )

    try:
        req_id = controller.trigger_action(OLLAMA_ACTIONS_BY_ID["fix_grammar"])
        assert req_id is not None
        fired, args = _wait_for_signal(controller.actionFailed)
        assert fired is True
        assert args[0] == "fix_grammar"
        assert "Connection refused" in args[1]
        assert editor.toPlainText() == "Important untouched note"
        assert any(lvl == "error" and "Connection refused" in msg for msg, lvl in statuses)
    finally:
        controller.shutdown()
        editor.deleteLater()


def test_preview_dialog_buttons_and_editability(qapp: QApplication) -> None:
    dlg = OllamaPreviewDialog(
        action_label="Extract Timer / RDV Reminder",
        result_text="Title: Follow-up\nDate/Time: Missing",
        can_replace=True,
        can_insert=True,
        notice="Review before applying.",
    )
    try:
        assert not dlg.btn_replace.isHidden()
        assert not dlg.btn_insert.isHidden()
        assert not dlg.lbl_notice.isHidden()
        dlg.output_edit.setPlainText("Edited output")
        assert dlg.result_text() == "Edited output"
    finally:
        dlg.deleteLater()


def test_standalone_timer_rendez_vous_widget_attaches_controllers(
    qapp: QApplication,
    isolated_storage,
) -> None:
    widget = TimerRendezVousWidget()
    try:
        for attr in ("upper_scratchpad_pane", "lower_scratchpad_pane", "go_scratchpad_pane"):
            pane = getattr(widget, attr)
            assert isinstance(pane.ollama_controller, OllamaContextMenuController)
            assert pane.editor.contextMenuPolicy().name == "CustomContextMenu"
            menu = pane.ollama_controller.build_context_menu()
            assert any("Schedule Highlighted" in a.text() for a in menu.actions() if a.text())
            assert _get_ollama_submenu(menu) is not None

        # Verify Ctrl+T timestamp helper still works cleanly
        lower = widget.lower_scratchpad_pane
        lower.editor.clear()
        lower.insert_timestamp()
        assert lower.editor.toPlainText().startswith("[20")
        assert "] " in lower.editor.toPlainText()
    finally:
        widget.stop_aurora_backdrop()
        widget.shutdown_ollama()
        if hasattr(widget, "_refresh_timer"):
            widget._refresh_timer.stop()
        if hasattr(widget, "_scratchpad_save_timer"):
            widget._scratchpad_save_timer.stop()
        if hasattr(widget, "scheduler"):
            widget.scheduler._running = False
        if hasattr(widget, "tab_go"):
            widget.tab_go.stop_process()
        if hasattr(widget, "hud") and widget.hud is not None:
            widget.hud.close()
        widget.close()
        widget.deleteLater()
        QApplication.processEvents()
