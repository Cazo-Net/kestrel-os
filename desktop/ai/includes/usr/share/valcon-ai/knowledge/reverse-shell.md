# Reverse shells and callbacks
Keywords: reverse shell payload listener listen nc netcat ncat callback connect back catch lhost lport meterpreter msfconsole handler exploit
Valcon's firewall refuses every connection from outside, so a shell never arrives until its port is open. Other systems for testers have no firewall at first.
- Open port 4444 until the next restart: `sudo firewall-cmd --add-port=4444/tcp`. In a window: Settings, Security, Protection, with the advanced settings on.
- LHOST is this computer's address as the target sees it. Behind a client's VPN that is the address beside the shield in the bar. A click copies it, and `valcon-privacy address` prints it.
- Security mode closes all ports again.
