"""valcon-inspect --self-test: check on this computer that the isolation holds."""
import json
import os
import shutil
import socket
import tempfile

import catalogue
import malware
import probes
import sandbox


def main():
    failed = 0

    def check(name, ok, detail=""):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail else ""))

    with tempfile.TemporaryDirectory() as d, socket.create_server(("127.0.0.1", 0)) as tcp, \
            socket.socket(socket.AF_UNIX) as unix:
        unix.bind(f"{d}/socket")
        unix.listen()
        target = f"{tcp.getsockname()[1]},{d}/socket,{os.getpid()}"
        # The inspected file is a program that works, so running it could succeed.
        shutil.copy(os.path.realpath("/usr/bin/python3"), f"{d}/program")
        snapshot = sandbox.Snapshot(f"{d}/program")
        try:
            for step, tried in (("probe-sandbox", probes.SANDBOX), ("probe-filter", {**probes.SANDBOX, **probes.FILTERED})):
                problem, result = sandbox.execute(step, snapshot, argument=target)
                escaped = result.get("escaped") if problem is None else None
                if escaped is None:
                    check(step, False, f"could not run ({problem})")
                    continue
                label = "Sandbox" if step == "probe-sandbox" else "Sandbox with system call filter"
                for name in tried:
                    check(f"{label} stops an attempt to {name}", name not in escaped)
            # The malware check's sandbox, with Python in place of ClamAV. It may write to its
            # own temporary folder and needs to load its libraries, which ClamAV does late.
            own = {"write to the temporary folder", "make memory executable"}
            with malware.call_filter() as f:
                problem, out, code = sandbox.launch(
                    malware.command(f.fileno(), "/usr/bin/python3", "-I", "-B", "/inspector/worker.py", "probe-malware", target,
                                    extra=("--ro-bind", sandbox.HERE, "/inspector"), database=d),
                    snapshot, 60, (f.fileno(),))
            escaped = json.loads(out)["escaped"] if problem is None and code == 0 else None
            if escaped is None:
                check("Malware sandbox", False, f"could not run ({problem or code})")
            else:
                for name in {**probes.SANDBOX, **probes.FILTERED}:
                    if name not in own:
                        check(f"Malware sandbox stops an attempt to {name}", name not in escaped)
            problem, _ = sandbox.execute("probe-memory", snapshot)
            check("Memory limit", problem == "memory", str(problem))
            problem, _ = sandbox.execute("probe-time", snapshot, seconds=2)
            check("Time limit", problem == "time", str(problem))
            problem, _ = sandbox.execute("probe-output", snapshot)
            check("Output limit", problem == "output", str(problem))
            problem, _ = sandbox.execute("probe-crash", snapshot)
            check("Crash is contained and reported", problem == "crash", str(problem))
            problem, result = sandbox.run_step("probe-lie", snapshot)
            check("Invented findings are discarded", problem == "output" and not result["findings"], str(problem))
            for step in ("identify", "content"):
                problem, _ = sandbox.run_step(step, snapshot)
                check(f"The check '{catalogue.CHECKS[step]}' runs", problem is None, problem or "")
        finally:
            snapshot.close()
    print("The isolation works." if not failed else f"{failed} checks failed. Do not rely on the Inspector here.")
    return 1 if failed else 0
