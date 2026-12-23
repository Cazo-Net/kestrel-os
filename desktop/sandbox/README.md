# Valcon Sandbox

Opens a file, a folder or a web page you don't trust in a small virtual machine. The machine is deleted
with everything that happened in it when you close the window.

In Valcon Files, right-click a file and choose **Open in a throwaway sandbox**. For a web page, copy its
address and start **Valcon Sandbox**, which already has it in the field. In a terminal:
`valcon-sandbox FILE` or `valcon-sandbox https://example.com`.

A file opens without internet. A web page has internet, but can't reach your computer or your network.

## How it works

There is no second system to download or to update. The machine starts this computer's own kernel, and sees
this computer's own programs, readable only. Its packages add about 21 MB to the download of the image.

| Part | What it does |
| --- | --- |
| `machine.py` | Puts the machine together and starts its programs |
| `guest-init`, `guest-home`, `rc.xml` | What runs inside: the first program, the page below the windows, the window manager |
| `screen.py`, `window.py` | The window, with a small VNC client of our own in Python |
| `gate`, `relay` | The way to the internet for a web page |

What stands between a hostile file and your computer:

- The file is opened by a kernel of its own, in a virtual machine. Whatever takes over that machine sees the
  programs in `/usr`, a few settings from `/etc` and the chosen file, all readable only. Changes land in memory.
- QEMU and virtiofsd run in bubblewrap without your files, a network, a screen or any rights.
- The window gets plain pictures and checks their size. There is no shared clipboard and no sound.
- For a web page, the machine can reach one thing: the gate. It connects only to web ports of public
  addresses, and refuses this computer, its networks and the networks behind a VPN.

## Limits

- It needs the processor's virtualization (Intel VT-x or AMD SVM). In VMware or VirtualBox, turn on nested
  virtualization. Without it Valcon Sandbox says so and opens nothing.
- It needs about 2 GB of free memory for a file and 2.8 GB for a web page.
- A hole in the processor, the kernel's KVM or QEMU could still let an attack out. It is a strong wall, not a proof.
- A web page sees your internet address, or that of your VPN.
- Memory can be written to swap while the sandbox runs.
- Drawing uses the processor only, so videos and 3D are slow. Files can't be taken out.

## Tests

```sh
python3 sandbox/tests/test_gate.py                                 # anywhere
python3 sandbox/tests/test_screen.py                               # with PySide6
VALCON_SANDBOX_TEST=slow python3 sandbox/tests/test_machine.py     # in Valcon, as a user
```

`test_machine.py` attacks from inside the machine with full rights there. `VALCON_SANDBOX_TEST=slow` runs
the machine without the processor's help, for computers without virtualization.
