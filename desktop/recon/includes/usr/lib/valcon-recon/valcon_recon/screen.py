"""The screen connection of a client's workspace: programs can show windows, and not much else.

KWin offers more than windows to every program, also to sandboxed ones: reading the clipboard in the
background, covering the whole screen, the names of the virtual desktops, whether the user is there.
This program stands between the workspace and KWin. It passes messages on unread, except for the
list of what KWin offers, from which it leaves out everything that is not in ALLOWED.

Its own connection is a "security context", the way Flatpak does it, so that KWin also refuses
screenshots, typing into other windows and the like: https://wayland.app/protocols/security-context-v1

It imports nothing but the standard library, so that it starts fast and stays small. It runs until
its standard input closes, which also happens when the Client mode window crashes.
"""
import collections
import os
import select
import socket
import struct
import sys

ALLOWED = {name.encode() for name in """
    wl_compositor wl_subcompositor wl_shm wl_seat wl_output wl_data_device_manager wl_drm zwp_linux_dmabuf_v1 wp_linux_drm_syncobj_manager_v1
    xdg_wm_base xdg_wm_dialog_v1 xdg_activation_v1 xdg_toplevel_drag_manager_v1 zxdg_decoration_manager_v1 zxdg_output_manager_v1
    wp_presentation wp_viewporter wp_fractional_scale_manager_v1 wp_cursor_shape_manager_v1 wp_alpha_modifier_v1 wp_single_pixel_buffer_manager_v1
    wp_content_type_manager_v1 wp_color_manager_v1 wp_tearing_control_manager_v1 zwp_primary_selection_device_manager_v1
    zwp_text_input_manager_v1 zwp_text_input_manager_v2 zwp_text_input_manager_v3 zwp_pointer_gestures_v1 zwp_relative_pointer_manager_v1
    zwp_pointer_constraints_v1 zwp_tablet_manager_v2 zwp_idle_inhibit_manager_v1 org_kde_kwin_server_decoration_manager
    org_kde_kwin_server_decoration_palette_manager org_kde_kwin_shadow_manager org_kde_kwin_blur_manager org_kde_kwin_contrast_manager
    org_kde_kwin_slide_manager""".split()}
MANAGER = b"wp_security_context_manager_v1"
WAITING = 4 << 20     # bytes that one side may leave unread before it is cut off
FILES = 28            # the most files that Wayland's own library takes at once


def text(value):
    data = value.encode() + b"\0"
    return struct.pack("=I", len(data)) + data + bytes(-len(data) % 4)


def messages(data):
    """Yield (object, opcode, whole message) for each complete message at the start of data."""
    at = 0
    while len(data) - at >= 8:
        sender, word = struct.unpack_from("=II", data, at)
        size = word >> 16
        if size < 8 or size % 4:
            raise ValueError("not a Wayland message")
        if len(data) - at < size:
            return
        yield sender, word & 0xffff, data[at:at + size]
        at += size


def offer(message):
    """The number and the name of what KWin offers in a wl_registry.global event."""
    number, length = struct.unpack_from("=II", message, 8)
    return number, bytes(message[16:16 + length - 1])


def make_context(inside, app, instance):
    """Have KWin listen on the socket path inside, for sandboxed programs. Returns a file that ends this when it is closed."""
    display, registry, first, contexts, context, last = range(1, 7)
    kwin = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY") or "wayland-0")
    with socket.socket(socket.AF_UNIX) as wire, socket.socket(socket.AF_UNIX) as listener:
        wire.settimeout(10)
        wire.connect(kwin)

        def send(to, request, data=b"", files=()):
            message = struct.pack("=II", to, len(data) + 8 << 16 | request) + data
            socket.send_fds(wire, [message], files) if files else wire.sendall(message)

        def until(sync):
            data, number = b"", None
            while True:
                for sender, event, message in messages(data):
                    data = data[len(message):]
                    if (sender, event) == (display, 0):
                        raise OSError("the desktop refused a shielded connection")
                    if (sender, event) == (registry, 0) and offer(message)[1] == MANAGER:
                        number = offer(message)[0]
                    if (sender, event) == (sync, 0):
                        return number
                more = wire.recv(65536)
                if not more:
                    raise OSError("the desktop closed the connection")
                data += more

        send(display, 1, struct.pack("=I", registry))
        send(display, 0, struct.pack("=I", first))
        number = until(first)
        if number is None:
            raise OSError("this desktop cannot shield its windows from sandboxed programs")
        send(registry, 0, struct.pack("=I", number) + text(MANAGER.decode()) + struct.pack("=II", 1, contexts))
        listener.bind(inside)
        listener.listen(64)
        ended, keep = os.pipe()
        send(contexts, 1, struct.pack("=I", context), [listener.fileno(), ended])
        for request, value in ((1, "net.cazonet.valcon"), (2, app), (3, instance)):
            send(context, request, text(value))
        send(context, 4)
        send(display, 0, struct.pack("=I", last))
        until(last)
        os.close(ended)
        return keep


class Side:
    """One end of a connection: what came in and is not complete yet, and what waits to go out."""

    def __init__(self, sock):
        sock.setblocking(False)
        self.sock, self.data, self.files = sock, b"", []
        self.out, self.waiting = collections.deque(), 0

    def read(self):
        """Take in what is there. Returns False when the other end has closed."""
        data, files, *_ = socket.recv_fds(self.sock, 65536, 253)
        self.files += files
        self.data += data
        return bool(data)

    def queue(self, data, files):
        """Files go out together with data, and never later than the message that they belong to."""
        while len(files) > FILES:
            self.out.append((data[:4], files[:FILES]))
            data, files = data[4:], files[FILES:]
        self.out.append((data, files))
        self.waiting += len(data)
        self.write()

    def write(self):
        while self.out:
            data, files = self.out.popleft()
            try:
                sent = socket.send_fds(self.sock, [data], files) if files else self.sock.send(data)
            except BlockingIOError:
                self.out.appendleft((data, files))
                break
            for f in files:
                os.close(f)
            self.waiting -= sent
            if sent < len(data):
                self.out.appendleft((data[sent:], []))
        if self.waiting > WAITING:
            raise ValueError("the other side does not read")

    def close(self):
        self.sock.close()
        for f in [*self.files, *(f for _, files in self.out for f in files)]:
            os.close(f)


class Link:
    """One program's connection."""

    def __init__(self, program, kwin):
        self.program, self.kwin = Side(program), Side(kwin)
        self.registries, self.offered = set(), set()

    def to_kwin(self, sender, request, message):
        if sender == 1 and request == 1:            # wl_display.get_registry
            self.registries.add(struct.unpack_from("=I", message, 8)[0])
        elif sender in self.registries and (request or struct.unpack_from("=I", message, 8)[0] not in self.offered):
            raise ValueError("a program asked for what it was not offered")
        return True

    def to_program(self, sender, event, message):
        if sender not in self.registries:
            return True
        if event == 0:                              # wl_registry.global
            number, name = offer(message)
            if name not in ALLOWED:
                return False
            self.offered.add(number)
            return True
        return struct.unpack_from("=I", message, 8)[0] in self.offered   # global_remove

    def move(self, source):
        """Pass on what has come in from source. Returns False when that end has closed."""
        target, passes = (self.kwin, self.to_kwin) if source is self.program else (self.program, self.to_program)
        try:
            more = source.read()
        except BlockingIOError:
            return True
        used, passed = 0, []
        for sender, code, message in messages(source.data):
            used += len(message)
            if passes(sender, code, message):
                passed.append(message)
        source.data = source.data[used:]
        if passed:
            files, source.files = source.files, []
            target.queue(b"".join(passed), files)
        return more

    def close(self):
        self.program.close()
        self.kwin.close()


def serve(listener, inside):
    poll, links = select.poll(), {}
    poll.register(0, select.POLLIN)
    poll.register(listener, select.POLLIN)
    while True:
        for number, event in poll.poll():
            if number == 0:
                return
            if number == listener.fileno():
                program, _ = listener.accept()
                kwin = socket.socket(socket.AF_UNIX)
                try:
                    kwin.connect(inside)
                except OSError:
                    program.close()
                    kwin.close()
                    continue
                link = Link(program, kwin)
                for side in (link.program, link.kwin):
                    links[side.sock.fileno()] = link, side
                    poll.register(side.sock, select.POLLIN)
                continue
            if number not in links:
                continue   # closed earlier in this round
            link, side = links[number]
            try:
                if event & select.POLLOUT:
                    side.write()
                going = not event & ~select.POLLOUT or link.move(side)
            except (OSError, ValueError, struct.error, IndexError):
                going = False
            for s in (link.program, link.kwin):
                if going:
                    poll.modify(s.sock, select.POLLIN | (select.POLLOUT if s.out else 0))
                else:
                    poll.unregister(s.sock)
                    del links[s.sock.fileno()]
            if not going:
                link.close()


def main(path, app, instance):
    inside = path + "-kwin"
    keep = make_context(inside, app, instance)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(path)
        listener.listen(64)
        print("ready", flush=True)
        serve(listener, inside)
    os.close(keep)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError) as e:
        sys.exit(str(e))
