// KWin runs this while the monitor shows its programs. It tells the monitor which processes have a window, now and each time that changes.
function tell(gone) {
    const pids = workspace.windowList().filter(w => w !== gone && !w.skipTaskbar && (w.normalWindow || w.dialog)).map(w => w.pid);
    callDBus("com.cazonet.valcon.monitor", "/Windows", "com.cazonet.valcon.Windows", "Tell", [...new Set(pids)].join(" "));
}
workspace.windowAdded.connect(() => tell());
workspace.windowRemoved.connect(tell);
tell();
