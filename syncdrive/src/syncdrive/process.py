# SPDX-License-Identifier: GPL-3.0-or-later
"""Run a subprocess asynchronously and stream its output line by line."""

import signal

from gi.repository import Gio, GLib


class Process:
    """Spawn argv and call on_line(str) per output line, then on_exit(code).

    on_exit receives the exit code, or None if the process was killed by a
    signal or could not be started. It is only called after all output was
    delivered.
    """

    def __init__(self, argv, on_line, on_exit):
        self._on_line = on_line
        self._on_exit = on_exit
        self._eof = False
        self._exited = False
        self._code = None
        self.cancelled = False
        self._cancellable = Gio.Cancellable()
        try:
            self._proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE,
            )
        except GLib.Error as error:
            self._proc = None
            GLib.idle_add(self._fail, error.message)
            return
        self._stream = Gio.DataInputStream.new(self._proc.get_stdout_pipe())
        self._read_next()
        self._proc.wait_async(self._cancellable, self._on_wait)

    def _fail(self, message):
        self._on_line(message)
        self._on_exit(None)
        return GLib.SOURCE_REMOVE

    def _read_next(self):
        self._stream.read_line_async(GLib.PRIORITY_DEFAULT, self._cancellable, self._on_read)

    def _on_read(self, stream, result):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if line is None:
            self._eof = True
            self._maybe_finish()
            return
        self._on_line(line)
        self._read_next()

    def _on_wait(self, proc, result):
        try:
            proc.wait_finish(result)
            if proc.get_if_exited():
                self._code = proc.get_exit_status()
        except GLib.Error:
            self._code = None
        self._exited = True
        self._maybe_finish()

    def _maybe_finish(self):
        if self._eof and self._exited:
            self._on_exit(self._code)

    def cancel(self):
        if self._proc is not None and not self._exited:
            self.cancelled = True
            self._proc.send_signal(signal.SIGINT)
