"""Puts bookmarks into the user's Firefox, through Firefox's own functions, while its window is closed.

Firefox runs for a few seconds without a window and without a network. It reads what to do as its
start-up configuration (AutoConfig), which only this one run can see: two files are laid over
Firefox's own inside bubblewrap. Firefox's remote control (Marionette) is no way to do this. It
leaves settings for tests behind in the user's profile, such as no Safe Browsing.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

BROWSER = Path("/usr/lib/firefox-esr")
SETTINGS = BROWSER / "defaults/pref/channel-prefs.js"
UNUSED = BROWSER / "pingsender"  # the configuration has to be a file in Firefox's folder, and this one isn't needed here
SCRIPT = """// the first line is never read
{
  const folder = Services.env.get("VALCON_MOVE");
  const work = async ({ IOUtils, URL }) => {
    const { PlacesUtils } = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
    const groups = await IOUtils.readJSON(folder + "/groups");
    const bar = PlacesUtils.bookmarks.toolbarGuid;
    const there = await PlacesUtils.promiseBookmarksTree(bar);
    const names = new Set((there.children || []).map(c => c.title));
    const count = n => n.children ? n.children.reduce((s, c) => s + count(c), 0) : 1;
    const node = n => n.children ? { type: PlacesUtils.bookmarks.TYPE_FOLDER, title: n.title, children: n.children.map(node) } : { title: n.title, url: n.url };
    const good = n => n.children ? { ...n, children: n.children.map(good).filter(c => c) } : URL.canParse(n.url) ? n : null;
    let added = 0;
    for (const g of groups.map(good)) {
      if (names.has(g.title) || !count(g)) continue;
      await PlacesUtils.bookmarks.insertTree({ guid: bar, children: [node(g)] });
      added += count(g);
    }
    const shown = "browser.toolbars.bookmarks.visibility";
    if (added && !Services.prefs.prefHasUserValue(shown)) Services.prefs.setStringPref(shown, "always");
    return { added };
  };
  // The window is there, and Firefox has put its own first bookmarks in: that replaces all others.
  const missing = new Set(["browser-delayed-startup-finished", "places-browser-init-complete"]);
  let window;
  const start = {
    observe(subject, topic) {
      window ??= subject;
      Services.obs.removeObserver(start, topic);
      missing.delete(topic);
      if (missing.size) return;
      work(window).catch(e => ({ error: String(e) })).then(answer => window.IOUtils.writeJSON(folder + "/answer", answer))
        .finally(() => Services.startup.quit(Services.startup.eForceQuit));
    },
  };
  missing.forEach(topic => Services.obs.addObserver(start, topic));
}
"""


class FirefoxError(Exception):
    pass


def running():
    return subprocess.run(["/usr/bin/pgrep", "-u", str(os.getuid()), "-x", "firefox-esr"], capture_output=True).returncode == 0


def put(groups):
    """Add these folders to the bookmarks bar, leaving out those that are there already. Returns how many bookmarks were added."""
    with tempfile.TemporaryDirectory(prefix="valcon-move-") as folder:
        folder = Path(folder)
        (folder / "groups").write_text(json.dumps(groups))
        (folder / "config").write_text(SCRIPT)
        (folder / "settings").write_text(SETTINGS.read_text() + f"""
pref("general.config.filename", "{UNUSED.name}");
pref("general.config.obscure_value", 0);
pref("general.config.sandbox_enabled", false);
""")
        command = ["/usr/bin/bwrap", "--dev-bind", "/", "/", "--ro-bind", str(folder / "settings"), str(SETTINGS), "--ro-bind", str(folder / "config"), str(UNUSED),
                   "--unshare-net", "--die-with-parent", "--setenv", "VALCON_MOVE", str(folder), "--setenv", "MOZ_CRASHREPORTER_DISABLE", "1",
                   "--", str(BROWSER / "firefox-esr"), "--headless"]
        try:
            subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
            answer = json.loads((folder / "answer").read_text())
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            raise FirefoxError("Firefox didn't answer.") from e
    if "added" not in answer:
        raise FirefoxError(answer.get("error") or "Firefox didn't take the bookmarks.")
    return answer["added"]
