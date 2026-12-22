"""Turn the copied live system into an installed one. finish-install does the work."""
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
        libcalamares.utils.target_env_process_output(command, log.append)
    except Exception as error:
        libcalamares.utils.warning(f"finish-install failed: {error}")
        return ("Valcon could not finish the installation", "".join(log[-15:]))
    return None
