"""The valcon-ai command."""
import argparse
import datetime
import hashlib
import shlex
import sys
import termios
import threading
import urllib.request
from pathlib import Path

from . import config, look
from .chat import PERSONAL, Chat
from .engagement import Engagement
from .model import Model, ModelError
from .scope import ScopeError
from .text import clean, line

HOME = Path.home() / "engagements"
def say(text="", end="\n"):
    print(clean(text), end=end, flush=True)


def confirm(question):
    """Ask on the terminal. Only a typed yes counts, and not one typed before the question."""
    try:
        with open("/dev/tty", "r+b", buffering=0) as tty:
            termios.tcflush(tty, termios.TCIFLUSH)
            tty.write(f"{question} [y/N] ".encode())
            return tty.readline().decode(errors="replace").strip().lower() in ("y", "yes")
    except OSError:
        say("There is no terminal to ask on, so the answer is no.")
        return False
    except KeyboardInterrupt:
        say()
        return False


class Terminal:
    """The terminal front end for Chat."""

    def __init__(self):
        self.midline = False

    def stream(self, text):
        say(text, end="")
        self.midline = not text.endswith("\n")

    def say(self, text):
        if self.midline:
            say()
        self.midline = False
        say(text)

    def ran(self, what):
        self.say(f"[{line(what)}]")

    def can_undo(self, title):
        self.say('Type "undo" to go back.')

    def confirm(self, p):
        self.say(f"\n  {p.title}")
        for part in p.command.splitlines():
            say(f"    {part}")
        for label, text in p.rows:
            say(f"  {label}: {text}")
        return confirm(f"  {p.question}")


def warm(chat):
    try:
        chat.warm()
    except (ModelError, KeyboardInterrupt):
        pass  # the first question reports it


def command(chat, text):
    """Handle a /command. Returns False to leave the chat."""
    e, name = chat.engagement, text.split()[0]
    if name in ("/quit", "/exit"):
        return False
    if name == "/help":
        say("/scope      show the approved targets, and load changes to scope.toml\n"
            "/runs       list the commands that ran\n/findings   list the recorded findings\n"
            "/report     write a draft report\n/clear      forget this conversation\n/quit       leave")
    elif name == "/clear":
        chat.start()
        say("Conversation cleared.")
    elif name == "/runs":
        for r in chat.space.runs():
            say(f"  {r['run']}. {shlex.join(r['command'])} ({r['result']})")
    elif name not in ("/scope", "/findings", "/report"):
        say("Unknown command. Type /help.")
    elif not e:
        say("Open a client folder first: valcon-ai new NAME")
    elif name == "/scope":
        e.reload_scope()
        show_scope(e)
        chat.start()
        say("  The conversation starts again with this scope.")
    elif name == "/findings":
        for f in e.findings():
            say(f"  {f['severity']}: {f['title']} on {f['target']} (run {f['run']})")
    else:
        say(f"Draft written to {chat.report()}. Check every statement before you send it.")
    return True


def show_scope(e):
    s = e.scope
    say(f"  Client: {s.client}\n  Permission: {s.authorisation}\n  Targets: {', '.join(s.targets)}")
    if s.exclude:
        say(f"  Excluded: {', '.join(s.exclude)}")
    if s.start or s.end:
        say(f"  Dates: {s.start or 'any'} to {s.end or 'any'}")
    try:
        s.check_open()
    except ScopeError as err:
        say(f"  Nothing can run now: {err}")


def create(name, client, permission, targets, exclude, *dates):
    """Make a client folder from text that the user typed. The window uses this too."""
    name = name.strip()
    if not name or Path(name).name != name or name.startswith("."):
        raise ScopeError("Use a plain folder name, without slashes.")
    if not client.strip() or not permission.strip():
        raise ScopeError("The client name and the written permission are both needed.")
    if (HOME / name / "scope.toml").exists():
        raise ScopeError(f"{name} already has a scope. Edit {HOME / name / 'scope.toml'} to change it.")
    days = []
    for text in dates:
        try:
            days.append(datetime.date.fromisoformat(text.strip()) if text.strip() else None)
        except ValueError:
            raise ScopeError(f"{text!r} is not a date like 2027-01-31") from None
    return Engagement.create(HOME / name, client.strip(), permission.strip(), targets.split(), exclude.split(), *days)


def new(name):
    say("Enter only what the client has approved in writing.")
    return create(name, *(input(q) for q in (
        "Client name: ", "Reference or date of the written permission: ", "Approved targets, separated by spaces: ",
        "Excluded targets, if any: ", "First day of testing, as 2027-01-31, if any: ", "Last day of testing, if any: ")))


def model_command(args):
    known = config.models()
    if args.action == "list":
        for name, m in known.items():
            try:
                config.model_path(name)
                state = "installed"
            except config.ConfigError:
                state = f"{m['size'] / 1e9:.1f} GB to download"
            say(f"{name}: {m['title']}, for {m['memory']} GB of memory or more ({state})")
        return
    if args.name not in known:
        raise config.ConfigError(f"Choose from: {', '.join(known)}")
    m = known[args.name]
    folder = config.MODEL_DIRS[-1]
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / (m["file"] + ".part")
    say(f"Downloading {m['title']}, {m['size'] / 1e9:.1f} GB, from {m['url'].split('/')[2]}.")
    digest, done = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(m["url"], timeout=60) as r, open(part, "wb") as f:
            while block := r.read(1 << 20):
                digest.update(block)
                f.write(block)
                done += len(block)
                print(f"\r{done * 100 // m['size']}%", end="", flush=True)
        say()
        if digest.hexdigest() != m["sha256"]:
            raise config.ConfigError("The download does not match its checksum, so it was deleted.")
        part.rename(folder / m["file"])
    finally:
        part.unlink(missing_ok=True)
    say(f'Done. To use it, put this line in {config.USER}:\nmodel = "{args.name}"')


def look_command(args):
    """Change the look straight from the terminal. No model is needed for this."""
    if not look.available():
        raise ValueError("This system has no Valcon desktop to change.")
    changer = look.Look(PERSONAL)
    if args.action_name == "look" and not args.setting:
        say(f"Settings: {', '.join(look.settings())}\n{look.describe()}")
        return
    setting = "undo" if args.action_name == "undo" else args.setting
    change = changer.plan(setting, " ".join(getattr(args, "value", [])))
    changer.apply(change)
    say(f"Done: {change.title}")
    if setting not in ("undo", "settings"):
        say("Undo it with: valcon-ai undo")


def find_engagement(name):
    if name:
        for folder in (Path(name), HOME / name):
            if (folder / "scope.toml").is_file():
                return Engagement(folder)
        raise ScopeError(f"There is no client folder {name!r}. Make one with: valcon-ai new {name}")
    return Engagement(".") if Path("scope.toml").is_file() else None


def parse(argv):
    p = argparse.ArgumentParser(prog="valcon-ai", description="A local assistant for this system and for authorised security tests.")
    sub = p.add_subparsers(dest="action_name", metavar="COMMAND")
    c = sub.add_parser("chat", help="open a chat, in a client's folder if you name one (the default)")
    c.add_argument("client", nargs="?")
    c = sub.add_parser("window", help="open the assistant's window")
    c.add_argument("client", nargs="?")
    c = sub.add_parser("new", help="start a folder for a client, with the approved scope")
    c.add_argument("name")
    c = sub.add_parser("ask", help="answer one question and stop")
    c.add_argument("question", nargs="+")
    c = sub.add_parser("look", help="change the desktop's look, for example: valcon-ai look theme light")
    c.add_argument("setting", nargs="?")
    c.add_argument("value", nargs="*")
    sub.add_parser("undo", help="undo the last change of look")
    c = sub.add_parser("model", help="list the models, or download one")
    c.add_argument("action", nargs="?", choices=["list", "get"], default="list")
    c.add_argument("name", nargs="?")
    argv = argv or ["chat"]
    if argv[0] not in ("-h", "--help", *sub.choices):
        argv = ["chat", *argv]
    return p.parse_args(argv)


def main(argv=None):
    args = parse(sys.argv[1:] if argv is None else argv)
    try:
        settings = config.load()
        if args.action_name == "model":
            model_command(args)
            return 0
        if args.action_name in ("look", "undo"):
            look_command(args)
            return 0
        engagement = None
        if args.action_name == "new":
            engagement = new(args.name)
            say(f"Made {engagement.folder}")
        elif args.action_name in ("chat", "window"):
            engagement = find_engagement(args.client)
        if args.action_name == "window":
            from .window import main as window  # needs a display, which the other commands do not
            return window(settings, engagement)
        path = config.model_path(settings["model"])
        say(f"{settings['name']} is starting. It runs on this computer only.")
        with Model(path, settings, config.template_path(settings["model"])).wait() as model:
            chat = Chat(model, settings, Terminal(), engagement)
            if args.action_name == "ask":
                chat.ask(" ".join(args.question))
                say()
                return 0
            if engagement:
                show_scope(engagement)
            threading.Thread(target=warm, args=(chat,), daemon=True).start()
            say("Ask a question, or type /help.")
            while True:
                try:
                    text = input("\n> ").strip()
                except KeyboardInterrupt:
                    say()
                    continue
                if text.startswith("/"):
                    try:
                        if not command(chat, text):
                            return 0
                    except ScopeError as e:
                        say(line(e))
                elif text:
                    chat.ask(text)
                    say()
    except EOFError:
        say()
        return 0
    except KeyboardInterrupt:
        say()
        return 130
    except (config.ConfigError, ScopeError, ModelError, OSError, ValueError) as e:
        print(f"valcon-ai: {clean(str(e))}", file=sys.stderr)
        return 1
