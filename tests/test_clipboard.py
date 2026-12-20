"""Clipboard helper tests with fast fakes plus opt-in real Tk checks."""

import logging
import os
import time
from unittest import mock

import pytest

from horizon_drive.gui.clipboard import paste_clipboard

DUMMY_CLIPBOARD = "dummy-clipboard-value-not-a-credential"
DUMMY_REPLACEMENT = "dummy-replacement-value"
DUMMY_CLIENT_ID = "dummy-client-id.apps.example.invalid"
DUMMY_CLIENT_SECRET = "dummy-client-secret-not-a-credential"

requires_gui = pytest.mark.skipif(os.environ.get("HORIZON_GUI_TESTS") != "1", reason="Requires a real Tk display")


class FakeEntry:
    """Minimal entry double implementing the methods used by the helper."""

    def __init__(self, text="", cursor=0, selection=None, clipboard=None):
        self.text = text
        self.cursor = cursor
        self.selection = selection
        self.clipboard = clipboard

    def _resolve(self, index):
        if isinstance(index, int):
            return index
        if index == "insert":
            return self.cursor
        if index == "end":
            return len(self.text)
        if index == "sel.first" and self.selection is not None:
            return self.selection[0]
        if index == "sel.last" and self.selection is not None:
            return self.selection[1]
        raise ValueError(f"Bad index: {index}")

    def index(self, index):
        return self._resolve(index)

    def icursor(self, index):
        self.cursor = self._resolve(index)

    def select_present(self):
        return self.selection is not None

    def insert(self, index, text):
        position = self._resolve(index)
        self.text = self.text[:position] + text + self.text[position:]
        self.cursor = position + len(text)

    def delete(self, first, last=None):
        start = self._resolve(first)
        stop = len(self.text) if last is None else self._resolve(last)
        self.text = self.text[:start] + self.text[stop:]
        self.cursor = start
        self.selection = None

    def get(self):
        return self.text

    def clipboard_get(self):
        if self.clipboard is None:
            raise RuntimeError("CLIPBOARD selection doesn't exist")
        return self.clipboard


def test_paste_inserts_at_insertion_point():
    entry = FakeEntry("abcd", cursor=2, clipboard=DUMMY_CLIPBOARD)

    assert paste_clipboard(entry) is True

    assert entry.get() == f"ab{DUMMY_CLIPBOARD}cd"


def test_paste_replaces_existing_selection():
    entry = FakeEntry("prefix-suffix", selection=(0, 6), clipboard=DUMMY_CLIPBOARD)

    assert paste_clipboard(entry) is True

    assert entry.get() == f"{DUMMY_CLIPBOARD}-suffix"
    assert entry.selection is None


def test_paste_empty_clipboard_returns_false_without_raising():
    entry = FakeEntry("unchanged", cursor=3, clipboard=None)

    assert paste_clipboard(entry) is False
    assert entry.get() == "unchanged"

    entry.clipboard = ""
    assert paste_clipboard(entry) is False
    assert entry.get() == "unchanged"


def set_clipboard(widget, text):
    widget.clipboard_clear()
    widget.clipboard_append(text)
    widget.update()


def pump(app, duration=0.2):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        app.update()
        app._drain_ui()
        time.sleep(0.01)


@pytest.fixture
def app(tmp_path, monkeypatch):
    import customtkinter as ctk  # noqa: F401

    from horizon_drive.gui.main_window import MainWindow

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    auth = mock.MagicMock()
    auth.get_quota.return_value = {"limit": "100", "usage": "25", "usageInDrive": "20"}
    auth.get_service.return_value.files.return_value.list.return_value.execute.return_value = {"files": []}
    with mock.patch("horizon_drive.gui.main_window.SyncEngine.start"):
        window = MainWindow(auth, str(tmp_path / "sync"), sync_mode="Backup")

    saved_clipboard = None
    try:
        saved_clipboard = window.clipboard_get()
    except Exception:
        pass

    window.withdraw()
    yield window

    if saved_clipboard is not None:
        try:
            window.clipboard_clear()
            window.clipboard_append(saved_clipboard)
            window.update()
        except Exception:
            pass
    window.force_quit()


@requires_gui
def test_real_ctk_entry_clipboard_paste_inserts_and_replaces_selection(app):
    import customtkinter as ctk

    entry = ctk.CTkEntry(app)
    entry.insert(0, "abcd")
    entry.icursor(2)
    set_clipboard(app, DUMMY_CLIPBOARD)

    assert paste_clipboard(entry) is True
    assert entry.get() == f"ab{DUMMY_CLIPBOARD}cd"

    entry.select_range(2, 2 + len(DUMMY_CLIPBOARD))
    set_clipboard(app, DUMMY_REPLACEMENT)
    assert paste_clipboard(entry) is True
    assert entry.get() == f"ab{DUMMY_REPLACEMENT}cd"
    entry.destroy()


@requires_gui
def test_real_ctk_entry_empty_clipboard_returns_false(app):
    import customtkinter as ctk

    entry = ctk.CTkEntry(app)
    entry.insert(0, "unchanged")
    app.clipboard_clear()
    app.update()

    assert paste_clipboard(entry) is False
    assert entry.get() == "unchanged"
    entry.destroy()


@requires_gui
def test_keyboard_paste_binding_still_works(app):
    entry = app.search_entry
    entry.delete(0, "end")
    app.deiconify()
    app.update()
    set_clipboard(app, DUMMY_CLIPBOARD)
    entry.focus_set()
    app.update()

    assert entry._entry.bind("<Button-3>")
    entry.focus_force()
    pump(app, 0.1)

    # Generate the Ctrl+V key event on the real Tk entry and drain Tk events.
    entry._entry.event_generate("<Control-v>")
    pump(app)

    assert entry.get() == DUMMY_CLIPBOARD


@requires_gui
def test_welcome_paste_buttons_exist_and_paste_dummy_text(app, caplog):
    from horizon_drive.gui.welcome_wizard import WelcomeWizard

    wizard = WelcomeWizard(app, mock.MagicMock(), lambda: None)

    assert wizard.client_id_paste_button.cget("text") == "Paste"
    assert wizard.client_secret_paste_button.cget("text") == "Paste"

    with caplog.at_level(logging.DEBUG):
        set_clipboard(app, DUMMY_CLIENT_ID)
        wizard.client_id_paste_button.invoke()
        set_clipboard(app, DUMMY_CLIENT_SECRET)
        wizard.client_secret_paste_button.invoke()

    assert wizard.client_id_entry.get() == DUMMY_CLIENT_ID
    assert wizard.client_secret_entry.get() == DUMMY_CLIENT_SECRET
    assert wizard.client_id_entry._placeholder_text_active is False
    assert wizard.client_secret_entry._placeholder_text_active is False
    assert wizard.client_secret_entry.cget("show") == "*"
    assert DUMMY_CLIENT_ID not in caplog.text
    assert DUMMY_CLIENT_SECRET not in caplog.text
    wizard.destroy()


@requires_gui
def test_welcome_paste_button_reports_empty_clipboard(app):
    from horizon_drive.gui.welcome_wizard import WelcomeWizard

    wizard = WelcomeWizard(app, mock.MagicMock(), lambda: None)
    app.clipboard_clear()
    app.update()

    wizard.client_id_paste_button.invoke()

    assert wizard.status_label.cget("text") == "Clipboard is empty or unavailable."
    assert wizard.client_id_entry.get() == ""

    set_clipboard(app, DUMMY_CLIENT_ID)
    wizard.client_id_paste_button.invoke()

    assert wizard.status_label.cget("text") == ""
    assert wizard.client_id_entry.get() == DUMMY_CLIENT_ID
    wizard.destroy()


@requires_gui
def test_all_four_entries_have_dark_context_menu(app):
    import tkinter as tk

    from horizon_drive.gui.setup_wizard import SetupWizard
    from horizon_drive.gui.welcome_wizard import WelcomeWizard

    setup = SetupWizard(app, lambda config: None)
    welcome = WelcomeWizard(app, mock.MagicMock(), lambda: None)
    entries = (
        welcome.client_id_entry,
        welcome.client_secret_entry,
        setup.folder_entry,
        app.search_entry,
    )

    for entry in entries:
        assert entry._entry.bind("<Button-3>")
        menu = entry._clipboard_context_menu
        assert isinstance(menu, tk.Menu)
        assert [menu.entrycget(index, "label") for index in range(4)] == ["Cut", "Copy", "Paste", "Select All"]
        assert str(menu.cget("background")) == "#2D2D2D"
        assert str(menu.cget("foreground")) == "#E0E0E0"

    assert app.search_entry._entry.bind("<KeyRelease>")
    setup.destroy()
    welcome.destroy()


@requires_gui
def test_right_click_opens_menu_and_paste_item_uses_clipboard(app):
    entry = app.search_entry
    menu = entry._clipboard_context_menu
    entry.delete(0, "end")
    app.deiconify()
    pump(app)
    set_clipboard(app, DUMMY_CLIPBOARD)

    entry._entry.event_generate("<Button-3>", x=5, y=5)
    app.update()
    assert menu.winfo_ismapped()

    menu.invoke(2)
    app.update()

    assert entry.get() == DUMMY_CLIPBOARD
    menu.unpost()


def invoke_context_menu_item(app, entry, index):
    """Open the real right-click menu, then invoke an item via its Tk command."""
    entry._entry.event_generate("<Button-3>", x=5, y=5)
    app.update()
    pump(app, 0.1)

    menu = entry._clipboard_context_menu
    assert menu.winfo_ismapped()

    try:
        menu.invoke(index)
        app.update()
    finally:
        menu.unpost()
    pump(app, 0.1)
    assert not menu.winfo_ismapped()


@requires_gui
def test_context_menu_commands_work_on_all_four_entries(app):
    from horizon_drive.gui.setup_wizard import SetupWizard
    from horizon_drive.gui.welcome_wizard import WelcomeWizard

    setup = SetupWizard(app, lambda config: None)
    welcome = WelcomeWizard(app, mock.MagicMock(), lambda: None)
    entries = (
        ("Client ID", welcome.client_id_entry),
        ("Client Secret", welcome.client_secret_entry),
        ("Folder", setup.folder_entry),
        ("Search", app.search_entry),
    )
    app.deiconify()
    setup.deiconify()
    welcome.deiconify()
    pump(app, 0.3)

    for label, entry in entries:
        entry.delete(0, "end")
        entry.insert(0, "abcdef")
        entry.focus_set()
        pump(app, 0.1)

        # Copy keeps the text and selection while placing the selection on CLIPBOARD.
        entry.select_range(1, 4)
        entry.icursor(4)
        invoke_context_menu_item(app, entry, 1)
        assert entry.get() == "abcdef", label
        assert app.clipboard_get() == "bcd", label
        assert entry.select_present(), label

        # Cut copies the same selection, removes it, and leaves the cursor at the cut point.
        entry.select_range(1, 4)
        invoke_context_menu_item(app, entry, 0)
        assert entry.get() == "aef", label
        assert app.clipboard_get() == "bcd", label
        assert entry.index("insert") == 1, label
        assert not entry.select_present(), label

        # Select All selects the whole value and leaves the cursor at the end.
        invoke_context_menu_item(app, entry, 3)
        assert entry.index("sel.first") == 0, label
        assert entry.index("sel.last") == 3, label
        assert entry.index("insert") == 3, label

        # Paste replaces the selection and leaves the cursor after the pasted text.
        set_clipboard(app, DUMMY_REPLACEMENT)
        invoke_context_menu_item(app, entry, 2)
        assert entry.get() == DUMMY_REPLACEMENT, label
        assert not entry.select_present(), label
        assert entry.index("insert") == len(DUMMY_REPLACEMENT), label

    setup.destroy()
    welcome.destroy()


@requires_gui
def test_copy_and_cut_without_selection_leave_clipboard_and_text_unchanged(app):
    entry = app.search_entry
    entry.delete(0, "end")
    entry.insert(0, "abcdef")
    entry.focus_set()
    app.deiconify()
    pump(app, 0.1)
    set_clipboard(app, DUMMY_CLIPBOARD)

    invoke_context_menu_item(app, entry, 1)
    assert entry.get() == "abcdef"
    assert app.clipboard_get() == DUMMY_CLIPBOARD

    invoke_context_menu_item(app, entry, 0)
    assert entry.get() == "abcdef"
    assert app.clipboard_get() == DUMMY_CLIPBOARD


@requires_gui
def test_right_click_paste_empty_clipboard_shows_status_in_all_windows(app):
    from horizon_drive.gui.setup_wizard import SetupWizard
    from horizon_drive.gui.welcome_wizard import WelcomeWizard

    setup = SetupWizard(app, lambda config: None)
    welcome = WelcomeWizard(app, mock.MagicMock(), lambda: None)
    app.deiconify()
    setup.deiconify()
    welcome.deiconify()
    pump(app, 0.3)

    checks = (
        (welcome.client_id_entry, welcome.status_label),
        (welcome.client_secret_entry, welcome.status_label),
        (setup.folder_entry, setup.status_label),
        (app.search_entry, app.sync_subtitle),
    )
    for entry, status_label in checks:
        app.clipboard_clear()
        app.update()

        invoke_context_menu_item(app, entry, 2)

        assert status_label.cget("text") == "Clipboard is empty or unavailable."

    setup.destroy()
    welcome.destroy()
