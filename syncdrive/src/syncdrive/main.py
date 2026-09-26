# SPDX-License-Identifier: GPL-3.0-or-later
"""Application entry point."""

import sys
from gettext import gettext as _

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, Gtk  # noqa: E402

from .store import Store  # noqa: E402
from .window import SyncDriveWindow  # noqa: E402

APP_ID = "io.github.paulooduarte.SyncDrive"


class SyncDriveApplication(Adw.Application):
    def __init__(self, version):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.version = version
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("win.new-job", ["<Control>n"])

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_a: self._quit())
        self.add_action(quit_action)

        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self._on_about)
        self.add_action(about)

    def do_activate(self):
        window = self.props.active_window
        if not window:
            window = SyncDriveWindow(self, Store())
        window.present()

    def _quit(self):
        window = self.props.active_window
        if window:
            window.close()
        self.quit()

    def _on_about(self, *_args):
        about = Adw.AboutDialog(
            application_name="SyncDrive",
            application_icon=APP_ID,
            developer_name="Paulo Duarte",
            version=self.version,
            website="https://github.com/paulooduarte/SyncDrive",
            issue_url="https://github.com/paulooduarte/SyncDrive/issues",
            license_type=Gtk.License.GPL_3_0,
            comments=_(
                "Keep folders in sync between Google Drive and OneDrive.\n\n"
                "SyncDrive is not affiliated with Google or Microsoft."
            ),
        )
        about.add_credit_section(_("Powered by"), ["rclone https://rclone.org"])
        about.present(self.props.active_window)


def main(version):
    app = SyncDriveApplication(version)
    return app.run(sys.argv)
