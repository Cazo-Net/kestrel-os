"""Run a command that takes minutes, and follow what it says."""
import re

from PySide6.QtCore import QProcess, Signal

# pkexec's answers when its password box was closed, or when the password was wrong.
REFUSED = (126, 127)


class Job(QProcess):
    """Runs command. See addon.py for the lines that tell how far it is."""
    said = Signal(str)  # any other line
    stepped = Signal(str)  # the title of the step that starts
    told = Signal(float, str)  # the share of the step that is done, and what happens now
    ended = Signal(int)  # the exit code, after everything it said

    def __init__(self, parent, command, secret=""):
        super().__init__(parent)
        self.command, self.secret = command, secret
        self.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.readyRead.connect(self.read)
        self.finished.connect(self.finish)
        self.errorOccurred.connect(lambda error: error == QProcess.ProcessError.FailedToStart and self.finish(127))

    def begin(self):
        self.start(self.command[0], self.command[1:])
        self.write(self.secret.encode())
        self.closeWriteChannel()

    def running(self):
        return self.state() != QProcess.ProcessState.NotRunning

    def read(self, rest=False):
        while self.canReadLine() or rest and self.bytesAvailable():
            line = bytes(self.readLine()).decode(errors="replace").rstrip("\r\n").rpartition("\r")[2]  # as a terminal shows it
            # While a driver is built, dkms prints dots, and progress lands on the same line.
            if progress := re.match(r"(.*)%% ([01](?:\.\d+)?) (.*)", line):
                line = progress[1].strip(".")
                self.told.emit(float(progress[2]), progress[3])
            if line.startswith("== "):
                self.stepped.emit(line[3:])
            elif line or not progress:
                self.said.emit(line)

    def finish(self, code, status=QProcess.ExitStatus.NormalExit):
        self.read(rest=True)
        self.ended.emit(code if status == QProcess.ExitStatus.NormalExit else 1)
