# A Debian 13 with what Valcon's tests need. run.py builds it. It is not part of Valcon.
FROM debian:trixie AS tests
ARG APT_PROXY
RUN [ -z "$APT_PROXY" ] || echo "Acquire::http::Proxy \"$APT_PROXY\";" > /etc/apt/apt.conf.d/99proxy; \
    echo force-unsafe-io > /etc/dpkg/dpkg.cfg.d/fast; \
    apt-get update && apt-get install -y --no-install-recommends \
        7zip acl alsa-ucm-conf apparmor bash-completion borgbackup breeze-icon-theme btrfs-progs bubblewrap busybox ca-certificates clamav console-setup cryptsetup-bin curl \
        dbus dbus-user-session desktop-file-utils dosfstools file firefox-esr firewalld flatpak fonts-cascadia-code fonts-inter fonts-jetbrains-mono fonts-liberation fonts-noto-color-emoji fonts-noto-core \
        fonts-noto-mono fonts-vazirmatn-variable gcc gir1.2-flatpak-1.0 \
        gir1.2-nm-1.0 git gpg gpg-agent gpgv grub-common ieee-data imagemagick iproute2 iputils-ping kmod libarchive13t64 libc6-dev libloc-database \
        libnotify-bin libsecret-tools libxml2-utils libzxcvbn0 locales man-db mokutil network-manager network-manager-openvpn nftables ntfs-3g openbox \
        openssh-client openssh-server openssl pciutils pkexec polkitd poppler-utils procps publicsuffix python3-apt python3-cryptography python3-evdev python3-gi \
        python3-libarchive-c python3-location python3-magic python3-nacl python3-olefile python3-pefile python3-psutil python3-pyelftools \
        python3-pyside6.qtdbus python3-pyside6.qtmultimedia python3-pyside6.qtnetwork python3-pyside6.qtsvg python3-pyside6.qttest \
        python3-pyside6.qtwidgets python3-seccomp python3-yaml python3-yara qt6-svg-plugins rsync shellcheck sqlite3 squashfs-tools sudo systemd-sysv \
        tesseract-ocr udisks2 unar unattended-upgrades usbutils util-linux-extra wireguard-tools x11-utils xauth xdg-utils xdotool xkb-data xorriso xvfb && \
    useradd --create-home --shell /bin/bash --groups sudo worker && \
    echo 'worker ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/worker && \
    git config --system --add safe.directory /repo

# The same, with what the apps in C++ are compiled with, and what they need to run.
FROM tests AS native
COPY build-packages.list packages.list /tmp/
RUN apt-get update && apt-get install -y --no-install-recommends $(sed 's/#.*//' /tmp/build-packages.list /tmp/packages.list)
