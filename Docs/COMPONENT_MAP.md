# Component Map & Module Signatures (`Docs/COMPONENT_MAP.md`)

> **Canonical Scope**: This document maps the repository file layout, per-module public classes/methods/Qt `Signal` signatures, dependency boundaries, and the PySide6 widget composition tree.
> *(For runtime threading and Win32 behavior, see [ARCHITECTURE.md](ARCHITECTURE.md). For dataclasses and constants, see [STATE_AND_CONFIG.md](STATE_AND_CONFIG.md).)*

---

## 1. Repository Directory Structure

```
TimeSpace/
├── AGENTS.md                  # Canonical AI Coding Agent governance & routing contract
├── README.md                  # Concise project overview & quick-start guide
├── LICENSE                    # MIT License
├── requirements.txt           # Dependencies (PySide6, keyboard, pystray, pillow)
├── run.py                     # CLI entry point with frozen CWD handling & .venv PySide6 auto-relaunch
├── build.ps1                  # Two-stage Windows release builder (Go CLI stage + PyInstaller --onedir + zip/sha256)
├── TimeSpace.spec             # PyInstaller standalone spec (--onedir, console=False, excludes heavy unused Qt)
├── .github/workflows/
│   └── release.yml            # GitHub Actions Windows x64 tagged release workflow (setup-go + setup-python + build.ps1)
├── assets/
│   └── timespace.ico          # Multi-resolution Cyber-Aurora icon bundled for EXE & window titlebar
├── bin/                       # Output directory for dev-compiled Go CLIs (gitignored binaries; frozen build uses build/go_stage)
├── go_engine/                 # Cross-platform Go 1.22+ diagnostic & remediation engine
│   ├── go.mod                 # Go module definition (module timespace/diag)
│   ├── main.go                # Universal CLI entrypoint (--action, --target, --interactive REPL, JSON stdout)
│   ├── diag_common.go         # Pure-Go TCP reachability, concurrent port scan, TLS cert, HTTP/S probe & DNS lookup
│   ├── fixes_windows.go       # //go:build windows (ipconfig /flushdns, netsh, netstat)
│   ├── fixes_linux.go         # //go:build linux (resolvectl, ip addr, uptime)
│   ├── fixes_darwin.go        # //go:build darwin (dscacheutil, ifconfig, uptime)
│   └── build_all.ps1          # PowerShell 7 script to cross-compile Windows, Linux, and macOS binaries into /bin
├── data/                      # Auto-created JSON state directory (see STATE_AND_CONFIG.md)
│   ├── settings.example.json  # Reference template for AppConfig
│   ├── settings.json          # Active AppConfig preferences
│   ├── reminders.json         # Active ScheduledItem records
│   ├── history.json           # Completed/triggered HistoryEntry log (max 100)
│   ├── scratchpad.json        # Auto-saved ScratchpadState time notes (plain text + rich HTML)
│   ├── hotstrings.json        # Saved AHKHotstringItem records for visual table editor
│   └── hotstrings.ahk         # Compiled strict AutoHotkey v2 executable script
├── scripts/
│   └── capture_screenshots.py # Sandboxed real-desktop screenshot generator (not bundled into EXE)
├── Docs/
│   ├── screenshots/           # Sanitized showcase PNGs embedded in README.md (not bundled into EXE)
│   ├── ARCHITECTURE.md        # Dual-mode F7Hub runtime, concurrency & Win32 subsystems
│   ├── STATE_AND_CONFIG.md    # Dataclasses, UI_DIMENSIONS, COLORS, DARK_QSS & JSON schemas
│   ├── COMPONENT_MAP.md       # File tree, module APIs & widget hierarchy (this file)
│   ├── USER_GUIDE.md          # End-user manual, 7-tab workflows & NLP grammar
│   └── CHANGELOG.md           # Chronological engineering & migration changelog
└── src/
    ├── __init__.py            # Public package exports (__all__)
    ├── paths.py               # Frozen-safe resource, Go binary & writable user data path resolution
    ├── config.py              # Constants, presets, DARK_QSS, AppConfig, HistoryEntry, ScratchpadState, AHKHotstringItem
    ├── storage.py             # Storage class for JSON persistence & AHK script text
    ├── scheduler.py           # ScheduledItem dataclass & thread-safe ReminderScheduler
    ├── sound.py               # SoundPlayer (winsound presets + Windows MCI MP3/WAV)
    ├── hotkey_manager.py      # GlobalHotkeyListener (Win32 RegisterHotKey / WM_HOTKEY)
    ├── tray.py                # TrayManager (pystray icon, dynamic tooltip, context menu)
    ├── notifications.py       # show_toast() Windows Action Center dispatcher
    ├── startup.py             # Windows HKCU Run registry helper (is_startup_enabled, set_startup_enabled)
    ├── natural_parser.py      # NaturalParser.parse() English timer/RDV expression parser
    ├── calendar_export.py     # CalendarManager RFC 5545 .ics export & import
    ├── circular_ring.py       # CircularProgressRing(QWidget) QPainter countdown visualizer
    ├── calendar_widget.py     # MiniCalendar(QWidget) monthly grid & relative date chips
    ├── time_picker.py         # BigButtonsTimePicker(QWidget) steppers, chips & presets
    ├── alarm_dialog.py        # AlarmDialog(QDialog) frameless bottom-right stacked toast card
    ├── mini_hud.py            # FloatingMiniHUD(QWidget) frameless draggable desktop pill
    ├── go_tab.py              # GoConsoleHighlighter & GoTroubleshootingTab(QWidget) non-blocking QProcess diagnostic launcher
    ├── ahk_manager.py         # AHKProcessManager(QObject), find_ahk_v2_exe, generate_ahk_v2_script
    ├── ahk_dialog.py          # AHKHotstringsDialog(QDialog) & AHKItemEditDialog(QDialog)
    ├── neon_tooltip.py        # NeonToolTip(QWidget) & NeonToolTipFilter(QObject) animated Cyber-Aurora tooltips
    ├── ollama_service.py      # Native Ollama /api/chat client, OllamaActionSpec registry & normalization helpers
    ├── ollama_ui.py           # OllamaPreviewDialog, OllamaActionWorker(QThread) & OllamaContextMenuController
    └── gui.py                 # ScratchpadUrlHighlighter, ScratchpadEditor, SchedulerBridge, TimerRendezVousWidget & MainApp
```

---

## 2. Module Signatures & Dependency Matrix

| File | Public Classes / Functions / Signals | Imports From `src.*` | Responsibility |
|---|---|---|---|
| `run.py` | `_acquire_single_instance_mutex() -> bool`, `_ensure_pyside6_interpreter() -> None` | `src.gui.MainApp` | Normalizes project working directory, acquires `Local\TimeSpace_SingleInstance_Mutex`, verifies `PySide6` availability (re-executes via `.venv` if missing), and starts `MainApp`. |
| `src/__init__.py` | Re-exports config tokens (`APP_VERSION`), `src.paths` helpers, dataclasses, `Storage`, `ReminderScheduler`, `ScheduledItem`, `GlobalHotkeyListener`, `GoTroubleshootingTab`, `NeonToolTip`, `NeonToolTipFilter`, `FloatingMiniHUD`, `HudUpcomingPopover`, `HudAlarmEntry`, `OllamaClient`, `OllamaClientError`, `OllamaActionSpec`, `OllamaPreviewDialog`, `OllamaActionWorker`, `OllamaContextMenuController`, `TimerRendezVousWidget`, `MainApp` | `config`, `paths`, `storage`, `scheduler`, `hotkey_manager`, `go_tab`, `neon_tooltip`, `mini_hud`, `ollama_service`, `ollama_ui`, `gui` | Clean package facade for F7Hub or external callers. |
| `src/paths.py` | `is_frozen()`, `get_bundle_root()`, `get_app_dir()`, `get_resource_path()`, `get_go_binary_name()`, `get_go_binary_path()`, `get_data_dir()`, `get_reports_dir()` | *(None — leaf module)* | Unified dev & PyInstaller `_MEIPASS` path resolver separating read-only bundled assets from writable user data. |
| `src/config.py` | `COLORS`, `DARK_QSS`, `UI_DIMENSIONS`, `SOUND_PRESETS`, `CATEGORIES`, `QUICK_TIMER_PRESETS`, `RDV_LEAD_OPTIONS`, `SNOOZE_OPTIONS`, `SCRATCHPAD_TEXT_COLORS`, `GO_DIAG_ACTIONS`, `GO_TARGET_PRESETS`, `AppConfig`, `HistoryEntry`, `ScratchpadState` | *(None — leaf module)* | Single source of truth for styling, geometry, presets, and typed config/state dataclasses. |
| `src/storage.py` | `Storage.load_config()`, `save_config()`, `load_reminders()`, `save_reminders()`, `load_history()`, `add_history_entry()`, `delete_history_indices()`, `clear_history()`, `load_scratchpad()`, `save_scratchpad()`, `load_hotstrings()`, `save_hotstrings()`, `load_ahk_script_text()`, `save_ahk_script_text()`, `default_report_path()`, `export_diagnostic_report()`, `export_scratchpad_note()` | `src.config` | Thread-tolerant JSON file I/O, diagnostic incident report export (`.md`, `.txt`, `.json`), 1-click Scratchpad Markdown export (`C:\Temp`), and AutoHotkey v2 state persistence with automatic directory creation. |
| `src/scheduler.py` | `ScheduledItem`, `ReminderScheduler(on_trigger_callback, on_wake_missed_callback)` (`add_item`, `get_item`, `update_item`, `remove_item`, `toggle_pause`, `get_nearest_item`, `get_active_timer`, `get_upcoming_items`, `get_events_for_date`, `get_all_event_dates`) | `src.storage` | Background countdown & calendar scheduler with inline item updates, pause/resume, recurrence, and sleep-drift detection. |
| `src/sound.py` | `SoundPlayer(config)` (`update_config`, `start_alarm`, `stop_alarm`, `start_preview`, `stop_preview`) | `src.config`, `src.storage` | Synthesized chime patterns and hardware-volume MCI playback. |
| `src/hotkey_manager.py` | `GlobalHotkeyListener(hotkey_str, callback)` (`start()`, `stop()`) | *(None — Win32 leaf)* | Native Win32 `RegisterHotKey` listener thread with `keyboard` fallback. |
| `src/tray.py` | `TrayManager(on_toggle, on_exit, on_toggle_pause, on_toggle_hud)` (`start()`, `update_tooltip(text)`, `stop()`) | `src.config` | System tray icon and quick-action menu (`pystray` + `Pillow`). |
| `src/notifications.py` | `show_toast(title, message)`, `normalize_link_target(raw_link) -> str`, `open_attachment_link(raw_link) -> bool` | `src.config` | Non-blocking Windows 10/11 Action Center toast sender and OS URL/path launcher (`os.startfile` / `webbrowser`). |
| `src/startup.py` | `get_startup_vbs_path() -> str`, `get_executable_command() -> str`, `is_startup_enabled() -> bool`, `set_startup_enabled(enable: bool) -> bool` | `src.config` | Manages Windows boot auto-launch across `HKCU\Run`, `StartupApproved\Run`, and Startup folder `TimeSpace.vbs`. |
| `src/natural_parser.py` | `NaturalParser.parse(text: str) -> Optional[Dict[str, Any]]` | *(None — pure stdlib)* | Parses freeform English timer durations (`half an hour`, compound `1h 30m`), compound relative day/week offsets (`RDV in 5 days and 3 hours`, `1 week, 2 days and 30 mins`), preserved `RDV` fallback naming, conversational prefixes (`Set an alarm for...`), ordinal/weekday dates (`Friday the 13th`, `the 1st`), Month+Day, ISO/slash dates, `day after tomorrow`, and flexible times (`at2:15 PM`, `14h30`, `noon`). |
| `src/calendar_export.py` | `CalendarManager.export_to_ics(items, filepath) -> bool`, `import_from_ics(filepath) -> List[Dict]` | *(None — pure stdlib)* | Exports and imports Rendez-vous items (including `URL`, `DESCRIPTION`, and unfolded RFC 5545 lines) via `.ics`. |
| `src/circular_ring.py` | `CircularProgressRing(parent, size, ring_width)` (`update_countdown(...)`, `set_idle()`) | `src.config` | Custom `QPainter` radial countdown ring with dark glass dial gradient, multi-layered neon arc halo, gradient arc stroke, specular tip orb, and pause/repeat badges. |
| `src/calendar_widget.py` | `MiniCalendar(parent, on_date_selected)` — Signal: `dateSelected(datetime.date)` (`set_event_dates`, `render_calendar`) | `src.config` | Compact monthly calendar grid (`20px` day buttons) with relative date chips (`Today`, `Tmrw`, `Fri`, `Mon`) and event dots (`•`). |
| `src/time_picker.py` | `BigButtonsTimePicker(parent, initial_hour, initial_minute, on_change)` — Signal: `timeChanged(int, int)` (`set_minute`, `set_time`, `get_time`) | `src.config` | Ergonomic hour/minute `+`/`−` steppers, `:00`/`:15`/`:30`/`:45` chips, and time presets. |
| `src/alarm_dialog.py` | `AlarmDialog(master, title_text, reminder_name, on_dismiss, on_snooze, on_open_link, category, url, note, config)` (`set_active_popups_opacity`) | `src.config`, `src.notifications` | Frameless `350x132` / `350x162` bottom-right stacked popup card with Dismiss, optional `🔗 Open Link`, Note preview, and Snooze. |
| `src/mini_hud.py` | `HudAlarmEntry`, `HudUpcomingPopover(QWidget)` (`show_popover`, `update_entries`, `reposition`, `set_target_opacity`, `hide_popover`), `FloatingMiniHUD(master, on_toggle_pause, on_bring_main_to_front, on_close, on_get_upcoming_items, initial_x, initial_y, opacity)` (`update_status`, `set_idle`, `set_hud_opacity`, `is_upcoming_visible`, `show_upcoming_popover`, `refresh_upcoming_entries`, `close_hud`) | `src.config` | Frameless translucent `330x62` Cyber-Aurora breathing neon pill (`📋` upcoming popover trigger, `⏸`/`▶` pause/resume, bottom progress strip) paired with animated upcoming-alarms popover card. |
| `src/go_tab.py` | `_SubprocessRunner(QThread)` — Signals: `stdoutLine`, `stderrLine`, `processFinished`, `processError`; `GoConsoleHighlighter(QSyntaxHighlighter)`; `GoTroubleshootingTab(parent)` — Signals: `diagnostic_completed(dict)`, `sendToScratchpad(str)`, `customTargetsChanged(list)` (`run_diagnostic(action)`, `build_go_binaries()`, `launch_interactive_go_cli()`, `attach_scratchpad_widget()`, `set_custom_targets()`, `save_current_target_bookmark()`, `remove_current_target_bookmark()`, `copy_console_output()`, `send_console_to_scratchpad()`, `export_console_report()`, `stop_process()`, `clear_console()`) | `src.config`, `src.paths`, `src.storage` | Non-blocking `CREATE_NO_WINDOW` subprocess runner for bundled Go CLI (`_internal/bin/diag_windows.exe`), `go run .` (`go_engine/`), compact 4-row `self.cfg_group` (hoisted into `top_deck_stack` above the tabs bar on Tab 5), 1-click `build_all.ps1` compilation (dev mode), custom target bookmarking (`[⭐]` / `[✕]` + `bm` REPL command with `TIMESPACE_DATA_DIR`), dedicated `[🛡️ Admin Go CLI]` and `[🚀 Standard Go CLI]` launchers, vertical `QSplitter` hosting Live Console + 3rd Rich-Text Scratchpad, report export, color-highlighted output, and dev-only async fallback worker. |
| `src/ahk_manager.py` | `find_ahk_v2_exe(custom_path) -> Optional[str]`, `clean_hotstring_trigger(trig) -> str`, `normalize_hotstring_options(opts, is_expr) -> str`, `generate_ahk_v2_script(items) -> str`, `AHKProcessManager(QObject)` — Signals: `statusChanged(bool, int)`, `errorOccurred(str)`, `outputReceived(str)` (`start_script()`, `reload_script()`, `stop_script()`, `is_running()`, `get_pid()`) | `src.config` | Strict AutoHotkey v2 executable discovery, 100% compliant v2 code generation (`#Requires AutoHotkey v2.0+`), and background child process lifecycle management via `QProcess`. |
| `src/ahk_dialog.py` | `AHKItemEditDialog(QDialog)`, `AHKHotstringsDialog(QDialog)` | `src.config`, `src.storage`, `src.ahk_manager` | Dual-mode AutoHotkey v2 text expanders manager: visual `QTableWidget` editor (search, add/edit/delete/dup, move, templates) and monospace `.ahk` script editor (`data/hotstrings.ahk`). |
| `src/meeting_detector.py` | `is_microphone_in_use() -> bool`, `get_active_microphone_apps() -> List[str]` | *(None — winreg / stdlib)* | Zero-dependency native Windows 10/11 microphone capture activity detector querying `CapabilityAccessManager\ConsentStore\microphone` (`NonPackaged` & `Packaged`). |
| `src/neon_tooltip.py` | `NeonToolTip(QWidget)` (`show_tip`, `hide_tip`), `NeonToolTipFilter(QObject)` (`cleanup`, `tooltip_widget`) | `src.config` | Frameless translucent Cyber-Aurora glass tooltip card with multi-layer neon aura, iridescent border, left accent pill, shimmer sweep, fade/glide transitions, and app-wide `QEvent.ToolTip` filter across buttons, tabs, list/table items, and secondary dialogs. |
| `src/ollama_service.py` | `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_NUM_CTX`, `DOCUMENT_MAX_CHARS`, `OllamaClientError`, `OllamaActionSpec`, `SELECTION_ACTIONS`, `NO_SELECTION_ACTIONS`, `ALL_OLLAMA_ACTIONS`, `OLLAMA_ACTIONS_BY_ID`, `normalize_qt_text()`, `OllamaClient` (`build_chat_payload`, `run_action`, `check_available`) | *(None — pure stdlib)* | Pure-Python native Ollama `/api/chat` & `/api/tags` client (`model="qwen3.5:4b"`, `think=False`, `stream=False`, fixed `num_ctx=16384`), injectable transport for mocked tests, `\u2029` normalization, 24,000-char document cap, and 11 frozen action specs. |
| `src/ollama_ui.py` | `EditorSnapshot`, `qimage_to_png_base64()`, `OllamaPreviewDialog(QDialog)` (`result_text`, `chosen_action`), `OllamaActionWorker(QThread)` — Signals: `succeeded(int, str)`, `failed(int, str)`, `OllamaContextMenuController(QObject)` — Signals: `statusChanged(str, str)`, `actionCompleted(str, str)`, `actionFailed(str, str)` (`build_context_menu`, `trigger_action`, `shutdown`) | `src.config`, `src.ollama_service` | Dark-mode preview dialog, background `QThread` runner, dynamic selection/no-selection/clipboard right-click submenu, stale-selection preview fallback, single-edit-block `Ctrl+Z` undo safety, and non-blocking status feedback. |
| `src/gui.py` | `ButtonGlowFilter(QObject)`, `TabTransitionOverlay(QWidget)`, `ScratchpadUrlHighlighter(QSyntaxHighlighter)`, `ScratchpadEditor(QTextEdit)` — Signals: `linkActivated(str)`, `scheduleContextRequested()` (`build_base_context_menu`), `RichScratchpadPane(QWidget)` — Signals: `contentModified()`, `scheduleRequested(str, str, int)` (attaches `OllamaContextMenuController`, `shutdown_ollama`), `HistoryListWidget(QListWidget)` — Signal: `deleteKeyPressed()`, `SchedulerBridge(QObject)`, `FramelessHeaderBar(QFrame)` — Signal: `doubleClicked()` (`set_drag_enabled`, `is_drag_enabled`), `TimerRendezVousWidget(QWidget, standalone_chrome=False)` — Signals: `minimizeRequested()`, `maximizeRestoreRequested()`, `closeWindowRequested()` (`sync_maximize_icon`, `stop_aurora_backdrop`, `shutdown_ollama`, `paintEvent`), `MainApp(QMainWindow)` (`is_window_maximized`, `clamp_to_available_screen`, `toggle_maximize_restore`) | All `src.*` modules | Main UI composition, unified frameless glass title bar (`Qt.FramelessWindowHint | Qt.Window`, `startSystemMove`/`startSystemResize`, taskbar-safe maximize clamping, `standalone_chrome=False` guard for F7Hub), 5-layer animated Cyber-Aurora backdrop & interactive mouse-hover spotlight (`paintEvent`, `stop_aurora_backdrop`), Cyber-Aurora animated hover/focus/click halos (`ButtonGlowFilter`), app-wide animated glass tooltips (`NeonToolTipFilter`), full `Tab`/`Shift+Tab` keyboard traversal & shortcut dispatcher (`Ctrl+PgUp/PgDn`, `Ctrl+Tab`, `Ctrl+K`, `Ctrl+Q`, `Ctrl+H`, `Ctrl+P`/`Ctrl+Space`, `Ctrl+E`, `Ctrl+S`, `F5`, `F1`/`?`), 150ms glass shimmer tab transition (`TabTransitionOverlay`), fixed-height `top_deck_stack` (`QStackedWidget`) keeping `main_tabs` bar Y-position constant across all 7 tabs, dynamic tab/queue height allocation on Tabs 1, 2 & 7, keys `1`–`7` tab shortcuts, header/settings window opacity sliders, Meeting Mode controller & right-click timed presets (`30m`, `1h`, `2h`, `17:00`), `Ctrl+Shift+M` shortcut, inline active timer/RDV editing, 3 rich-text clickable-URL Scratchpads with local Ollama right-click actions, Settings AHK v2 text expanders group, non-jumping in-place 1s `QTimer` list refresh (`_sync_list_rows`), and standalone shell (`480x540` min size). |

---

## 3. PySide6 UI Widget Composition Tree (`src/gui.py`)

```
MainApp (QMainWindow — standalone shell, minSize=480x540, opacity=AppConfig.app_opacity)
 └── TimerRendezVousWidget (QWidget — pluggable F7Hub root)
      ├── FramelessHeaderBar (unified drag zone & title bar; window controls visible only when standalone_chrome=True):
      │    └── App Title + Shortcut Hint (WA_TransparentForMouseEvents), Expanding Drag Spacer (min 60px), btn_meeting_mode ("🔔 Normal" / "🤫 Meeting"), slider_header_opacity (45–100%, default 90%) + lbl_header_opacity, btn_hud_toggle ("📌 HUD"), separator + [➖][⬜/❐][❌]
      ├── top_deck_stack (QStackedWidget, fixed height 161px so tabs bar stays at constant Y across all 7 tabs):
      │    ├── Page 0 — Hero Deck (QFrame, shown on Tabs 1, 2, 3, 6): CircularProgressRing (124px) + [⏸️]/[⏹️] | smart_entry (QLineEdit) + [⚡] + smart_feedback (QLabel)
      │    ├── Page 1 — scratchpad_top_frame (QFrame, shown on Tab 4): Upper RichScratchpadPane ("📝 Scratchpad 1 (Upper)")
      │    ├── Page 2 — tab_go.cfg_group (QGroupBox, shown on Tab 5): Engine + [🔨] + [🛡️ Admin Go CLI] + [🚀 Standard Go CLI], Target + Presets + [⭐]/[✕] + Args, 2x4 Action Grid
      │    └── Page 3 — settings_top_frame (QGroupBox, shown on Tab 7): Sound Preset + [🔊] + File [📂], Master Volume + App Transparency QSliders, Popup & HUD Opacity + Snooze + [💾], Escalation & Boot Startup checkboxes
      ├── Module Tabs (QTabWidget, keys 1–7 / Alt+1–7 / Ctrl+PgUp & Ctrl+PgDn navigation):
      │    ├── Tab 1 ("1. Timers ⏳"): Compact Presets (15m, 30m, 1h, 2h) + [✏️] Edit Active + Task Form (Task, Ref, 🔗 Link, 📝 Note, h/m/s, 🔁 Repeat, [▶️] Start / [💾] Update + [✖] Cancel)
      │    ├── Tab 2 ("2. RDV 📅"): MiniCalendar + Day Agenda (left) | Responsive Appointment Details (Event, BigButtonsTimePicker, 🔗 Link, 📝 Note, Cat, Alert, Repeat, [📤 .ics], [📥 .ics], [✏️], [➕ RDV] / [💾 RDV] + [✖])
      │    ├── Tab 3 ("3. Activity 📋"): Full-height side-by-side QListWidgets (All Timers | All Rendez-vous, double-click or [✏️] to edit, [⏸️], [🗑️], [🔗])
      │    ├── Tab 4 ("4. Scratchpad 📝"): Lower RichScratchpadPane ("📝 Scratchpad 2 (Lower)") expanding full-height below tabs bar (Upper Scratchpad 1 sits above tabs bar in top_deck_stack)
      │    ├── Tab 5 ("5. Go ⏱️"): Progress + [📋] [📝] [💾] [⏹️] [🧹], Vertical QSplitter: Live Console + 3rd RichScratchpadPane (Engine controls sit above tabs bar in top_deck_stack)
      │    ├── Tab 6 ("6. History 📜"): Full-height HistoryListWidget (Delete key or [🗑️] removes selected items, [🔗], [📋], [🧹])
      │    └── Tab 7 ("7. Settings ⚙️"): 🤫 Discreet & Meeting Mode Group + ⌨️ AutoHotkey v2 Text Expanders Group ([⚡ Set Up & Edit AHK v2 Hotstrings...], [▶️ Run], [⏹️ Stop], Auto-start Checkbox) (Audio/Transparency group sits above tabs bar in top_deck_stack)
      ├── Active Reminders Queue (QGroupBox, visible on Tabs 1, 2, 7; hidden on Tabs 3, 4, 5, 6):
      │    └── Queue status + [⏸️] + [✏️] + [🗑️] + multi-row QListWidget (countdown + target ring day/date/time; double-click to edit inline)
      └── Top-Level Overlays (spawned on demand, controlled by AppConfig.overlay_opacity):
           ├── FloatingMiniHUD (QWidget, frameless translucent neon glass pill + HudUpcomingPopover)
           ├── AlarmDialog (QDialog, frameless bottom-right dynamic-height vertical stack)
           ├── AHKHotstringsDialog (QDialog, dual-mode visual table & v2 code editor)
           └── NeonToolTip (QWidget, frameless translucent animated hover tooltip via NeonToolTipFilter)
```
