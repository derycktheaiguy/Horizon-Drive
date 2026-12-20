"""Shared clipboard operations for CustomTkinter entry fields.

Uses Tk's own clipboard support, so no external clipboard executable is
required. Clipboard contents are deliberately never logged.
"""

import tkinter as tk

CLIPBOARD_ERROR_MESSAGE = "Clipboard is empty or unavailable."

_MENU_STYLE = {
    "background": "#2D2D2D",
    "foreground": "#E0E0E0",
    "activebackground": "#3D3D3D",
    "activeforeground": "#FFFFFF",
    "disabledforeground": "#777777",
    "borderwidth": 0,
    "relief": "flat",
}


def _selection_bounds(entry):
    """Return the selected (start, end) indices, or None when there is no selection."""
    try:
        has_selection = entry.select_present()
    except AttributeError:
        has_selection = entry.selection_present()
    if not has_selection:
        return None
    return int(entry.index("sel.first")), int(entry.index("sel.last"))


def paste_clipboard(entry):
    """Paste CLIPBOARD text into an entry at its insertion point.

    Replaces the current selection when one exists. Returns False without
    raising when the clipboard is empty/unavailable or the entry cannot be
    updated.
    """
    try:
        text = entry.clipboard_get()
    except Exception:
        return False

    if not isinstance(text, str) or not text:
        return False

    try:
        selection = _selection_bounds(entry)
        if selection is not None:
            start, end = selection
            entry.delete(start, end)
            entry.icursor(start)
        entry.insert("insert", text)
    except Exception:
        return False
    return True


def copy_selection(entry):
    """Copy the current selection to CLIPBOARD. Returns True when copied."""
    try:
        selection = _selection_bounds(entry)
        if selection is None:
            return False
        start, end = selection
        text = entry.get()
        selected = text[start:end]
        if not selected:
            return False
        entry.clipboard_clear()
        entry.clipboard_append(selected)
    except Exception:
        return False
    return True


def cut_selection(entry):
    """Cut the current selection to CLIPBOARD. Returns True when cut."""
    try:
        selection = _selection_bounds(entry)
        if selection is None:
            return False
        start, end = selection
        if not copy_selection(entry):
            return False
        entry.delete(start, end)
        entry.icursor(start)
    except Exception:
        return False
    return True


def select_all(entry):
    """Select the full entry value."""
    try:
        entry.select_range(0, "end")
        entry.icursor("end")
    except Exception:
        return False
    return True


def show_clipboard_error(label):
    """Show the standard non-secret clipboard message on an existing label."""
    try:
        label.configure(text=CLIPBOARD_ERROR_MESSAGE, text_color="#FF7777")
    except Exception:
        pass


def bind_entry_context_menu(entry, on_paste_error=None):
    """Attach a standard Cut/Copy/Paste/Select All right-click menu to an entry.

    Binding is added to the CTkEntry's real Tk entry, so it follows the mouse
    path. Existing keyboard bindings are left untouched. When the clipboard is
    empty/unavailable, ``on_paste_error`` is called if provided.
    """
    menu = tk.Menu(entry, tearoff=False, **_MENU_STYLE)

    def paste_from_menu():
        if not paste_clipboard(entry) and on_paste_error is not None:
            on_paste_error()

    menu.add_command(label="Cut", command=lambda: cut_selection(entry))
    menu.add_command(label="Copy", command=lambda: copy_selection(entry))
    menu.add_command(label="Paste", command=paste_from_menu)
    menu.add_command(label="Select All", command=lambda: select_all(entry))

    def show_menu(event):
        try:
            entry.focus_set()
        except Exception:
            pass
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    entry.bind("<Button-3>", show_menu, add="+")
    entry._clipboard_context_menu = menu
    return menu
