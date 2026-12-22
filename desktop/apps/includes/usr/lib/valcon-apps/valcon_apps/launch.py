"""Start a program that needs all the speed this computer has, such as a game."""
import shutil
import subprocess


def start_unit(name, process):
    """Start a user unit that runs until this process ends."""
    subprocess.run(["systemctl", "--user", "start", "--no-block", f"{name}@{process}.service"])


def fastest(*command):
    """The command that runs this on the faster one, if the computer has two graphics cards, as some laptops do."""
    return ["switcherooctl", "launch", *command] if shutil.which("switcherooctl") else [*command]
