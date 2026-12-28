# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window."""

import os
import subprocess
from datetime import datetime
from gettext import gettext as _

from gi.repository import Adw, Gio, GLib, Gtk

from . import rclone
from .process import Process
from .store import Job

MODE_LABELS = {
    "copy": lambda: _("Copy"),
    "sync": lambda: _("Mirror"),
    "bisync": lambda: _("Two-way"),
}

MODE_DESCRIPTIONS = {
    "copy": lambda: _("New and changed files are copied. Nothing is deleted."),
    "sync": lambda: _(
        "The destination becomes identical to the source. Files missing from the source are deleted from the destination."
    ),
    "bisync": lambda: _("Changes on either side are applied to the other, including deletions."),
}

MAX_LOG_LINES = 2000


class SyncDriveWindow(Adw.ApplicationWindow):
    def __init__(self, app, store):
        super().__init__(application=app, title="SyncDrive")
        self.set_default_size(720, 860)
        self.store = store
        self.rclone = rclone.find_rclone()
        self.connected = set()
        self.account_rows = {}
        self.auth_process = None
        self.auth_remote = None
        self.job_process = None
        self.running_job = None
        self.queue = []
        self.job_rows = []
        self.auto_source = None

        self._build_ui()
        self._install_actions()
        self.refresh_accounts()
        self.refresh_jobs()
        self._schedule_auto_sync()
        self.connect("close-request", self._on_close_request)

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()

        add_button = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("New Sync Job"))
        add_button.set_action_name("win.new-job")
        header.pack_start(add_button)

        menu = Gio.Menu()
        menu.append(_("Sync All Jobs"), "win.run-all")
        menu.append(_("About SyncDrive"), "app.about")
        header.pack_end(
            Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text=_("Main Menu"), primary=True)
        )
        view.add_top_bar(header)

        page = Adw.PreferencesPage()

        if not self.rclone:
            banner_group = Adw.PreferencesGroup()
            row = Adw.ActionRow(
                title=_("rclone was not found"), subtitle=_("SyncDrive needs rclone to talk to your cloud accounts.")
            )
            row.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic"))
            banner_group.add(row)
            page.add(banner_group)

        # Accounts
        accounts = Adw.PreferencesGroup(
            title=_("Accounts"),
            description=_("Authorization happens in your web browser. SyncDrive never sees your password."),
        )
        for remote, (_backend, name) in rclone.REMOTES.items():
            row = Adw.ActionRow(title=name)
            button = Gtk.Button(valign=Gtk.Align.CENTER)
            button.connect("clicked", self._on_account_button, remote)
            row.add_suffix(button)
            row.button = button
            accounts.add(row)
            self.account_rows[remote] = row
        page.add(accounts)

        # Jobs
        self.jobs_group = Adw.PreferencesGroup(title=_("Sync Jobs"))
        run_all = Gtk.Button(label=_("Sync All"), valign=Gtk.Align.CENTER, action_name="win.run-all")
        run_all.add_css_class("flat")
        self.jobs_group.set_header_suffix(run_all)
        self.empty_row = Adw.ActionRow(
            title=_("No sync jobs yet"),
            subtitle=_("Connect both accounts, then add a job with the + button."),
        )
        self.empty_row.add_prefix(Gtk.Image(icon_name="folder-symbolic"))
        page.add(self.jobs_group)

        # Automatic sync
        auto = Adw.PreferencesGroup(title=_("Automatic Sync"))
        self.auto_row = Adw.SwitchRow(
            title=_("Sync Automatically"),
            subtitle=_("Run all jobs periodically while SyncDrive is open"),
            active=self.store.settings.auto_sync,
        )
        self.auto_row.connect("notify::active", self._on_auto_changed)
        auto.add(self.auto_row)
        self.interval_row = Adw.SpinRow.new_with_range(5, 1440, 5)
        self.interval_row.set_title(_("Interval in Minutes"))
        self.interval_row.set_value(self.store.settings.interval_minutes)
        self.interval_row.connect("notify::value", self._on_auto_changed)
        auto.add(self.interval_row)
        page.add(auto)

        # Activity
        activity = Adw.PreferencesGroup(title=_("Activity"))
        self.stop_button = Gtk.Button(label=_("Stop"), valign=Gtk.Align.CENTER, visible=False)
        self.stop_button.add_css_class("destructive-action")
        self.stop_button.connect("clicked", lambda *_a: self.stop_jobs())
        activity.set_header_suffix(self.stop_button)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.status_label = Gtk.Label(label=_("Idle"), xalign=0, wrap=True)
        self.status_label.add_css_class("heading")
        self.detail_label = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.detail_label.add_css_class("dim-label")
        self.detail_label.add_css_class("numeric")
        self.progress = Gtk.ProgressBar(visible=False)

        self.log_buffer = Gtk.TextBuffer()
        log_view = Gtk.TextView(
            buffer=self.log_buffer,
            editable=False,
            cursor_visible=False,
            monospace=True,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            top_margin=8,
            bottom_margin=8,
            left_margin=8,
            right_margin=8,
        )
        self.log_scroller = Gtk.ScrolledWindow(child=log_view, min_content_height=180, vexpand=True)
        self.log_scroller.add_css_class("card")
        expander = Gtk.Expander(label=_("Details"), child=self.log_scroller)

        box.append(self.status_label)
        box.append(self.detail_label)
        box.append(self.progress)
        box.append(expander)
        activity.add(box)
        page.add(activity)

        view.set_content(page)
        self.toasts.set_child(view)
        self.set_content(self.toasts)

    def _install_actions(self):
        def add(name, callback, param=None):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new(param) if param else None)
            action.connect("activate", callback)
            self.add_action(action)
            return action

        self.new_job_action = add("new-job", lambda *_a: self.edit_job(None))
        self.run_all_action = add("run-all", lambda *_a: self.run_all())
        add("run-job", lambda _a, p: self.enqueue(p.get_string(), False), "s")
        add("simulate-job", lambda _a, p: self.enqueue(p.get_string(), True), "s")
        add("edit-job", lambda _a, p: self.edit_job(self.store.get(p.get_string())), "s")
        add("delete-job", lambda _a, p: self.confirm_delete(p.get_string()), "s")

    def toast(self, message, button=None, callback=None):
        toast = Adw.Toast(title=message, timeout=5)
        if button:
            toast.set_button_label(button)
            toast.connect("button-clicked", lambda *_a: callback())
        self.toasts.add_toast(toast)

    # ------------------------------------------------------------ accounts

    def refresh_accounts(self):
        self.connected = set()
        if self.rclone and os.path.exists(self.store.rclone_config):
            try:
                result = subprocess.run(
                    rclone.list_remotes_command(self.rclone, self.store.rclone_config),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.connected = rclone.parse_remotes(result.stdout) & set(rclone.REMOTES)
            except (OSError, subprocess.SubprocessError):
                pass

        for remote, row in self.account_rows.items():
            button = row.button
            for css in ("suggested-action", "destructive-action"):
                button.remove_css_class(css)
            button.set_sensitive(bool(self.rclone))
            if remote == self.auth_remote:
                row.set_subtitle(_("Waiting for authorization in your web browser…"))
                button.set_label(_("Cancel"))
            elif remote in self.connected:
                row.set_subtitle(_("Connected"))
                button.set_label(_("Disconnect"))
                self._load_usage(remote)
            else:
                row.set_subtitle(_("Not connected"))
                button.set_label(_("Connect"))
                button.add_css_class("suggested-action")
                button.set_sensitive(bool(self.rclone) and self.auth_remote is None)
        self._update_sensitivity()

    def _load_usage(self, remote):
        def on_line(line):
            output.append(line)

        def on_exit(code):
            info = rclone.parse_about("\n".join(output)) if code == 0 else None
            row = self.account_rows[remote]
            if info and info.get("total") and remote in self.connected:
                row.set_subtitle(
                    _("Connected · {used} of {total} used").format(
                        used=rclone.format_bytes(info.get("used") or 0),
                        total=rclone.format_bytes(info["total"]),
                    )
                )

        output = []
        Process(rclone.about_command(self.rclone, self.store.rclone_config, remote), on_line, on_exit)

    def _on_account_button(self, _button, remote):
        if remote == self.auth_remote:
            self.auth_process.cancel()
        elif remote in self.connected:
            self._confirm_disconnect(remote)
        else:
            self._authorize(remote)

    def _authorize(self, remote):
        os.makedirs(self.store.config_dir, exist_ok=True)
        self.auth_remote = remote
        self.auth_url = None
        name = rclone.REMOTES[remote][1]
        self.log(_("Connecting to {name}…").format(name=name))

        def on_line(line):
            self.log(line)
            url = rclone.find_auth_url(line)
            if url and not self.auth_url:
                self.auth_url = url
                self.toast(
                    _("Browser did not open?"),
                    _("Open Link"),
                    lambda: Gtk.UriLauncher(uri=url).launch(self, None, None),
                )

        def on_exit(code):
            cancelled = self.auth_process.cancelled
            self.auth_process = None
            self.auth_remote = None
            self.refresh_accounts()
            if remote in self.connected:
                self.toast(_("{name} connected").format(name=name))
            elif not cancelled:
                self.toast(_("Could not connect to {name}").format(name=name))

        self.auth_process = Process(
            rclone.authorize_command(self.rclone, self.store.rclone_config, remote), on_line, on_exit
        )
        self.refresh_accounts()

    def _confirm_disconnect(self, remote):
        name = rclone.REMOTES[remote][1]
        dialog = Adw.AlertDialog(
            heading=_("Disconnect {name}?").format(name=name),
            body=_(
                "Sync jobs that use this account will stop working until you connect it again. Your files are not touched."
            ),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("disconnect", _("Disconnect"))
        dialog.set_response_appearance("disconnect", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_response(_dialog, response):
            if response != "disconnect":
                return
            subprocess.run(
                rclone.delete_remote_command(self.rclone, self.store.rclone_config, remote),
                capture_output=True,
                timeout=10,
            )
            self.refresh_accounts()

        dialog.connect("response", on_response)
        dialog.present(self)

    # ---------------------------------------------------------------- jobs

    def refresh_jobs(self):
        for row in self.job_rows:
            self.jobs_group.remove(row)
        self.job_rows = []

        if not self.store.jobs:
            self.jobs_group.add(self.empty_row)
            self.job_rows.append(self.empty_row)

        for job in self.store.jobs:
            row = Adw.ActionRow(title=GLib.markup_escape_text(job.name), subtitle_lines=3)
            subtitle = "{src} → {dst}\n{mode}".format(
                src=rclone.display_path(job.source_remote, job.source_path),
                dst=rclone.display_path(job.dest_remote, job.dest_path),
                mode=MODE_LABELS[job.mode](),
            )
            if job.last_run:
                subtitle += " · " + _("Last run: {when} ({result})").format(when=job.last_run, result=job.last_result)
            row.set_subtitle(GLib.markup_escape_text(subtitle))

            run = Gtk.Button(
                icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Sync Now")
            )
            run.add_css_class("flat")
            run.set_action_name("win.run-job")
            run.set_action_target_value(GLib.Variant.new_string(job.id))
            row.add_suffix(run)

            menu = Gio.Menu()
            for label, action in (
                (_("Simulate"), "win.simulate-job"),
                (_("Edit"), "win.edit-job"),
                (_("Delete"), "win.delete-job"),
            ):
                item = Gio.MenuItem.new(label, None)
                item.set_action_and_target_value(action, GLib.Variant.new_string(job.id))
                menu.append_item(item)
            more = Gtk.MenuButton(
                icon_name="view-more-symbolic", menu_model=menu, valign=Gtk.Align.CENTER, tooltip_text=_("More")
            )
            more.add_css_class("flat")
            row.add_suffix(more)

            self.jobs_group.add(row)
            self.job_rows.append(row)
        self._update_sensitivity()

    def _update_sensitivity(self):
        ready = bool(self.rclone) and set(rclone.REMOTES) <= self.connected
        self.run_all_action.set_enabled(ready and bool(self.store.jobs))
        for name in ("run-job", "simulate-job"):
            self.lookup_action(name).set_enabled(ready)

    def edit_job(self, job):
        is_new = job is None
        job = job or Job(name="")
        remotes = list(rclone.REMOTES)

        dialog = Adw.AlertDialog(heading=_("New Sync Job") if is_new else _("Edit Sync Job"))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("save", _("Save"))
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("save")
        dialog.set_close_response("cancel")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        general = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        general.add_css_class("boxed-list")
        name_row = Adw.EntryRow(title=_("Name"), text=job.name)
        general.append(name_row)

        def remote_combo(title, selected):
            names = Gtk.StringList.new([rclone.REMOTES[r][1] for r in remotes])
            row = Adw.ComboRow(title=title, model=names, selected=remotes.index(selected))
            return row

        src_remote = remote_combo(_("From"), job.source_remote)
        src_path = Adw.EntryRow(title=_("Folder (empty for everything)"), text=job.source_path)
        dst_remote = remote_combo(_("To"), job.dest_remote)
        dst_path = Adw.EntryRow(title=_("Folder (empty for everything)"), text=job.dest_path)
        for row in (src_remote, src_path, dst_remote, dst_path):
            general.append(row)

        def on_src_changed(*_a):
            # Keep the destination on the other account by default.
            if dst_remote.get_selected() == src_remote.get_selected():
                dst_remote.set_selected(1 - src_remote.get_selected())

        src_remote.connect("notify::selected", on_src_changed)

        modes = list(rclone.MODES)
        mode_row = Adw.ComboRow(
            title=_("Mode"),
            model=Gtk.StringList.new([MODE_LABELS[m]() for m in modes]),
            selected=modes.index(job.mode),
        )
        mode_help = Gtk.Label(xalign=0, wrap=True, max_width_chars=40)
        mode_help.add_css_class("dim-label")
        mode_help.add_css_class("caption")

        def on_mode_changed(*_a):
            mode_help.set_label(MODE_DESCRIPTIONS[modes[mode_row.get_selected()]]())

        mode_row.connect("notify::selected", on_mode_changed)
        on_mode_changed()
        general.append(mode_row)

        box.append(general)
        box.append(mode_help)
        dialog.set_extra_child(box)

        def build():
            return Job(
                id=job.id,
                name=name_row.get_text().strip(),
                source_remote=remotes[src_remote.get_selected()],
                source_path=src_path.get_text().strip().strip("/"),
                dest_remote=remotes[dst_remote.get_selected()],
                dest_path=dst_path.get_text().strip().strip("/"),
                mode=modes[mode_row.get_selected()],
                bisync_ready=job.bisync_ready,
                last_run=job.last_run,
                last_result=job.last_result,
            )

        def on_response(_dialog, response):
            if response != "save":
                return
            new = build()
            error = new.validate()
            if error:
                messages = {
                    "name": _("Give the job a name."),
                    "remote": _("Choose an account."),
                    "same": _("Source and destination are the same folder."),
                    "overlap": _("Source and destination must not be inside each other."),
                }
                self.toast(messages.get(error, error))
                GLib.idle_add(lambda: self.edit_job(new) and False)
                return
            if (new.source_remote, new.source_path, new.dest_remote, new.dest_path, new.mode) != (
                job.source_remote,
                job.source_path,
                job.dest_remote,
                job.dest_path,
                job.mode,
            ):
                new.bisync_ready = False
            self.store.upsert(new)
            self.refresh_jobs()

        dialog.connect("response", on_response)
        dialog.present(self)

    def confirm_delete(self, job_id):
        job = self.store.get(job_id)
        if not job:
            return
        dialog = Adw.AlertDialog(
            heading=_("Delete “{name}”?").format(name=job.name),
            body=_("Only the job is removed. Files in your accounts are not touched."),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("delete", _("Delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_response(_dialog, response):
            if response == "delete":
                self.queue = [(i, d) for i, d in self.queue if i != job_id]
                self.store.remove(job_id)
                self.refresh_jobs()

        dialog.connect("response", on_response)
        dialog.present(self)

    # ------------------------------------------------------------- running

    def run_all(self):
        for job in self.store.jobs:
            self.enqueue(job.id, False)

    def enqueue(self, job_id, dry_run):
        if not set(rclone.REMOTES) <= self.connected:
            self.toast(_("Connect both accounts first."))
            return
        if (job_id, dry_run) in self.queue or (self.running_job and self.running_job == (job_id, dry_run)):
            return
        self.queue.append((job_id, dry_run))
        if self.job_process is None:
            self._start_next()

    def stop_jobs(self):
        self.queue = []
        if self.job_process:
            self.job_process.cancel()

    def _start_next(self):
        while self.queue:
            job_id, dry_run = self.queue.pop(0)
            job = self.store.get(job_id)
            if job:
                break
        else:
            self._set_running(False)
            return

        self.running_job = (job_id, dry_run)
        os.makedirs(self.store.bisync_workdir, exist_ok=True)
        steps = rclone.job_commands(self.rclone, self.store.rclone_config, job, dry_run, self.store.bisync_workdir)
        title = _("Simulating “{name}”…") if dry_run else _("Syncing “{name}”…")
        self.status_label.set_label(title.format(name=job.name))
        self.detail_label.set_label(_("Preparing…"))
        self.progress.set_fraction(0)
        self.errors = 0
        self._set_running(True)
        self.log("")
        self._run_step(job_id, dry_run, steps)

    def _run_step(self, job_id, dry_run, steps):
        argv, rest = steps[0], steps[1:]
        self.log("$ rclone " + " ".join(GLib.shell_quote(a) for a in argv[3:]))

        def on_exit(code):
            if code == 0 and rest and not self.job_process.cancelled:
                self._run_step(job_id, dry_run, rest)
            else:
                self._on_job_exit(job_id, dry_run, code)

        self.job_process = Process(argv, self._on_job_line, on_exit)

    def _set_running(self, running):
        self.stop_button.set_visible(running)
        self.progress.set_visible(running)
        self.detail_label.set_visible(running)
        if not running:
            self.running_job = None

    def _on_job_line(self, line):
        event = rclone.parse_log_line(line)
        if event is None:
            return
        if event["kind"] == "stats":
            fraction = rclone.stats_fraction(event)
            if fraction is None:
                self.progress.pulse()
            else:
                self.progress.set_fraction(fraction)
            self.errors = event["errors"]
            detail = _("{done} of {total} · {files} of {total_files} files · {speed}/s").format(
                done=rclone.format_bytes(event["bytes"]),
                total=rclone.format_bytes(event["total_bytes"]),
                files=event["transfers"],
                total_files=event["total_transfers"],
                speed=rclone.format_bytes(event["speed"]),
            )
            eta = rclone.format_eta(event["eta"])
            if eta:
                detail += " · " + _("{eta} left").format(eta=eta)
            self.detail_label.set_label(detail)
        elif event["kind"] == "log":
            if event["msg"]:
                self.log(f"[{event['level']}] {event['msg']}")
        else:
            self.log(event["msg"])

    def _on_job_exit(self, job_id, dry_run, code):
        process = self.job_process
        self.job_process = None
        job = self.store.get(job_id)

        if process.cancelled:
            result = _("stopped")
        elif code == 0:
            result = _("simulated") if dry_run else _("done")
        elif code == rclone.BISYNC_NEEDS_RESYNC and job and job.mode == "bisync":
            result = _("needs a full resync")
        else:
            result = _("failed")

        if job:
            if not dry_run:
                job.last_run = datetime.now().strftime("%Y-%m-%d %H:%M")
                job.last_result = result
                if job.mode == "bisync":
                    job.bisync_ready = code == 0
                self.store.upsert(job)
            self.status_label.set_label("{name}: {result}".format(name=job.name, result=result))
            if code not in (0, None) and not process.cancelled:
                self.toast(_("“{name}” {result}. See Details.").format(name=job.name, result=result))
        self.log(_("Finished: {result}").format(result=result))
        self.refresh_jobs()
        self._start_next()

    def log(self, text):
        buffer = self.log_buffer
        buffer.insert(buffer.get_end_iter(), text + "\n")
        lines = buffer.get_line_count()
        if lines > MAX_LOG_LINES:
            buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_line(lines - MAX_LOG_LINES)[1])
        adjustment = self.log_scroller.get_vadjustment()
        GLib.idle_add(lambda: adjustment.set_value(adjustment.get_upper()) and False)

    # --------------------------------------------------------- auto sync

    def _on_auto_changed(self, *_args):
        self.store.settings.auto_sync = self.auto_row.get_active()
        self.store.settings.interval_minutes = int(self.interval_row.get_value())
        self.store.save()
        self._schedule_auto_sync()

    def _schedule_auto_sync(self):
        if self.auto_source:
            GLib.source_remove(self.auto_source)
            self.auto_source = None
        self.interval_row.set_sensitive(self.store.settings.auto_sync)
        if self.store.settings.auto_sync:
            seconds = self.store.settings.interval_minutes * 60
            self.auto_source = GLib.timeout_add_seconds(seconds, self._on_auto_tick)

    def _on_auto_tick(self):
        if self.job_process is None and self.auth_process is None and set(rclone.REMOTES) <= self.connected:
            self.run_all()
        return GLib.SOURCE_CONTINUE

    def _on_close_request(self, *_args):
        if self.job_process:
            self.stop_jobs()
        if self.auth_process:
            self.auth_process.cancel()
        return False
