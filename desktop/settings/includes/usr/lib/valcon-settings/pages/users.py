"""People who use this computer. Passwords and new accounts are KDE's own page, which asks for the owner's password."""
import grp
import os
import pwd

from system import Failed, call, get_all, open_app, open_module
from widgets import Page, Row, button

ACCOUNTS = "org.freedesktop.Accounts"
READER = "net.reactivated.Fprint"


def people():
    found = []
    try:
        paths = call(ACCOUNTS, "/org/freedesktop/Accounts", ACCOUNTS, "ListCachedUsers", system=True)
    except Failed:      # then at least the user's own account
        paths = []
    for path in paths:
        user = get_all(ACCOUNTS, path, f"{ACCOUNTS}.User", system=True)
        if not user["SystemAccount"]:
            found.append(user)
    mine = os.getuid()
    if not any(user["Uid"] == mine for user in found):
        me = pwd.getpwuid(mine)
        found.append({"Uid": mine, "UserName": me.pw_name, "RealName": me.pw_gecos.split(",")[0],
                      "AccountType": int(grp.getgrnam("sudo").gr_gid in os.getgroups()), "AutomaticLogin": False})
    return sorted(found, key=lambda user: (user["Uid"] != mine, user["Uid"]))


def fingers():
    """How many of the user's fingers the fingerprint reader knows, or None without a reader."""
    try:
        reader = call(READER, "/net/reactivated/Fprint/Manager", f"{READER}.Manager", "GetDefaultDevice", system=True)
    except Failed:
        return None
    try:
        known = call(READER, reader, f"{READER}.Device", "ListEnrolledFingers", "s", pwd.getpwuid(os.getuid()).pw_name, system=True)
    except Failed:  # it says so when there are none
        return 0
    return len(known)


class Users(Page):
    name, title, icon = "users", "Users", "user-symbolic"
    also = ("accounts", "password")
    note = "Your name, picture and password, and other people's accounts."
    words = "account password login name picture avatar guest administrator"
    more = (("kcm_sddm", "Login screen and automatic login"), ("kcm_smserver", "Restore programs after login"))

    def build(self):
        self.list = self.card()
        card = self.card()
        card.row("Change accounts", "Add a person, change a name, picture or password.",
                 button("Open", lambda: self.do(lambda: open_module("kcm_users"))), words="add user new password picture")
        self.finger = card.row("Fingerprint", "", button("Open", lambda: self.do(lambda: open_module("kcm_users"))), words="finger biometric unlock reader")
        self.finger.set_available(False)
        card.row("Lock the screen now", "", button("Lock", lambda: self.do(lambda: open_app("loginctl", "lock-session"))), words="away")

    def load(self):
        return people(), fingers()

    def show_state(self, state):
        users, known = state
        self.finger.set_available(known is not None)
        if known is not None:
            self.finger.set_note("Unlock the screen with a finger. Your password still works, and you need it to log in." if not known else
                                 f"{known} finger{'s' if known > 1 else ''} can unlock the screen. Your password still works, and you need it to log in.")
        rows = []
        for user in users:
            parts = [user["UserName"], "administrator" if user["AccountType"] == 1 else "standard account",
                     "you" if user["Uid"] == os.getuid() else "", "logs in without a password" if user.get("AutomaticLogin") else ""]
            rows.append(Row(user["RealName"] or user["UserName"], ", ".join(part for part in parts if part), icon="user"))
        self.list.replace_rows(rows)
