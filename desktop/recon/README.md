# Valcon Recon

A dashboard for authorised tests of a company's attack surface. Choose a client, press **Start scan**, and the
domains, hosts, open ports and reported issues appear on one live map. Then confirm issues and create a PDF report.

Use it only on systems that you have written permission to test.

## How a scan goes

1. **Look up.** Subfinder asks public sources for the approved domains' names, and dnsx looks up their addresses with
   the system's DNS servers. Nothing connects to the client's systems.
2. **Your approval.** Recon lists the hosts it would test and what each step does. You choose the hosts, the depth and
   the speed. Nothing goes further without your yes.
3. **Test.** The chosen names are looked up once more, and one that now points somewhere not approved is left out. Naabu finds open ports, httpx finds and describes the web servers, fingerprintx names the other services, and Nuclei
   checks for known weaknesses. The quick checks also look for databases, message brokers and screens that anyone can use without a login.
   When no program can name a service, the host's panel says what usually is on that port.
   The checks that try a list run first, by themselves, because a server's refusal would end them early otherwise.
   After the checks httpx asks for each front page once more. If a server slowed or blocked the scan, or stopped answering, Recon names it and says
   that the checks are not complete. Ask the client to let this computer through, or scan again with fewer requests a second. Recon never tries to get round a block.
4. **Confirm.** A reported issue is a lead. It goes in the report only after you say that you checked it.
   Then you write what is wrong, why it matters, how to repeat it and how to fix it. Valcon fills in what the scan knows.
5. **Report.** For a client, press **Report** once. Recon writes a summary from the records, makes the PDF on this computer and opens it.
   You can then change the summary, or add your name and logo, and create it again. Read it before you send it.

### The findings and the report

- **Add a finding of your own** is for what no scan reports. Its address must be in the scope too.
- A finding can be changed or taken out at any time: press **Report** and choose it. Its number, such as F2, stays the same in every
  version of the report, and no later finding gets the number of a removed one. Text that you have not saved waits in the form, and Valcon asks before it is lost.
- **Pictures** come from the client's `screenshots` folder, or from any file that you add. A sandbox opens them.
- The list of findings says what is still missing, and warns about passwords, keys and cookies in the text. Passwords in a
  scan's answer are replaced with stars before you see them, from the setting's name to the end of its line. This works from patterns, and they miss some forms.
  So before Recon makes the PDF, it shows every line with stars or with a word such as password, token or cookie, the lines below it, and the pictures, and waits
  until you tick **I checked this**. Later it asks only about what is new. It can't find a password that stands without any such word, or one in a picture.
- After the client's repairs, test again, open the finding and tick **Fixed. I tested it again**. The report then says what is still open.

The PDF has a summary for managers, the scope, each finding with its steps and proof, how it was tested, what the severities
mean, the limits, the hosts and the runs. CVE, CWE and CVSS values are those of the check's author. Valcon calculates none.

## What the code enforces

- A target is checked against the client's `scope.toml` before every command, and the file is read again each time.
- A name that points to an excluded address is not tested. Nor is one that points to a private address, unless the scope
  lists that address.
- Checks that Nuclei tags as able to crash a service, guess passwords or try default logins are always left out, and
  so are its public callback servers.
- Checks that are known to change something at the client are left out as well, also in a full scan. Signing in through a
  weakness counts as a change, because it leaves a session on the server. Nuclei has no tag for most of these checks, so
  `/usr/share/valcon-ai/checks-left-out.txt` names them, with what they do. Run one by hand if your client agrees to it.
- Checks that contact another company, for example to try a key that they found on the client's page, are left out too.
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
The window waits up to 470 minutes for the server. If the scan takes longer, or the wait is stopped, the server goes on with it:
the same panel then offers **Wait for that scan**, which starts no new one and adds its findings when they are there.

## Bug bounties

Open **Start a bug bounty** from the launcher, or run `valcon-recon --bounty`. It has three tabs: **Programs**, **My bounties**
and **Reports**. Choose a program in one of three ways:

- **Pick one of your programs.** Enter your API key for HackerOne or Bugcrowd once. Valcon lists your programs. You can search them, or
  show only those that pay, that you starred, that you reported to, or that are new. For the one you choose, it reads the scope,
  the rules, the rewards for each severity, the news and what the program doesn't reward.
- **Open the CSV file** that HackerOne offers on a program's scope page. This needs no key.
- **Paste the targets** of any other program, in scope and out of scope.

Valcon then shows what it read: what may be tested, what is never tested, and what it left out and why. Compare it with the
program's page. One button makes the workspace and opens it in Recon, or in Client mode. No scan starts by itself.

### How the scope is read

- **Out of scope always wins.** Host names are found even inside a sentence. Words that name no host, such as "all staging
  systems", are shown to you, because Valcon can't check them.
- **What is not plain is left out**, with the reason. Examples are a single page or port of a host, `api-*.example.com`, private
  addresses, and wildcards for shared domains such as `*.github.io`.
- **If one page of a host is out of scope, the whole host is left out**, because Recon tests whole hosts.
- **You decide** where a program lists `app.example.com` as in scope but `*.example.com` as out. It is not ticked for you.
- **Apps, source code and devices** are listed, and never scanned.

The program's rules stay beside the scope, with the lines about scanning, speed and headers first. Before the first connection
you must confirm that the rules allow automated scans. If you enter a header that the program asks for, httpx and Nuclei send
it. The number of requests a second that you enter is the most that you can set for a scan. It starts at
10, or lower if the rules name a lower number of requests per second or minute.

An API key is saved in `~/.config/valcon-recon/`, in a file that only your account can read. It is sent only to its own platform,
and scans and client workspaces can't see it.

### What is new

**My bounties** shows each program that you started, with its hosts, leads and drafts. **Look for changes** reads their scopes
again and says what was added or taken out. Nothing changes in your workspace until you take the new scope over. The findings
and the earlier scope are kept, and so is each target that you left out.

After a second scan, Recon shows what the one before it did not have: hosts, open ports, titles and leads. It compares only what
both scans looked for in the same way.

### Write and send the report

Open a lead and press **Write a report**, or start an empty one for a bug that you found by hand. Valcon fills in only what the scan
said. The steps and the impact are yours to write. While you write, it shows:

- what is still missing, including the questions that the program itself asks
- whether the target is in scope, and what the program pays for this severity
- what may get the report closed: a kind of bug that the program doesn't reward, a severity above its limit, or a report of yours
  that is much like this one
- cookies, tokens and keys in the text, which should be replaced with stars
- the report as the program will read it

**Send to HackerOne** submits it through your API key, after you have confirmed that you repeated the steps yourself. This is the only thing
that Valcon changes on a platform, and it never happens without that click. A report can't be sent twice by mistake: if the connection breaks
on the way, Valcon says that it doesn't know whether the report arrived, and asks you to look. Bugcrowd's API takes no reports yet. There, and
without a key, Valcon copies the text and opens the program's page. Pictures and videos are added on the platform's page.
The ones that you took in the program's sealed workspace can be ticked in the report, and Valcon then names them when it is time to add them.

**Reports** lists your drafts, and with a key what you have sent: its state, what waits for you, and what was paid.

Drafts are files in the program's workspace, in `reports/`. They stay on this computer until you send them.

## Client mode

A sealed workspace for each client, so that the files of two clients never mix. Open **Client mode** from the launcher
and choose a client, or run `valcon-client NAME`. A virtual desktop with the client's name opens. The terminal, browser
and files that you start there belong to this client only.

- **Its own home folder.** Downloads, browser logins, history and settings stay in `~/engagements/NAME/home`.
- **The client's records are at `~/client`.** They can only be read there, except `~/client/work`. **Add files** copies
  files of yours to `~/client/inbox`.
- **Screenshots and recordings** that you take on the client's desktop go to `~/engagements/NAME/screenshots`, not to your
  Pictures folder. In the workspace they are at `~/client/screenshots`. The log keeps the time and SHA-256 of each.
  **Screenshots** shows them and finds the text in them, such as an address or an error message.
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
- Valcon does not bring Burp Suite, its licence does not allow that. Its button appears once it is installed, from Valcon Store or with its maker's
  installer in your home folder or `/opt`. Its settings belong to one client, so Burp Suite Professional asks for its licence once for each.
- Caido, like Burp Suite, is not shipped with Valcon (its licence does not allow it). Its button appears once it is installed, from
  "Get Caido" in the tools menu. It runs natively on the workspace's own Wayland display, so it needs no X server.
- ZAP and Burp Suite listen on `127.0.0.1`, which the workspaces share. With two open, give the second one another port.
- There is no sound, and no notifications outside the browser's window.
- Until the workspace closes, a link to each of its screenshots stays in your Pictures folder, because Spectacle's message points there.
- The text in screenshots is read on this computer with Tesseract, in English. It reads other languages too once their package
  is installed, such as `tesseract-ocr-ara`. Long random strings and handwriting are often read wrong, so copied text is no proof.

### How it is built

`sealed.py` starts one [bubblewrap](https://github.com/containers/bubblewrap) sandbox for each open workspace, with its own files, processes,
temporary folder and D-Bus. Landlock closes a side door, sockets that have a name but no file. `screen.py`
stands between the workspace and KWin and passes on only what a program needs to show windows, because KWin lets every
program read the clipboard. If any of these cannot start, the workspace does not open.

`x11.py` is for programs that need the older X11 display, such as ZAP and Burp Suite. When the first one starts, it starts an X server
for this workspace alone, with [xwayland-satellite](https://github.com/Supreeeme/xwayland-satellite), which turns each of their windows into a normal one. `x11/` builds
that with two fixes: Java's text fields did not get the keyboard, and text copied in some older programs could not be pasted.

`shots.py` files the screenshots. `gallery.py` shows them: a sandbox of its own, without network, opens each picture and
hands back a small one and the text. Both are kept in `~/engagements/NAME/.screenshots` until the picture is deleted.

## Build

    sudo TOOLS=1 AI=1 RECON=1 ../build.sh

`TOOLS=1` adds the scan tools. Without them, a step says that its tool is not installed. Without `AI=1` there are no explanations.

## Test

    python3 tests/test_recon.py          # rules, isolation, window and report; no scanners needed
    python3 tests/test_bounty.py         # bug bounty scopes, and the two platforms played by a local server
    python3 tests/test_client.py         # attacks on a client's workspace, from the inside
    tests/company_test.py                # real scanners against a made-up company in a sealed container
    ../tests/recon_test.py               # boots an image built with RECON=1 in QEMU
    ../tests/client_test.py              # the same for Client mode

The top of `company_test.py` says how to start the container. With `--bounty` it starts from a program's scope file.

## Known gaps

- Quick checks at 50 requests a second need several minutes for each host. The full set takes hours.
- One approved network can have at most 1,024 addresses. Split a larger one in `scope.toml`.
- UDP ports are not scanned.
- FTP that lets anyone in as "anonymous" is named as FTP, but not reported: Nuclei files that check under default logins, which Recon leaves out.
- Nuclei's checks for open X11 and MQTT can miss one now and then, because two of its timers end at the same moment.
- Of a name with several addresses, Naabu scans one. An address that has a name is tested under that name, unless the scope lists the address itself.
- Names are looked up again when you approve, and every scanner is held to the addresses found then. One that starts to point
  elsewhere during the test is not followed, and not noticed.
- CAZO EASM scans are tested with a fake server only. They are not offered for bug bounty programs.
- Everything about HackerOne and Bugcrowd, sending a report too, is tested with a local server that answers as their references say, not with real accounts.
- fingerprintx can't send a program's header or limit its speed. So httpx finds the web servers first, with both, and
  fingerprintx only asks the other ports, one connection after the other. Below 10 requests a second it only tries what usually is on a port.
- For a program, Nuclei spreads its requests evenly over each second. httpx can send two seconds' worth within one, so it gets half the program's speed.
- When a program asks for a header, Nuclei leaves out the checks that can't send it: those that use plain TCP, WebSocket or JavaScript, those with a digest login, those that send a bare HTTP/1.0 request, and those that hide a second request in the first. It then only gets web servers, not other open ports.
