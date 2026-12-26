"""Turn the copied live system into an installed one. finish-install does the work."""
import pathlib
import subprocess

import libcalamares


def pretty_name():
    return "Setting up the boot menu and removing the installer."


def run():
    storage = libcalamares.globalstorage
    command = ["/usr/share/valcon/finish-install", storage.value("firmwareType"), storage.value("username")]
    if storage.value("firmwareType") != "efi":
        # Empty when the person chose to install no boot loader.
        command.append((storage.value("bootLoader") or {}).get("installPath") or "")
    log = []
    try:
        if subprocess.run(["systemd-detect-virt", "--quiet", "--vm"]).returncode == 0:
            # As in the ready-made machines: Linux 7.3's check of its clocks can stand still at the start of a slow
            # virtual machine, see vm/README.md. A real computer keeps it, because it finds bad clocks.
            pathlib.Path(storage.value("rootMountPoint"), "etc/default/grub.d/virtual-machine-clock.cfg").write_text(
                'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX tsc=nowatchdog"\n')
        libcalamares.utils.target_env_process_output(command, log.append)
    except Exception as error:
        libcalamares.utils.warning(f"finish-install failed: {error}")
        return ("Valcon could not finish the installation", "".join(log[-15:]))
    return None
