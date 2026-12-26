"""Dark-mode PySide6 UI components for local Ollama right-click actions."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Sequence, Set, Tuple, Union

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QPoint, Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication, QImage, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.config import COLORS, DARK_QSS
from src.ollama_service import (
    NO_SELECTION_ACTIONS,
    OLLAMA_MODEL,
    SELECTION_ACTIONS,
    OllamaActionSpec,
    OllamaClient,
    OllamaClientError,
    normalize_qt_text,
)

EditorWidget = Union[QTextEdit, QPlainTextEdit]
PreviewHandler = Callable[[OllamaActionSpec, str, "EditorSnapshot", str], Optional[Tuple[str, str]]]


def qimage_to_png_base64(image: QImage) -> str:
    """Encode a non-null `QImage` as an ASCII base64 PNG string."""
    if image.isNull():
        raise ValueError("Cannot encode a null QImage")
    byte_array = QByteArray()
    buffer = QBuffer(byte_array)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
        raise ValueError("Failed to open QBuffer for PNG encoding")
    try:
        if not image.save(buffer, "PNG"):
            raise ValueError("QImage PNG encoding failed")
    finally:
        buffer.close()
    return base64.b64encode(bytes(byte_array)).decode("ascii")


@dataclass(frozen=True)
class EditorSnapshot:
    """Immutable snapshot of editor selection and cursor state before calling Ollama."""

    had_selection: bool
    sel_start: int
    sel_end: int
    original_text: str
    cursor_pos: int


class OllamaPreviewDialog(QDialog):
    """Dark-mode editable preview dialog for Ollama results and stale-selection fallbacks."""

    def __init__(
        self,
        action_label: str,
        result_text: str,
        can_replace: bool,
        can_insert: bool,
        notice: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.chosen_action: Optional[str] = None
        self.setWindowTitle(f"Ollama — {action_label}")
        self.setModal(True)
        self.resize(520, 340)
        self.setStyleSheet(DARK_QSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QLabel(f"🤖 {action_label}")
        header.setStyleSheet(f"color: {COLORS['accent_link']}; font-size: 13px; font-weight: bold;")
        layout.addWidget(header)

        self.lbl_notice = QLabel(notice)
        self.lbl_notice.setWordWrap(True)
        self.lbl_notice.setVisible(bool(notice))
        self.lbl_notice.setStyleSheet(
            f"background-color: {COLORS['surface_light']}; color: {COLORS['accent_warning']}; "
            f"border: 1px solid {COLORS['accent_warning']}; border-radius: 5px; padding: 6px 8px; font-size: 11px;"
        )
        layout.addWidget(self.lbl_notice)

        self.output_edit = QPlainTextEdit(self)
        self.output_edit.setPlainText(result_text)
        self.output_edit.setStyleSheet(
            f"background-color: {COLORS['surface']}; color: {COLORS['text']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 5px; "
            "font-family: 'Consolas', monospace; font-size: 12px;"
        )
        layout.addWidget(self.output_edit, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.btn_replace = QPushButton("Replace Selection")
        self.btn_replace.setObjectName("primaryBtn")
        self.btn_replace.setVisible(can_replace)
        self.btn_replace.setEnabled(can_replace)
        self.btn_replace.clicked.connect(self._on_replace)
        btn_row.addWidget(self.btn_replace)

        self.btn_insert = QPushButton("Insert")
        self.btn_insert.setObjectName("successBtn")
        self.btn_insert.setVisible(can_insert)
        self.btn_insert.setEnabled(can_insert)
        self.btn_insert.clicked.connect(self._on_insert)
        btn_row.addWidget(self.btn_insert)

        btn_row.addStretch()

        self.btn_copy = QPushButton("Copy")
        self.btn_copy.clicked.connect(self._on_copy)
        btn_row.addWidget(self.btn_copy)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        layout.addLayout(btn_row)

    def result_text(self) -> str:
        """Return the (possibly edited) text inside the preview dialog."""
        return self.output_edit.toPlainText()

    def _on_replace(self) -> None:
        self.chosen_action = "replace"
        self.accept()

    def _on_insert(self) -> None:
        self.chosen_action = "insert"
        self.accept()

    def _on_copy(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.output_edit.toPlainText())
        self.chosen_action = "copy"
        self.accept()


class OllamaActionWorker(QThread):
    """Background `QThread` worker invoking `OllamaClient.run_action` off the UI thread."""

    succeeded = Signal(int, str)
    failed = Signal(int, str)

    def __init__(
        self,
        request_id: int,
        client: OllamaClient,
        action: OllamaActionSpec,
        text: str = "",
        images: Optional[Sequence[str]] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.request_id = request_id
        self.client = client
        self.action = action
        self.text = text
        self.images = tuple(images) if images else None

    def run(self) -> None:
        try:
            result = self.client.run_action(self.action, text=self.text, images=self.images)
        except OllamaClientError as exc:
            self.failed.emit(self.request_id, str(exc))
            return
        except Exception as exc:
            self.failed.emit(self.request_id, f"Unexpected Ollama error: {exc}")
            return
        self.succeeded.emit(self.request_id, result)


class OllamaContextMenuController(QObject):
    """Attaches native local Ollama actions to a Qt text editor via `CustomContextMenu`."""

    statusChanged = Signal(str, str)
    actionCompleted = Signal(str, str)
    actionFailed = Signal(str, str)

    def __init__(
        self,
        editor: EditorWidget,
        client: Optional[OllamaClient] = None,
        status_callback: Optional[Callable[[str, str], None]] = None,
        menu_builder: Optional[Callable[[], QMenu]] = None,
        preview_handler: Optional[PreviewHandler] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent if parent is not None else editor)
        self.editor = editor
        self.client = client if client is not None else OllamaClient()
        self._status_callback = status_callback
        self._menu_builder = menu_builder
        self._preview_handler = preview_handler

        self._request_id: int = 0
        self._alive: bool = True
        self._pending: Dict[int, Tuple[OllamaActionSpec, EditorSnapshot]] = {}
        self._workers: Set[OllamaActionWorker] = set()

        self.editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.editor.customContextMenuRequested.connect(self._on_context_menu_requested)
        self.editor.destroyed.connect(self.shutdown)

    # ── Context Menu Construction ────────────────────────────────────────────

    def build_context_menu(self) -> QMenu:
        """Build the standard editor menu extended with the dynamic Ollama submenu."""
        if self._menu_builder is not None:
            menu = self._menu_builder()
        else:
            menu = self.editor.createStandardContextMenu()
        menu.setStyleSheet(DARK_QSS)
        menu.addSeparator()

        model_label = getattr(self.client, "model", OLLAMA_MODEL)
        ollama_menu = menu.addMenu(f"🤖 Ollama ({model_label})")
        ollama_menu.setStyleSheet(DARK_QSS)

        if self.editor.textCursor().hasSelection():
            for spec in SELECTION_ACTIONS:
                act = ollama_menu.addAction(spec.label)
                act.setData(spec.id)
                act.triggered.connect(lambda _checked=False, s=spec: self.trigger_action(s))
        else:
            clipboard = QGuiApplication.clipboard()
            has_clip_text = bool(clipboard and clipboard.text().strip())
            has_clip_image = bool(clipboard and not clipboard.image().isNull())

            for spec in NO_SELECTION_ACTIONS:
                if spec.scope == "clipboard_text" and not has_clip_text:
                    continue
                if spec.scope == "clipboard_image" and not has_clip_image:
                    continue
                act = ollama_menu.addAction(spec.label)
                act.setData(spec.id)
                act.triggered.connect(lambda _checked=False, s=spec: self.trigger_action(s))

        return menu

    def _on_context_menu_requested(self, pos: QPoint) -> None:
        if not self._alive:
            return
        menu = self.build_context_menu()
        menu.exec(self.editor.viewport().mapToGlobal(pos))

    # ── Snapshot & Action Execution ──────────────────────────────────────────

    def _capture_snapshot(self) -> EditorSnapshot:
        cursor = self.editor.textCursor()
        had_selection = cursor.hasSelection()
        sel_start = cursor.selectionStart() if had_selection else cursor.position()
        sel_end = cursor.selectionEnd() if had_selection else cursor.position()
        original_text = normalize_qt_text(cursor.selectedText()) if had_selection else ""
        return EditorSnapshot(
            had_selection=had_selection,
            sel_start=sel_start,
            sel_end=sel_end,
            original_text=original_text,
            cursor_pos=cursor.position(),
        )

    def _emit_status(self, message: str, level: str) -> None:
        self.statusChanged.emit(message, level)
        if self._status_callback is not None:
            self._status_callback(message, level)

    def trigger_action(self, action: OllamaActionSpec) -> Optional[int]:
        """Snapshot the editor and dispatch *action* to a background `OllamaActionWorker`."""
        if not self._alive:
            return None

        snapshot = self._capture_snapshot()
        payload_text = ""
        payload_images: Optional[Sequence[str]] = None

        if action.scope == "selection":
            if not snapshot.had_selection or not snapshot.original_text.strip():
                self._emit_status("Ollama: select text first.", "warning")
                return None
            payload_text = snapshot.original_text
        elif action.scope == "document":
            payload_text = normalize_qt_text(self.editor.toPlainText())
            if not payload_text.strip():
                self._emit_status("Ollama: scratchpad is empty.", "warning")
                return None
        elif action.scope == "clipboard_text":
            clipboard = QGuiApplication.clipboard()
            payload_text = normalize_qt_text(clipboard.text()) if clipboard is not None else ""
            if not payload_text.strip():
                self._emit_status("Ollama: clipboard has no text.", "warning")
                return None
        elif action.scope == "clipboard_image":
            clipboard = QGuiApplication.clipboard()
            image = clipboard.image() if clipboard is not None else QImage()
            if image.isNull():
                self._emit_status("Ollama: clipboard has no screenshot.", "warning")
                return None
            try:
                payload_images = (qimage_to_png_base64(image),)
            except ValueError as exc:
                self._emit_status(f"Ollama offline/error: {exc}", "error")
                return None

        self._request_id += 1
        req_id = self._request_id
        self._pending[req_id] = (action, snapshot)

        self._emit_status(f"Ollama: running '{action.label}'...", "info")

        worker = OllamaActionWorker(
            request_id=req_id,
            client=self.client,
            action=action,
            text=payload_text,
            images=payload_images,
            parent=self,
        )
        self._workers.add(worker)
        worker.succeeded.connect(self._on_worker_succeeded)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()
        return req_id

    def _cleanup_worker(self, worker: OllamaActionWorker) -> None:
        self._workers.discard(worker)
        worker.deleteLater()

    # ── Completion Guardrails & Undo-Safe Edits ──────────────────────────────

    def _document_length(self) -> int:
        doc = self.editor.document()
        return max(0, doc.characterCount() - 1)

    def _span_matches_snapshot(self, snapshot: EditorSnapshot) -> bool:
        if not snapshot.had_selection:
            return False
        doc_len = self._document_length()
        if snapshot.sel_start < 0 or snapshot.sel_end < snapshot.sel_start or snapshot.sel_end > doc_len:
            return False
        probe = QTextCursor(self.editor.document())
        probe.setPosition(snapshot.sel_start)
        probe.setPosition(snapshot.sel_end, QTextCursor.MoveMode.KeepAnchor)
        return normalize_qt_text(probe.selectedText()) == snapshot.original_text

    def _apply_replace(self, snapshot: EditorSnapshot, text: str) -> None:
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(snapshot.sel_start)
        cursor.setPosition(snapshot.sel_end, QTextCursor.MoveMode.KeepAnchor)
        cursor.beginEditBlock()
        cursor.insertText(text)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def _apply_insert_below(self, snapshot: EditorSnapshot, text: str) -> None:
        doc_len = self._document_length()
        end_pos = min(max(0, snapshot.sel_end), doc_len)
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(end_pos)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.beginEditBlock()
        cursor.insertText("\n" + text)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def _apply_insert_at_cursor(self, snapshot: EditorSnapshot, text: str) -> None:
        doc_len = self._document_length()
        pos = min(max(0, snapshot.cursor_pos), doc_len)
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(pos)
        cursor.beginEditBlock()
        cursor.insertText(text)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def _run_preview(
        self,
        action: OllamaActionSpec,
        result_text: str,
        snapshot: EditorSnapshot,
        notice: str = "",
    ) -> str:
        can_edit = not self.editor.isReadOnly()
        span_valid = self._span_matches_snapshot(snapshot)
        can_replace = can_edit and span_valid
        can_insert = can_edit

        if self._preview_handler is not None:
            decision = self._preview_handler(action, result_text, snapshot, notice)
            if not decision:
                return "cancelled"
            choice, edited_text = decision
        else:
            dlg = OllamaPreviewDialog(
                action_label=action.label,
                result_text=result_text,
                can_replace=can_replace,
                can_insert=can_insert,
                notice=notice,
                parent=self.editor,
            )
            dlg.exec()
            choice = dlg.chosen_action or "cancelled"
            edited_text = dlg.result_text()

        if choice == "replace" and can_edit and self._span_matches_snapshot(snapshot):
            self._apply_replace(snapshot, edited_text)
            return "replace"
        if choice == "insert" and can_edit:
            if snapshot.had_selection and span_valid:
                self._apply_insert_below(snapshot, edited_text)
            else:
                self._apply_insert_at_cursor(snapshot, edited_text)
            return "insert"
        if choice == "copy":
            return "copy"
        return "cancelled"

    def _on_worker_succeeded(self, req_id: int, result_text: str) -> None:
        pending = self._pending.pop(req_id, None)
        if not self._alive or req_id != self._request_id or pending is None:
            return
        action, snapshot = pending
        stale_notice = "Selection changed while Ollama was running — review and apply manually."
        readonly_notice = "Editor is read-only — review or copy the result."

        if action.mode == "replace":
            if self.editor.isReadOnly():
                applied = self._run_preview(action, result_text, snapshot, readonly_notice)
            elif self._span_matches_snapshot(snapshot):
                self._apply_replace(snapshot, result_text)
                applied = "replace"
            else:
                applied = self._run_preview(action, result_text, snapshot, stale_notice)
        elif action.mode == "insert_below":
            if self.editor.isReadOnly():
                applied = self._run_preview(action, result_text, snapshot, readonly_notice)
            elif self._span_matches_snapshot(snapshot):
                self._apply_insert_below(snapshot, result_text)
                applied = "insert_below"
            else:
                applied = self._run_preview(action, result_text, snapshot, stale_notice)
        elif action.mode == "insert_at_cursor":
            if self.editor.isReadOnly():
                applied = self._run_preview(action, result_text, snapshot, readonly_notice)
            else:
                self._apply_insert_at_cursor(snapshot, result_text)
                applied = "insert_at_cursor"
        else:
            applied = self._run_preview(action, result_text, snapshot)

        if applied == "cancelled":
            self._emit_status(f"Ollama: '{action.label}' dismissed", "info")
        else:
            self._emit_status(f"Ollama: '{action.label}' applied", "success")
        self.actionCompleted.emit(action.id, applied)

    def _on_worker_failed(self, req_id: int, error_msg: str) -> None:
        pending = self._pending.pop(req_id, None)
        if not self._alive or req_id != self._request_id or pending is None:
            return
        action, _snapshot = pending
        self._emit_status(f"Ollama offline/error: {error_msg}", "error")
        self.actionFailed.emit(action.id, error_msg)

    def shutdown(self) -> None:
        """Invalidate pending requests and wait briefly for running workers to exit."""
        self._alive = False
        self._request_id += 1
        self._pending.clear()
        for worker in list(self._workers):
            try:
                worker.succeeded.disconnect(self._on_worker_succeeded)
            except (RuntimeError, TypeError):
                pass
            try:
                worker.failed.disconnect(self._on_worker_failed)
            except (RuntimeError, TypeError):
                pass
            if worker.isRunning():
                worker.wait(500)
        self._workers.clear()
