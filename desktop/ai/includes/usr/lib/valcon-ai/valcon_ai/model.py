"""Run the local model and talk to it.

llama-server runs only while the assistant is open. It listens on a socket file that only
this user can reach, in a sandbox with no network and no access to the user's files.
"""
import http.client
import json
import math
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from . import card

SERVER = "/usr/lib/valcon-ai/llama-server"
STALL = 300  # seconds of loading with no progress before giving up; a slow drive can take far longer in all


class ModelError(Exception):
    pass


SORT = "You sort questions that users type to the assistant of their computer. Answer with one word, yes or no."
CHECK = ("You check whether a text from the documentation of Valcon OS answers a user's question. Say yes only if the text tells the "
         "user what they asked for, or says that it is not possible. If the text is only about something similar, say no. "
         "Answer with one word, yes or no.")


class Connection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def resident(pid):
    """Memory in use, in bytes, by a process and everything it started."""
    total, found = 0, [str(pid)]
    while found:
        p = found.pop()
        try:
            found += Path(f"/proc/{p}/task/{p}/children").read_text().split()
            total += int(Path(f"/proc/{p}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, IndexError, ValueError):
            pass
    return total


def check_memory(size, now=None):
    """Say so before loading, instead of letting a small computer slow to a crawl. now is (available, total) in bytes."""
    if now is None:
        try:
            found = dict(row.split(":", 1) for row in Path("/proc/meminfo").read_text().splitlines())
            now = [int(found[name].split()[0]) * 1024 for name in ("MemAvailable", "MemTotal")]
        except (OSError, KeyError, ValueError):
            return  # the kernel does not say
    need = size * 188 // 100   # 4.7 GB in all was measured for the 2.5 GB model; the smaller one stayed under this share
    if size and now[0] < need:
        advice = ('Valcon AI is meant for computers with 8 GB or more, so give a virtual machine 8 GB. On a smaller '
                  'computer, get the light model in Settings, or "valcon-ai model get light" fetches a smaller model, and "valcon-ai model use light" switches to it.' if size > 2e9 else
                  "In a virtual machine, give it more memory.")
        raise ModelError(f"There is not enough free memory to start the model. It needs {need / 1e9:.1f} GB, and "
                         f"{now[0] / 1e9:.1f} GB of this computer's {now[1] / 1e9:.1f} GB is free. Close other programs. {advice}")


def physical_cores():
    cores = set()
    for cpu in os.sched_getaffinity(0):
        try:
            cores.add(Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text())
        except OSError:
            return os.cpu_count() or 1
    return len(cores) or 1


class Model:
    def __init__(self, path, config, template=None):
        self.config, self.active, self.stopped = config, None, False
        self.speed = 0.0  # tokens a second that the last answer was written at
        self.cut = False  # the last answer ran into its longest length
        self.size = Path(path).stat().st_size if Path(path).is_file() else 0
        check_memory(self.size)
        self.dir = tempfile.TemporaryDirectory(prefix="valcon-ai-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        self.socket = Path(self.dir.name) / "s.sock"
        self.log = open(Path(self.dir.name) / "server.log", "w+b")
        self.path, self.template, self.killed = Path(path).resolve(), template, False
        self.place = ""  # the graphics card it runs on, and how much of it
        self.note = ""   # why it runs on the processor although the graphics card is on, in one line
        self.on_card = False
        if config.get("graphics_card"):
            why = card.missing()
            self.on_card = not why
            self.note = why and f"The model runs on the processor. {why}"
        self.start()

    def start(self):
        self.proc = subprocess.Popen(self.command(self.path, self.template), stdin=subprocess.DEVNULL,
                                     stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True, env={})   # bubblewrap stays visible inside

    def command(self, path, template):
        bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
        if not bwrap:
            raise ModelError("bubblewrap is not installed, so the model cannot be isolated")
        threads = self.config["threads"] or physical_cores()
        return [bwrap, "--unshare-all", "--die-with-parent", "--clearenv", "--cap-drop", "ALL",
                "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--setenv", "HOME", "/tmp",
                "--ro-bind", str(path), "/model.gguf", "--bind", self.dir.name, "/run/valcon-ai",
                *(card.binds() if self.on_card else []),
                SERVER, "--host", "/run/valcon-ai/s.sock", "--model", "/model.gguf", "--alias", "valcon",
                "--ctx-size", str(self.config["context"]), "--parallel", "1", "--threads", str(threads),
                "--jinja", "--offline", "--load-mode", "none", "--no-slots", "--no-ui", "--cache-ram", "0",
                *(["--sleep-idle-seconds", str(self.config["free_memory"] * 60)] if self.config["free_memory"] else []),
                *(["--chat-template-file", str(template)] if template else []),
                *(card.OPTIONS if self.on_card else [])]

    def wait(self, progress=lambda percent: None):
        """Block until the model is loaded. If it does not start on the graphics card, it starts again on the processor."""
        if not self.on_card:
            return self.load(progress)
        try:
            self.load(progress)
        except ModelError:
            if self.killed:
                raise
            self.end()
            why = self.first_error()
            self.log.seek(0)
            self.log.truncate()
            self.socket.unlink(missing_ok=True)
            self.on_card = False
            self.note = f"The model did not start on the graphics card, so it runs on the processor. {why}".strip()
            self.start()
            if self.killed:   # halt() came between the two and ended the first one
                self.proc.kill()
            return self.load(progress)
        self.place, why = self.found_place()
        self.note = why and f"The model runs on the processor. {why}"
        return self

    def found_place(self):
        """Where llama-server put the model, from its log: (card and share, "") or ("", why not)."""
        log = Path(self.log.name).read_text(errors="replace")
        cards = re.findall(r"using device \S+ \((.+)\) \([^()]*\) - ", log)
        layers = re.findall(r"offloaded (\d+)/(\d+) layers", log)
        if not cards or not layers:
            return "", "The graphics card's driver has no Vulkan that it can use."
        done, all_ = layers[-1]
        if done == "0":
            return "", "The graphics card has too little free memory."
        return f"{' and '.join(dict.fromkeys(cards))}, with {done} of its {all_} layers", ""

    def first_error(self):
        """What went wrong first, as llama-server's log says it, in one line."""
        lines = [line for line in Path(self.log.name).read_text(errors="replace").splitlines() if line.strip()]
        errors = [line.split(" E ", 1)[1] for line in lines if re.match(r"[\d.]+ E ", line)]
        return " ".join((errors or lines[-1:] or [""])[0].split())[:200]

    def load(self, progress):
        """Wait for the server that was started, however long that takes while it still gets on."""
        most, end = 0, time.monotonic() + STALL
        while time.monotonic() < end:
            used = resident(self.proc.pid)
            if used > most + 8_000_000:
                most, end = used, time.monotonic() + STALL
                if self.size:
                    progress(min(99, used * 100 // self.size))
            if self.proc.poll() is not None:
                raise ModelError(f"The model could not start.\n{self.tail()}")
            try:
                c = Connection(self.socket, 5)
                c.request("GET", "/health")
                if c.getresponse().status == 200:
                    return self
            except OSError:
                pass
            time.sleep(0.2)
        raise ModelError("The model stopped loading and did not start.")

    def tail(self):
        self.log.flush()
        return Path(self.log.name).read_text(errors="replace")[-1500:]

    def chat(self, messages, tools=None, on_text=lambda s: None, max_tokens=1000, thinking=False):
        """Send a conversation. Returns (text, tool calls); on_text gets the text as it comes."""
        body = {"messages": messages, "stream": True, "max_tokens": max_tokens, "temperature": 0.3, "top_p": 0.9,
                "chat_template_kwargs": {"enable_thinking": thinking}}
        if tools:
            body |= {"tools": tools, "parallel_tool_calls": False}
        c = self.active = Connection(self.socket, 1800)
        self.stopped = self.cut = False
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
            r = c.getresponse()
            if r.status != 200:
                raise ModelError(f"The model refused the request: {r.read(1000).decode(errors='replace')}")
            text, calls = [], {}
            for raw in r:
                if not raw.startswith(b"data: ") or raw.strip() == b"data: [DONE]":
                    continue
                event = json.loads(raw[6:])
                if "error" in event:
                    raise ModelError(f"The model stopped: {event['error']}")
                self.speed = (event.get("timings") or {}).get("predicted_per_second") or self.speed
                for choice in event.get("choices", []):
                    self.cut = choice.get("finish_reason") == "length" or (self.cut and not choice.get("finish_reason"))
                    delta = choice.get("delta", {})
                    if delta.get("content"):
                        text.append(delta["content"])
                        on_text(delta["content"])
                    for part in delta.get("tool_calls") or []:
                        call = calls.setdefault(part.get("index", 0), {"name": "", "arguments": ""})
                        f = part.get("function", {})
                        call["name"] += f.get("name") or ""
                        call["arguments"] += f.get("arguments") or ""
            if self.stopped:  # a closed connection can also look like a normal end
                raise KeyboardInterrupt
            return "".join(text), [calls[i] for i in sorted(calls)]
        except (OSError, ValueError, http.client.HTTPException) as e:
            if self.stopped:
                raise KeyboardInterrupt from None
            raise ModelError(f"Lost contact with the model: {e}\n{self.tail()}") from e
        finally:
            self.active = None
            c.close()

    def fits(self, question, title, text):
        """How sure the model is that a text answers a question, from 0 to 1. A small model can check a text much better
        than it can retell one or choose among several. Takes about 2 seconds on 4 cores."""
        return self.yes(CHECK, f"Text: {title}\n{text[:1200]}\n\nQuestion: {question}\n\nDoes the text answer this question?")

    def means(self, question, asked):
        """How sure the model is that the answer to a question about the user's question is yes. Takes about a second."""
        return self.yes(SORT, f"The user typed: \"{question}\"\n\n{asked}")

    def yes(self, system, asked):
        """The probability that the model's next word is yes."""
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": asked}],
                "max_tokens": 1, "temperature": 0, "logprobs": True, "top_logprobs": 20, "chat_template_kwargs": {"enable_thinking": False}}
        c = self.active = Connection(self.socket, 600)
        self.stopped = False
        try:
            c.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
            said = json.loads(c.getresponse().read())["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
            return sum(math.exp(token["logprob"]) for token in said if token["token"].strip().lower() == "yes")
        except (OSError, ValueError, LookupError, TypeError, http.client.HTTPException):
            if self.stopped:
                raise KeyboardInterrupt from None
            return 0.0
        finally:
            self.active = None
            c.close()

    def stop(self):
        """End the answer in progress, from another thread. chat() raises KeyboardInterrupt."""
        c = self.active
        if c and c.sock:
            self.stopped = True
            try:
                c.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def halt(self):
        """End the model without waiting, from another thread. close() still has to follow."""
        self.stopped = self.killed = True   # killed: wait() doesn't start it again on the processor
        self.proc.terminate()

    def kill(self):
        """The same, for a model that doesn't end by itself."""
        self.killed = True
        self.proc.kill()

    def end(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def close(self):
        self.end()
        self.log.close()
        self.dir.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
