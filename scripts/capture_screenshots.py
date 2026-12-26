"""Sanitized real-desktop screenshot generator for TimeSpace's GitHub showcase.

Run with:
    .\\.venv\\Scripts\\python.exe scripts\\capture_screenshots.py

All data is seeded inside a disposable tempfile.TemporaryDirectory() before any
TimeSpace module is imported, so live data/*.json and %APPDATA%\\TimeSpace\\data
are never read, modified, or exposed.
"""
from __future__ import annotations

import calendar
import datetime
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# ── Strict pre-import sandbox & native desktop rendering ─────────────────────
_TMP_CTX = tempfile.TemporaryDirectory(prefix="timespace_screenshots_")
TMP_DATA_DIR = Path(_TMP_CTX.name) / "data"
TMP_DATA_DIR.mkdir(parents=True, exist_ok=True)

os.environ["TIMESPACE_DATA_DIR"] = str(TMP_DATA_DIR)
os.environ["TIMESPACE_NO_STARTUP_SYNC"] = "1"
if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
    os.environ.pop("QT_QPA_PLATFORM", None)

from PIL import Image, ImageStat
from PySide6.QtCore import QEventLoop, QPoint, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap, QTextCursor
from PySide6.QtWidgets import QApplication

import src.gui as gui_mod
import src.notifications as notif_mod
import src.sound as sound_mod
import src.startup as startup_mod
import src.storage as storage_mod
from src.config import AppConfig, HistoryEntry, ScratchpadState, UI_DIMENSIONS
from src.scheduler import ScheduledItem
from src.storage import Storage

# Confirm storage resolved strictly to the disposable sandbox before any I/O
assert Path(storage_mod.DATA_DIR).resolve() == TMP_DATA_DIR.resolve(), (
    f"Refusing to run: DATA_DIR ({storage_mod.DATA_DIR}) != sandbox ({TMP_DATA_DIR})"
)

OUT_DIR = REPO_ROOT / "Docs" / "screenshots"
EXPECTED_FILES = (
    "hero.png",
    "rdv_calendar.png",
    "scratchpad.png",
    "history_audit.png",
    "mini_hud_and_settings.png",
)


def _install_silent_guards() -> None:
    """Disable toasts, audio chimes, and registry startup writes during capture."""
    noop = lambda *_args, **_kwargs: None  # noqa: E731
    notif_mod.show_toast = noop
    gui_mod.show_toast = noop
    startup_mod.set_startup_enabled = lambda *_args, **_kwargs: True
    gui_mod.set_startup_enabled = lambda *_args, **_kwargs: True
    sound_mod.SoundPlayer.start_alarm = noop
    sound_mod.SoundPlayer.start_preview = noop


def _future_day_in_current_month(offset_days: int, hour: int, minute: int) -> datetime.datetime:
    """Return a future datetime inside the current calendar month so dots render in MiniCalendar."""
    now_dt = datetime.datetime.now()
    last_day = calendar.monthrange(now_dt.year, now_dt.month)[1]
    candidate_day = min(last_day, now_dt.day + offset_days)
    dt = datetime.datetime(now_dt.year, now_dt.month, candidate_day, hour, minute, 0)
    if dt <= now_dt + datetime.timedelta(minutes=30):
        fallback_day = max(1, min(last_day, now_dt.day + 1 if now_dt.day < last_day else last_day))
        dt = datetime.datetime(now_dt.year, now_dt.month, fallback_day, 23, 30, 0)
        if dt <= now_dt + datetime.timedelta(minutes=5):
            dt = now_dt + datetime.timedelta(hours=2 + offset_days)
    return dt


def _seed_demo_data() -> datetime.date:
    """Seed fictional Contoso/Fabrikam/Northwind demo records via typed dataclasses."""
    now = time.time()
    today_dt = datetime.datetime.now()

    config = AppConfig(
        sound_type="gentle",
        volume=0,
        default_snooze_minutes=5,
        gradual_escalation=True,
        start_on_boot=False,
        hud_enabled=True,
        overlay_opacity=92,
        app_opacity=96,
        ahk_auto_start=False,
        meeting_mode_enabled=False,
        meeting_mode_auto_mic=False,
        meeting_mode_mute_sound=True,
    )
    Storage.save_config(config)

    rdv_dt_1 = _future_day_in_current_month(1, 14, 30)
    rdv_dt_2 = _future_day_in_current_month(2, 10, 0)
    rdv_dt_3 = _future_day_in_current_month(4, 16, 0)

    items: List[ScheduledItem] = [
        # Active Timers (first timer mid-countdown ~48% arc remaining on 124px ring)
        ScheduledItem(
            id="demo-timer-1042",
            kind="timer",
            name="[Contoso MSP #INC-1042] Verify failover cluster",
            target_time=now + (14 * 60) + 22,
            original_duration=30 * 60,
            category="🎫 Ticket",
            url="https://portal.example.com/tickets/1042",
            note="Confirm SQL witness quorum after patch window.",
        ),
        ScheduledItem(
            id="demo-timer-1088",
            kind="timer",
            name="[Fabrikam #INC-1088] SSL renewal follow-up",
            target_time=now + (42 * 60) + 10,
            original_duration=60 * 60,
            category="🔄 Follow-up",
            url="https://status.example.com/certs/1088",
            note="Validate wildcard cert chain on edge proxy.",
        ),
        ScheduledItem(
            id="demo-timer-break",
            kind="timer",
            name="Quick 15m Status Check",
            target_time=now + (15 * 60) + 45,
            original_duration=15 * 60,
            category="📌 General",
        ),
        # Upcoming RDVs across current month
        ScheduledItem(
            id="demo-rdv-contoso",
            kind="rendez-vous",
            name="[15m Early] Contoso MSP — Callback & Patch Review",
            target_time=rdv_dt_1.timestamp() - (15 * 60),
            original_duration=max(3600.0, rdv_dt_1.timestamp() - now),
            category="📞 Callback",
            lead_time_min=15,
            repeat_rule="none",
            url="https://meet.example.com/contoso-inc1042",
            note="Walk through post-maintenance SLA report.",
        ),
        ScheduledItem(
            id="demo-rdv-standup",
            kind="rendez-vous",
            name="Weekly Operations Standup",
            target_time=rdv_dt_2.timestamp() - (10 * 60),
            original_duration=max(3600.0, rdv_dt_2.timestamp() - now),
            category="💼 Work",
            lead_time_min=10,
            repeat_rule="weekly",
            url="https://meet.example.com/ops-standup",
            note="Recurring weekly infra triage sync.",
        ),
        ScheduledItem(
            id="demo-rdv-backup",
            kind="rendez-vous",
            name="Northwind Monthly Backup Audit",
            target_time=rdv_dt_3.timestamp() - (15 * 60),
            original_duration=max(3600.0, rdv_dt_3.timestamp() - now),
            category="💼 Work",
            lead_time_min=15,
            repeat_rule="monthly",
            anchor_day=rdv_dt_3.day,
            url="https://wiki.example.com/runbooks/backup-audit",
            note="Verify offsite immutability snapshots.",
        ),
    ]
    Storage.save_reminders([it.to_dict() for it in items])

    date_str = today_dt.strftime("%Y-%m-%d")
    scratchpad = ScratchpadState(
        upper_content=(
            "[Contoso MSP #INC-1042] Cluster Failover Checklist\n"
            "Portal: https://portal.example.com/tickets/1042\n"
            "Status: Primary node healthy — awaiting 15m burn-in check."
        ),
        content=(
            f"[{date_str} 09:15:04] INC-1042 (Contoso MSP): Verified DNS replication and gateway failover.\n"
            f"[{date_str} 09:28:30] Checked TLS certificate expiry on https://status.example.com/certs/1088 (valid 89 days).\n"
            f"[{date_str} 09:42:18] Follow-up scheduled with ops lead — ready for client summary & ticket closure."
        ),
        updated_at="09:42:18",
    )
    Storage.save_scratchpad(scratchpad)

    # Insert oldest -> newest so newest ("Opened Link") sits at row 0
    day_label = today_dt.strftime("%b %d")
    history_entries = [
        HistoryEntry(
            name="Northwind Callback — SLA Sign-off",
            kind="rendez-vous",
            category="📞 Callback",
            completed_at=f"{day_label}, 08:15:00",
            status="Triggered",
            url="https://meet.example.com/northwind-sla",
            note="Client approved maintenance closeout.",
        ),
        HistoryEntry(
            name="DNS Cache Flush Verification",
            kind="timer",
            category="📌 General",
            completed_at=f"{day_label}, 08:42:19",
            status="Dismissed",
            note="Confirmed clean resolution.",
        ),
        HistoryEntry(
            name="[Fabrikam #INC-1079] VPN tunnel latency alert",
            kind="timer",
            category="🔄 Follow-up",
            completed_at=f"{day_label}, 09:05:33",
            status="Snoozed 10m",
            url="https://portal.example.com/tickets/1079",
            note="Waiting on ISP route convergence.",
        ),
        HistoryEntry(
            name="Weekly Operations Standup",
            kind="rendez-vous",
            category="💼 Work",
            completed_at=f"{day_label}, 09:30:00",
            status="Triggered",
            url="https://meet.example.com/ops-standup",
            note="Morning triage sync.",
        ),
        HistoryEntry(
            name="[Contoso MSP #INC-1041] Core switch firmware check",
            kind="timer",
            category="🎫 Ticket",
            completed_at=f"{day_label}, 09:48:12",
            status="Opened Link",
            url="https://portal.example.com/tickets/1041",
            note="Reviewed post-reboot interface counters.",
        ),
    ]
    for entry in history_entries:
        Storage.add_history_entry(entry)

    return rdv_dt_1.date()


def _wait_ms(ms: int) -> None:
    """Process Qt events cleanly for *ms* milliseconds without blocking the UI thread."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    QApplication.processEvents()


def _composite_hud_on_settings(settings_pix: QPixmap, hud_pix: QPixmap) -> QPixmap:
    """Composite the translucent Floating Mini HUD neatly into the bottom-right corner."""
    result = QPixmap(settings_pix)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    pad_x = 18
    pad_y = 18
    target_x = max(8, result.width() - hud_pix.width() - pad_x)
    target_y = max(8, result.height() - hud_pix.height() - pad_y)
    # Soft dark backdrop ring behind floating HUD pill for clear contrast over queue border
    painter.setBrush(QColor(10, 12, 22, 165))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(target_x - 2, target_y - 2, hud_pix.width() + 4, hud_pix.height() + 4, 18, 18)
    painter.drawPixmap(QPoint(target_x, target_y), hud_pix)
    painter.end()
    return result


def _validate_screenshots(out_dir: Path) -> List[Tuple[str, Tuple[int, int], float, float]]:
    """Fail loudly if any screenshot is missing, <=10 KB, or blank/solid-colored."""
    results: List[Tuple[str, Tuple[int, int], float, float]] = []
    for name in EXPECTED_FILES:
        path = out_dir / name
        if not path.exists():
            raise RuntimeError(f"Missing screenshot: {path}")
        size_bytes = path.stat().st_size
        if size_bytes <= 10_240:
            raise RuntimeError(f"Screenshot too small ({size_bytes} bytes <= 10 KB): {path}")

        with Image.open(path) as img:
            rgb = img.convert("RGB")
            stat = ImageStat.Stat(rgb)
            max_stddev = max(stat.stddev)
            colors = rgb.getcolors(maxcolors=256)
            distinct_hint = 256 if colors is None else len(colors)
            if max_stddev <= 10.0 or distinct_hint <= 50:
                raise RuntimeError(
                    f"Screenshot failed variance check (stddev={max_stddev:.2f}, colors={distinct_hint}): {path}"
                )
            results.append((name, img.size, size_bytes / 1024.0, max_stddev))
    return results


def main() -> int:
    _install_silent_guards()
    selected_rdv_date = _seed_demo_data()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    qt_app = QApplication.instance() or QApplication(sys.argv)
    app = gui_mod.MainApp(start_minimized=False)
    w = app.module_widget
    exit_code = {"value": 0}
    failed_exc: List[BaseException] = []

    def _teardown() -> None:
        try:
            failsafe.stop()
            if hasattr(w, "_refresh_timer"):
                w._refresh_timer.stop()
            if hasattr(w, "_scratchpad_save_timer"):
                w._scratchpad_save_timer.stop()
            if hasattr(app, "_tray_timer"):
                app._tray_timer.stop()
            if hasattr(w, "scheduler"):
                w.scheduler._running = False
            if w.hud is not None:
                w.hud.close()
            app.quit_app()
        except Exception:
            qt_app.quit()

    failsafe = QTimer()
    failsafe.setSingleShot(True)
    failsafe.timeout.connect(lambda: (failed_exc.append(TimeoutError("Capture timed out at 25s")), _teardown()))
    failsafe.start(25_000)

    def _run_capture() -> None:
        try:
            # Uniform desktop window geometry aligned with UI_DIMENSIONS, clamped to availableGeometry()
            screen = QGuiApplication.primaryScreen()
            target_w = max(UI_DIMENSIONS["window_width"], 920)
            target_h = min(UI_DIMENSIONS["window_height"], 740)
            if screen is not None:
                avail = screen.availableGeometry()
                target_w = min(target_w, max(UI_DIMENSIONS["min_window_width"], avail.width() - 40))
                target_h = min(target_h, max(UI_DIMENSIONS["min_window_height"], avail.height() - 40))
                x = avail.left() + (avail.width() - target_w) // 2
                y = avail.top() + (avail.height() - target_h) // 2
                app.setGeometry(x, y, target_w, target_h)
            else:
                app.resize(target_w, target_h)

            # Force clean initial opacity and ensure HUD stays out of full-window captures 1–4
            w._on_app_opacity_changed(96)
            if w.hud is not None:
                w.hud.hide()
            w._refresh_loop()
            w._load_history_list()
            _wait_ms(550)

            # 1. hero.png — Hero Deck (124px ring + Natural bar) + Activity (Timers & RDVs + 🔗 Open Link)
            w.main_tabs.setCurrentWidget(w.tab_activity)
            w._refresh_loop()
            if w.activity_timer_lb.count() > 0:
                w.activity_timer_lb.setCurrentRow(0)
                w._on_activity_timer_select()
            if w.activity_rdv_lb.count() > 0:
                w.activity_rdv_lb.setCurrentRow(0)
                w._on_activity_rdv_select()
            _wait_ms(550)
            if not app.grab().save(str(OUT_DIR / "hero.png"), "PNG"):
                raise RuntimeError("Failed to save hero.png")

            # 2. rdv_calendar.png — RDV Calendar grid, time picker, recurrence & .ics controls
            w.main_tabs.setCurrentWidget(w.tab_rdv)
            w.mini_calendar.set_event_dates(w.scheduler.get_all_event_dates())
            w.mini_calendar._on_day_clicked(selected_rdv_date)
            w.entry_rdv_name.setText("Contoso MSP — Quarterly Review")
            w.time_picker.set_time(14, 30)
            w.entry_rdv_url.setText("https://meet.example.com/contoso-qbr")
            w.entry_rdv_note.setText("Review SLA metrics & patch cadence")
            w.combo_rdv_cat.setCurrentText("💼 Work")
            lead_idx = w.combo_rdv_lead.findData(15)
            if lead_idx >= 0:
                w.combo_rdv_lead.setCurrentIndex(lead_idx)
            w.combo_rdv_repeat.setCurrentText("Weekly")
            w._refresh_loop()
            _wait_ms(550)
            if not app.grab().save(str(OUT_DIR / "rdv_calendar.png"), "PNG"):
                raise RuntimeError("Failed to save rdv_calendar.png")

            # 3. scratchpad.png — Dual rich-text scratchpads with timestamped notes
            w.main_tabs.setCurrentWidget(w.tab_scratchpad)
            cursor = w.lower_scratchpad_pane.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            w.lower_scratchpad_pane.editor.setTextCursor(cursor)
            _wait_ms(550)
            if not app.grab().save(str(OUT_DIR / "scratchpad.png"), "PNG"):
                raise RuntimeError("Failed to save scratchpad.png")

            # 4. history_audit.png — Populated audit log with Opened Link selected
            w.main_tabs.setCurrentWidget(w.tab_history)
            w._load_history_list()
            if w.activity_history_lb.count() > 0:
                w.activity_history_lb.setCurrentRow(0)
                w._on_activity_history_select()
            _wait_ms(550)
            if not app.grab().save(str(OUT_DIR / "history_audit.png"), "PNG"):
                raise RuntimeError("Failed to save history_audit.png")

            # 5. mini_hud_and_settings.png — Settings tab + always-on-top Floating Mini HUD
            w.main_tabs.setCurrentWidget(w.tab_settings)
            w._show_hud()
            if w.hud is not None:
                if screen is not None:
                    avail = screen.availableGeometry()
                    w.hud.move(avail.right() - w.hud.width() - 28, avail.bottom() - w.hud.height() - 28)
                w.hud.show()
                w.hud.raise_()
            w._refresh_loop()
            _wait_ms(650)

            settings_pix = app.grab()
            if w.hud is not None:
                hud_pix = w.hud.grab()
                combined_pix = _composite_hud_on_settings(settings_pix, hud_pix)
            else:
                combined_pix = settings_pix
            if not combined_pix.save(str(OUT_DIR / "mini_hud_and_settings.png"), "PNG"):
                raise RuntimeError("Failed to save mini_hud_and_settings.png")
        except BaseException as exc:
            failed_exc.append(exc)
            exit_code["value"] = 1
        finally:
            _teardown()

    QTimer.singleShot(250, _run_capture)
    qt_app.exec()

    if failed_exc:
        print(f"[ERROR] Screenshot capture failed: {failed_exc[0]}", file=sys.stderr)
        return 1

    try:
        summary = _validate_screenshots(OUT_DIR)
    except Exception as exc:
        print(f"[ERROR] Validation failed: {exc}", file=sys.stderr)
        return 1

    print(f"Captured & validated {len(summary)} screenshots in {OUT_DIR}:")
    for fname, (pw, ph), size_kb, stddev in summary:
        print(f"  [OK] {fname:<26} {pw}x{ph}  {size_kb:6.1f} KB  max_stddev={stddev:5.1f}")
    return exit_code["value"]


if __name__ == "__main__":
    rc = 1
    try:
        rc = main()
    finally:
        try:
            _TMP_CTX.cleanup()
        except Exception:
            pass
    sys.exit(rc)
