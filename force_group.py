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

    def on_activated(self, view):
        settings = get_settings()
        if self._moving or not settings.get("enabled", True):
            return
        if settings.get("allow_manual_move", True) and view.id() in self._placed:
            return
        sublime.set_timeout(lambda: self.move_to_target_group(view), 10)

    def on_close(self, view):
        self._placed.discard(view.id())

    def move_to_target_group(self, view):
        if self._moving or not view.is_valid():
            return

        window = view.window()
        if window is None or window.num_groups() < 2:
            return

        # Skip untitled buffers, widgets (find panel, agent panes, etc.)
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


# --- Image previews -------------------------------------------------------
# Image tabs fire no events the plugin API exposes (on_activated doesn't fire
# for them), so they are found by polling the window's sheets.

POLL_INTERVAL_MS = 100

_poll_token = None
_seeded = False
_seen_images = set()  # sheet ids already handled (for allow_manual_move)


def handle_image_sheet(window, sheet):
    """Move an image sheet into the target group (once, if allow_manual_move)."""
    settings = get_settings()
    if not _seeded:
        return
    if not (settings.get("enabled", True) and settings.get("move_images", True)):
        return
    if window.num_groups() < 2:
        return

    sid = sheet.id()
    if settings.get("allow_manual_move", True) and sid in _seen_images:
        return
    _seen_images.add(sid)

    target = target_group_index(window)
    group, _ = window.get_sheet_index(sheet)
    if group < 0 or group == target:
        return

    index = len(window.sheets_in_group(target))
    window.set_sheet_index(sheet, target, index)
    window.focus_sheet(sheet)
    window.focus_group(target)


def place_image_sheets():
    global _seeded
    image_sheet_cls = getattr(sublime, "ImageSheet", None)
    if image_sheet_cls is None:
        return

    current = set()
    for window in sublime.windows():
        for sheet in window.sheets():
            if not isinstance(sheet, image_sheet_cls):
                continue
            current.add(sheet.id())
            if not _seeded:
                # Images already open when the plugin loads stay where they are.
                _seen_images.add(sheet.id())
                continue
            handle_image_sheet(window, sheet)

    _seeded = True
    _seen_images.intersection_update(current)


def _poll(token):
    if token is not _poll_token:
        return  # plugin was reloaded or unloaded
    try:
        place_image_sheets()
    finally:
        sublime.set_timeout(lambda: _poll(token), POLL_INTERVAL_MS)


def plugin_loaded():
    global _poll_token, _seeded
    _poll_token = object()
    _seeded = False
    _seen_images.clear()
    _poll(_poll_token)


def plugin_unloaded():
    global _poll_token
    _poll_token = None


class ForceGroupToggleCommand(sublime_plugin.ApplicationCommand):
    def run(self):
        settings = get_settings()
        enabled = not settings.get("enabled", True)
        settings.set("enabled", enabled)
        sublime.save_settings(SETTINGS_FILE)
        sublime.status_message("Force Group: %s" % ("on" if enabled else "off"))
