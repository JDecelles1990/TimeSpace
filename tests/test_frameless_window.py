"""Offscreen tests for TimeSpace's frameless MainApp title bar and dual-mode guard."""
from __future__ import annotations

import os
from typing import Optional

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QApplication, QMenuBar, QSizePolicy, QWidget

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TIMESPACE_NO_STARTUP_SYNC", "1")

import src.gui as gui_mod
import src.storage as storage_mod
from src.gui import FramelessHeaderBar, MainApp, TimerRendezVousWidget


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Redirect persistence into tmp_path and stub OS tray/hotkey daemon threads."""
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

    class _DummyTray:
        def __init__(self, **_kwargs):
            self.tooltip = ""

        def start(self):
            pass

        def update_tooltip(self, text: str):
            self.tooltip = text

        def stop(self):
            pass

    class _DummyHotkey:
        def __init__(self, *_args, **_kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(gui_mod, "TrayManager", _DummyTray)
    monkeypatch.setattr(gui_mod, "GlobalHotkeyListener", _DummyHotkey)
    return data_dir


def _cleanup_widget(widget: TimerRendezVousWidget) -> None:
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


def _cleanup_main_app(app: MainApp) -> None:
    if hasattr(app, "_tray_timer"):
        app._tray_timer.stop()
    if hasattr(app, "_hotkey_listener") and app._hotkey_listener:
        app._hotkey_listener.stop()
    if hasattr(app, "_meeting_hotkey_listener") and app._meeting_hotkey_listener:
        app._meeting_hotkey_listener.stop()
    _cleanup_widget(app.module_widget)
    app.module_widget.removeEventFilter(app)
    qt_app = QApplication.instance()
    if qt_app is not None:
        if hasattr(app.module_widget, "_tooltip_filter"):
            qt_app.removeEventFilter(app.module_widget._tooltip_filter)
            app.module_widget._tooltip_filter.cleanup()
        if hasattr(app.module_widget, "_button_glow_filter"):
            qt_app.removeEventFilter(app.module_widget._button_glow_filter)
        qt_app.removeEventFilter(app.module_widget)
    app.hide()
    app.deleteLater()
    QApplication.processEvents()


def test_standalone_mainapp_frameless_chrome_and_layout(qapp: QApplication, isolated_env) -> None:
    app = MainApp(start_minimized=False)
    try:
        QApplication.processEvents()
        w = app.module_widget

        # Frameless window flags and no QMenuBar
        flags = app.windowFlags()
        assert bool(flags & Qt.WindowType.FramelessWindowHint)
        assert bool(flags & Qt.WindowType.Window)
        assert app.findChildren(QMenuBar) == []

        # Unified header bar and drag guard
        assert isinstance(w.header_bar, FramelessHeaderBar)
        assert w.header_bar.is_drag_enabled() is True

        # Brand/shortcut labels are mouse-transparent so dragging on them works
        assert w.lbl_brand_title.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert w.lbl_shortcut_hint.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        # Protected expanding drag spacer sits between shortcut hint and Meeting button
        layout = w.header_bar.layout()
        assert layout is not None
        idx_hint = layout.indexOf(w.lbl_shortcut_hint)
        idx_spacer = layout.indexOf(w.header_drag_spacer)
        idx_meeting = layout.indexOf(w.btn_meeting_mode)
        assert idx_hint < idx_spacer < idx_meeting
        assert w.header_drag_spacer.minimumWidth() >= 60
        assert w.header_drag_spacer.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        assert w.header_drag_spacer.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        # Compact emoji-only window buttons visible, 30x26px, with tooltips
        assert not w.window_controls_container.isHidden()
        for btn, glyph in (
            (w.btn_win_min, "➖"),
            (w.btn_win_max, "⬜"),
            (w.btn_win_close, "❌"),
        ):
            assert not btn.isHidden()
            assert btn.text() == glyph
            assert btn.width() == 30
            assert btn.height() == 26
            assert bool(btn.toolTip().strip())
    finally:
        _cleanup_main_app(app)


def test_embedded_widget_hides_window_controls_and_disables_drag(qapp: QApplication, isolated_env) -> None:
    host = QWidget()
    widget = TimerRendezVousWidget(parent=host)
    try:
        assert not bool(host.windowFlags() & Qt.WindowType.FramelessWindowHint)
        assert widget.header_bar.is_drag_enabled() is False
        assert widget.window_controls_container.isHidden() is True
        assert widget.header_drag_spacer.minimumWidth() >= 60
        assert widget.lbl_brand_title.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    finally:
        _cleanup_widget(widget)
        widget.close()
        host.close()
        host.deleteLater()
        QApplication.processEvents()


def test_maximize_restore_bounds_and_close_to_tray(qapp: QApplication, isolated_env) -> None:
    app = MainApp(start_minimized=False)
    try:
        QApplication.processEvents()
        w = app.module_widget
        screen = app._target_screen()
        assert screen is not None
        avail = screen.availableGeometry()
        initial_geo = QRect(app.geometry())

        # Maximize via button -> stays within availableGeometry(), glyph flips to ❐
        w.btn_win_max.click()
        QApplication.processEvents()
        assert app.is_window_maximized() is True
        assert w.btn_win_max.text() == "❐"
        assert "Restore" in w.btn_win_max.toolTip()
        max_geo = app.geometry()
        assert avail.contains(max_geo)

        # Restore via button -> restores normal geometry and glyph ⬜
        w.btn_win_max.click()
        QApplication.processEvents()
        assert app.is_window_maximized() is False
        assert w.btn_win_max.text() == "⬜"
        assert "Maximize" in w.btn_win_max.toolTip()
        assert app.geometry().size() == initial_geo.size()

        # Double-click signal on header bar toggles maximize/restore cleanly
        w.header_bar.doubleClicked.emit()
        QApplication.processEvents()
        assert app.is_window_maximized() is True
        w.header_bar.doubleClicked.emit()
        QApplication.processEvents()
        assert app.is_window_maximized() is False

        # Close button routes through MainApp.close() -> hide_to_tray()
        assert app.isVisible() is True
        w.btn_win_close.click()
        QApplication.processEvents()
        assert app.isVisible() is False
    finally:
        _cleanup_main_app(app)


def test_frameless_edge_hit_testing_and_opacity_slider(qapp: QApplication, isolated_env) -> None:
    app = MainApp(start_minimized=False)
    try:
        QApplication.processEvents()
        r = app.rect()

        # Edges and corners detected within 6px margin
        assert app._edges_for_pos(QPoint(r.left() + 1, r.center().y())) == Qt.Edge.LeftEdge
        assert app._edges_for_pos(QPoint(r.right() - 1, r.center().y())) == Qt.Edge.RightEdge
        assert app._edges_for_pos(QPoint(r.center().x(), r.top() + 1)) == Qt.Edge.TopEdge
        assert app._edges_for_pos(QPoint(r.center().x(), r.bottom() - 1)) == Qt.Edge.BottomEdge
        assert app._edges_for_pos(QPoint(r.left() + 1, r.top() + 1)) == (Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
        assert app._edges_for_pos(QPoint(r.right() - 1, r.bottom() - 1)) == (Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        assert app._edges_for_pos(r.center()) == Qt.Edge(0)

        # Maximized window disables edge resizing
        app.toggle_maximize_restore()
        QApplication.processEvents()
        assert app._edges_for_pos(QPoint(r.left() + 1, r.top() + 1)) == Qt.Edge(0)
        app.toggle_maximize_restore()
        QApplication.processEvents()

        # Header opacity slider updates MainApp.windowOpacity() smoothly across 60–100%
        slider = app.module_widget.slider_header_opacity
        label = app.module_widget.lbl_header_opacity
        for pct in (60, 85, 100):
            slider.setValue(pct)
            QApplication.processEvents()
            assert abs(app.windowOpacity() - (pct / 100.0)) < 0.02
            assert f"{pct}%" in label.text()
    finally:
        _cleanup_main_app(app)
