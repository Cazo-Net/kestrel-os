# Valcon Recon

A dashboard for authorised tests of a company's attack surface. Choose a client, press **Start scan**, and the
domains, hosts, open ports and reported issues appear on one live map. Then confirm issues and create a PDF report.

Use it only on systems that you have written permission to test.

## How a scan goes

1. **Look up.** Subfinder asks public sources for the approved domains' names, and dnsx looks up their addresses with
   the system's DNS servers. Nothing connects to the client's systems.
2. **Your approval.** Recon lists the hosts it would test and what each step does. You choose the hosts, the depth and
   the speed. Nothing goes further without your yes.
3. **Test.** The chosen names are looked up once more, and one that now points somewhere not approved is left out. Naabu finds open ports, fingerprintx names the services, httpx describes the web servers, and Nuclei
   checks for known weaknesses.
4. **Confirm.** A reported issue is a lead. It goes in the report only after you say that you checked it.
5. **Report.** Press **Report** once. Recon writes a summary from the records, makes the PDF on this computer and opens it.
   You can then change the summary, or add your name and logo, and create it again. Read it before you send it.

## What the code enforces

- A target is checked against the client's `scope.toml` before every command, and the file is read again each time.
- A name that points to an excluded address is not tested. Nor is one that points to a private address, unless the scope
  lists that address.
- Checks that Nuclei tags as able to crash a service, guess passwords or try default logins are always left out, and
  so are its public callback servers.
- Each client has a separate workspace. A scan runs in a sandbox that holds the programs, its own list of targets and a
  home folder for this client. It cannot see other clients, your files or the findings. A program that gets one of your
  keys starts with an empty home folder.
- Text from scanned systems is shown as plain text, never as HTML.

The scope, action log and findings are the ones that [Valcon AI](../ai/README.md) uses, so both work on the same folder,
`~/engagements/NAME`. They are not encrypted; use full-disk encryption on the computer.

**Explain in plain language** gives the facts of one issue to the local model. It has no tools and no network. It can be wrong.

**Scan with CAZO EASM** asks CAZO's servers to scan the domain and adds their findings to the map. It asks each time, and sends
only the domain's name. It is offered only when the client approved the domain with all its subdomains and excluded none,
because the server cannot be given exceptions. Nothing found on this computer is uploaded.

## Client mode

A sealed workspace for each client, so that the files of two clients never mix. Open **Client mode** from the launcher
and choose a client, or run `valcon-client NAME`. A virtual desktop with the client's name opens. The terminal, browser
and files that you start there belong to this client only.

- **Its own home folder.** Downloads, browser logins, history and settings stay in `~/engagements/NAME/home`.
- **The client's records are at `~/client`.** They can only be read there, except `~/client/work`. **Add files** copies
  files of yours to `~/client/inbox`.
- **Recon, the assistant and the vault** open for the same client, but outside the seal. They keep their own
  sandboxes, checks and approvals.
- **Close workspace** ends every program in it, removes the virtual desktop and clears the clipboard and its history.
  The files are kept. Nothing of it runs in the background afterwards.

Several clients can be open at once. Each has its own window.

### What the seal protects against

- Saving or uploading one client's file for another by mistake, and one client's cookies, logins or history showing up
  in another's browser.
- A program that was taken over, for example by a page that you test. It cannot read other clients' files, your own
  files or your keys. It cannot see or stop other programs, watch the screen, type into other windows, or read
  the clipboard unless you are using its window. It cannot change the scope, the log or the findings.

### What it does not protect against

- **It is not a virtual machine.** All workspaces share the Linux kernel, and a flaw in it can open the seal. To run
  malware, use a virtual machine.
- **The network is shared.** A program can reach services on this computer, including one that another workspace
  has opened on `127.0.0.1`, and everything else that you can reach. All clients see the same IP address.
- **The approved targets are not enforced** in the terminal and the browser. Only Recon and the assistant check them.
- **The files are not encrypted.** Programs outside the workspace, and anyone with the unlocked disk, can read them.
  Use full-disk encryption.
- **What you copy and paste yourself.** With two workspaces open, text copied in one can be pasted in the other.
- **What you leave in it.** A program that was taken over can hide something in the client's home folder that runs
  the next time this client is opened. It stays inside the seal.

### Limits

- `sudo` does not work in a workspace, so tools that need root, such as packet captures and raw scans, run outside it.
- Programs that need X11, such as ZAP and Burp Suite, do not open in it.
- There is no sound, and no notifications outside the browser's window.
- Screenshots taken with the desktop's own tool are saved in your Pictures folder, not with the client.

### How it is built

`sealed.py` starts one [bubblewrap](https://github.com/containers/bubblewrap) sandbox for each open workspace, with its own files, processes,
temporary folder and D-Bus. Landlock closes a side door, sockets that have a name but no file. `screen.py`
stands between the workspace and KWin and passes on only what a program needs to show windows, because KWin lets every
program read the clipboard. If any of these cannot start, the workspace does not open.

## Build

    sudo TOOLS=1 AI=1 RECON=1 ../build.sh

`TOOLS=1` adds the scan tools. Without them, a step says that its tool is not installed. Without `AI=1` there are no explanations.

## Test

    python3 tests/test_recon.py          # rules, isolation, window and report; no scanners needed
    python3 tests/test_client.py         # attacks on a client's workspace, from the inside
    tests/company_test.py                # real scanners against a made-up company in a sealed container
    ../tests/recon_test.py               # boots an image built with RECON=1 in QEMU
    ../tests/client_test.py              # the same for Client mode

The top of `company_test.py` says how to start the container.

## Known gaps

- Quick checks at 50 requests a second need several minutes for each host. The full set takes hours.
- One approved network can have at most 1,024 addresses. Split a larger one in `scope.toml`.
- UDP ports are not scanned.
- Names are looked up again when you approve, not before each tool. One that starts to point elsewhere during the test
  is not noticed.
- CAZO EASM scans are tested with a fake server only.
