# valcon

One command to control the whole system from the terminal.

    valcon                  everything it can do
    valcon status           updates, free space, firewall, and what needs you
    valcon update           install all updates
    valcon undo             the states before each update, and the way back to one
    valcon install gimp     install an app
    valcon security on      security mode
    valcon admin            a terminal as administrator ("Administrator Terminal" in the Start menu)
    valcon help WORD        more about one of them

It does little itself. Each word starts the Valcon program that already does the work, such as
`valcon-undo`. Nothing of it runs in the background. The Tab key completes the words.

## Administrator rights

- It runs as you. Only the one action that needs an administrator goes to `sudo`, and it says so first.
- It adds no rule to `sudo` or polkit, keeps no password, and calls programs by their full path.
- Programs for one person's own files or desktop refuse to run as root.
- Ctrl+C stops everything until the password is given. Afterwards it does not cut an installation in half.

## Add a word

Add a line to `TOOLS` in `valcon`: the word, what it does, what it does without an action, and the actions
that need root. The program is `/usr/bin/valcon-WORD`. A word is shown only where its program is installed.
Any other `/usr/bin/valcon-NAME` can be started as `valcon NAME` too. `valcon help NAME` only says that, and starts nothing:
many of these programs open a window whatever comes after their name.

## PowerShell

`valcon install powershell` adds Microsoft's PowerShell, for people who know it. Nothing in Valcon needs it.
Its package source can bring nothing but PowerShell, and `valcon remove powershell` takes both away.
While it is installed, updates are only installed when Microsoft's server can be reached too, as with every added source.

## valcon scan

Starts a scan on a CAZO server, waits for it, and shows the score and open findings.
It holds no engine code and never contacts the scanned domain itself.
It has not been used with a live CAZO server.

    valcon login
    export VALCON_SERVER=https://<CAZO server>/api/v1
    valcon scan example.com
    valcon scan --resume <scan ID>

`valcon scan --help` lists every option. There is no default server on purpose.
Exit codes: 0 done, 1 failed or refused, 2 wrong usage, 130 stopped with Ctrl-C (the scan keeps running).
Each user needs a CAZO account with API access. The API key is stored in
`~/.config/valcon/api-key`, readable only by its owner.

## Test

    tests/checks/run.py test_valcon test_scan

`test_valcon` uses the real programs, `sudo` and `apt` in a throwaway container. `test_scan` uses a fake server on
this machine. To try a scan by hand, see the top of `tests/fake_server.py`.
