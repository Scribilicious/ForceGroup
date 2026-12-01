import sublime
import sublime_plugin

SETTINGS_FILE = "ForceGroup.sublime-settings"


def get_settings():
    return sublime.load_settings(SETTINGS_FILE)


def target_group_index(window):
    """Resolve the configured (1-based) group number to a valid 0-based index."""
    configured = get_settings().get("group", 1)
    try:
        configured = int(configured)
    except (TypeError, ValueError):
        configured = 1
    # Clamp: if the layout has fewer groups than configured, use the last one.
    return max(0, min(configured - 1, window.num_groups() - 1))


class ForceGroupListener(sublime_plugin.EventListener):
    def __init__(self):
        self._moving = False
        # Views that were already placed once (only used with allow_manual_move)
        self._placed = set()
        # Image sheets already placed once (only used with allow_manual_move)
        self._placed_sheets = set()

    def on_activated(self, view):
        settings = get_settings()
        if self._moving or not settings.get("enabled", True):
            return
        if settings.get("allow_manual_move", True) and view.id() in self._placed:
            return
        sublime.set_timeout(lambda: self.move_to_target_group(view), 10)

    def on_deactivated(self, view):
        # Image previews fire no events of their own. But when one opens in the
        # focused group, the view that was active there is deactivated, so use
        # that as the trigger to look for a new image sheet.
        window = view.window()
        if window is not None:
            sublime.set_timeout(lambda: self.place_active_image(window), 0)

    def place_active_image(self, window):
        image_sheet_cls = getattr(sublime, "ImageSheet", None)
        if image_sheet_cls is None or self._moving:
            return
        settings = get_settings()
        if not (settings.get("enabled", True) and settings.get("move_images", True)):
            return
        if window.num_groups() < 2:
            return

        sheet = window.active_sheet()
        if not isinstance(sheet, image_sheet_cls):
            return

        sid = sheet.id()
        if settings.get("allow_manual_move", True) and sid in self._placed_sheets:
            return
        self._placed_sheets.add(sid)

        target = target_group_index(window)
        group, _ = window.get_sheet_index(sheet)
        if group < 0 or group == target:
            return

        # Same image already open in the target group: close the duplicate
        # and focus the existing tab.
        path = sheet.file_name()
        if path:
            existing = next(
                (
                    s
                    for s in window.sheets_in_group(target)
                    if isinstance(s, image_sheet_cls)
                    and s.id() != sid
                    and s.file_name() == path
                ),
                None,
            )
            if existing is not None:
                sheet.close()
                window.focus_sheet(existing)
                window.focus_group(target)
                return

        window.set_sheet_index(sheet, target, len(window.sheets_in_group(target)))
        window.focus_sheet(sheet)
        window.focus_group(target)

    def on_close(self, view):
        self._placed.discard(view.id())

    def move_to_target_group(self, view):
        if self._moving or not view.is_valid():
            return

        window = view.window()
        if window is None or window.num_groups() < 2:
            return

        # Skip untitled buffers, widgets (find panel, etc.) and transient previews
        file_name = view.file_name()
        if file_name is None or view.settings().get("is_widget"):
            return

        # Leave settings files alone so "Edit Settings" can keep its side-by-side layout
        if file_name.endswith(".sublime-settings"):
            return

        self._placed.add(view.id())

        target = target_group_index(window)
        group, _ = window.get_view_index(view)
        if group < 0 or group == target:
            return

        # The file is already open in the target group: drop the duplicate that
        # Sublime just opened and focus the existing tab instead.
        existing = next(
            (
                v
                for v in window.views_in_group(target)
                if v.id() != view.id() and v.file_name() == file_name
            ),
            None,
        )
        if existing is not None:
            self._moving = True
            self._placed.discard(view.id())
            view.close()
            sublime.set_timeout(
                lambda: self.focus_in_target_group(window, existing, target), 0
            )
            return

        self._moving = True
        try:
            index = len(window.views_in_group(target))
            window.set_view_index(view, target, index)
        except Exception:
            self._moving = False
            raise

        sublime.set_timeout(
            lambda: self.focus_in_target_group(window, view, target), 0
        )

    def focus_in_target_group(self, window, view, target):
        try:
            if view.is_valid() and view.window() is not None:
                window.focus_view(view)
                window.focus_group(target)
        finally:
            sublime.set_timeout(self.release, 50)

    def release(self):
        self._moving = False


class ForceGroupToggleCommand(sublime_plugin.ApplicationCommand):
    def run(self):
        settings = get_settings()
        enabled = not settings.get("enabled", True)
        settings.set("enabled", enabled)
        sublime.save_settings(SETTINGS_FILE)
        sublime.status_message("Force Group: %s" % ("on" if enabled else "off"))
