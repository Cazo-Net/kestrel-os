# valcon scan

Starts a scan on a CAZO server, waits for it, and shows the score and open findings.
It holds no engine code and never contacts the scanned domain itself.

It is not installed in either Valcon image yet, and it has not been used with a live CAZO server.

## Use

    cli/valcon login
    export VALCON_SERVER=https://<CAZO server>/api/v1
    cli/valcon scan example.com
    cli/valcon scan --resume <scan ID>

`cli/valcon scan --help` lists every option. There is no default server on purpose.
Exit codes: 0 done, 1 failed or refused, 2 wrong usage, 130 stopped with Ctrl-C (the scan keeps running).

It needs Python 3 with TLS support and CA certificates, and no other packages. The Buildroot image has neither yet.
Each user needs a CAZO account with API access. The API key is stored in
`~/.config/valcon/api-key`, readable only by its owner.

## Test

    python3 cli/tests/test_scan.py

The tests use a fake server on this machine. To try the command by hand, see the top of `cli/tests/fake_server.py`.
