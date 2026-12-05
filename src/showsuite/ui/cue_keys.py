"""Tasti di controllo del workspace (Workspace Settings → Controls → Keyboard, manuale 2.2): GO, Preview, Load, Panic, Pause,
tasti di modifica del cue selezionato e flag. I tasti sono quelli di `workspace.settings["keyboard_controls"]`."""
from __future__ import annotations

from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit

EDIT_FIELDS = {"edit_number": "number", "edit_name": "name", "edit_notes": "notes", "edit_target": "target",
               "edit_pre_wait": "pre_wait", "edit_duration": "duration", "edit_post_wait": "post_wait",
               "edit_continue": "continue_mode"}


def text_input_has_focus(window=None) -> bool:
    widget = window.focusWidget() if window is not None else None
    if widget is None:
        widget = QApplication.focusWidget()
    if isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox)):
        return True
    return isinstance(widget, QComboBox) and widget.isEditable()


def control_for_key(workspace, sequence: str) -> str | None:
    """Nome del comando di controllo assegnato al tasto, o None."""
    from PySide6.QtGui import QKeySequence
    wanted = QKeySequence(sequence).toString()
    for command, key in workspace.settings.get("keyboard_controls", {}).items():
        if key != "" and QKeySequence(key).toString() == wanted:
            return command
    return None


def run_control(window, command: str) -> bool:
    """Esegue il comando; ritorna True se il tasto è stato consumato."""
    runtime = window.runtime
    settings = window.workspace.settings
    audition = settings.get("always_audition", False) == True
    cues = window.selected_cues()
    cue = cues[0] if len(cues) > 0 else None
    show_mode = settings.get("show_mode", False) == True
    if command == "go":
        runtime.go(audition=audition)
    elif command == "preview":
        runtime.preview(cue, audition=audition)
    elif command == "load":
        runtime.load_cue(cue)
    elif command == "panic":
        runtime.panic_cue(cue)
    elif command == "pause":
        runtime.pause_cue(cue)
    elif command == "pause_all":
        runtime.pause_all()
    elif command == "resume_all":
        runtime.resume_all()
    elif command == "panic_all":
        runtime.panic_all()
    elif command in EDIT_FIELDS or command == "flag":
        if show_mode == True or cue is None:
            return True
        if command == "flag":
            window._mutate()
            cue.flagged = cue.flagged == False
            window.workspace.modified = True
            window.refresh_tree()
            return True
        widget = getattr(window.inspector, EDIT_FIELDS[command])
        window.inspector.tabs.setCurrentIndex(0)
        widget.setFocus()
        if hasattr(widget, "selectAll"):
            widget.selectAll()
    else:
        return False
    return True
