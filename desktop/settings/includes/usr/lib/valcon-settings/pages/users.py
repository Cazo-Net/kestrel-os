"""People who use this computer. Passwords and new accounts are KDE's own page, which asks for the owner's password."""
import os
import pwd

from system import call, get_all, open_app, open_module
from widgets import Page, Row, button

ACCOUNTS = "org.freedesktop.Accounts"


def people():
    found = []
    for path in call(ACCOUNTS, "/org/freedesktop/Accounts", ACCOUNTS, "ListCachedUsers", system=True):
        user = get_all(ACCOUNTS, path, f"{ACCOUNTS}.User", system=True)
        if not user["SystemAccount"]:
            found.append(user)
    mine = os.getuid()
    if not any(user["Uid"] == mine for user in found):
        me = pwd.getpwuid(mine)
        found.append({"Uid": mine, "UserName": me.pw_name, "RealName": me.pw_gecos.split(",")[0], "AccountType": 0, "AutomaticLogin": False})
    return sorted(found, key=lambda user: (user["Uid"] != mine, user["Uid"]))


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
        card.row("Lock the screen now", "", button("Lock", lambda: self.do(lambda: open_app("loginctl", "lock-session"))), words="away")

    def load(self):
        return people()

    def show_state(self, state):
        rows = []
        for user in state:
            parts = [user["UserName"], "administrator" if user["AccountType"] == 1 else "standard account",
                     "you" if user["Uid"] == os.getuid() else "", "logs in without a password" if user.get("AutomaticLogin") else ""]
            rows.append(Row(user["RealName"] or user["UserName"], ", ".join(part for part in parts if part), icon="user"))
        self.list.replace_rows(rows)
