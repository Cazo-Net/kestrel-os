#!/usr/bin/env python3
"""Stands in for fprintd and a fingerprint reader, for tests on computers without one. Run it as root.

    fake_reader.py USER [SECONDS [ANSWER]]    USER has one finger enrolled. SECONDS (3) after the reader is
                                              asked to look, it says ANSWER ("verify-match")

The lock screen, PAM and Valcon Settings can't tell the difference: only the program that talks to the
hardware is replaced. Without USER, no finger is enrolled.
"""
import sys

from gi.repository import Gio, GLib

BUS, DEVICE = "net.reactivated.Fprint", "/net/reactivated/Fprint/Device/0"
USER = sys.argv[1] if len(sys.argv) > 1 else None
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 3
ANSWER = sys.argv[3] if len(sys.argv) > 3 else "verify-match"
XML = """<node>
<interface name="net.reactivated.Fprint.Manager">
  <method name="GetDevices"><arg type="ao" direction="out"/></method>
  <method name="GetDefaultDevice"><arg type="o" direction="out"/></method>
</interface>
<interface name="net.reactivated.Fprint.Device">
  <method name="ListEnrolledFingers"><arg type="s" direction="in"/><arg type="as" direction="out"/></method>
  <method name="Claim"><arg type="s" direction="in"/></method>
  <method name="Release"/>
  <method name="VerifyStart"><arg type="s" direction="in"/></method>
  <method name="VerifyStop"/>
  <signal name="VerifyFingerSelected"><arg type="s"/></signal>
  <signal name="VerifyStatus"><arg type="s"/><arg type="b"/></signal>
  <property name="name" type="s" access="read"/>
  <property name="num-enroll-stages" type="i" access="read"/>
  <property name="scan-type" type="s" access="read"/>
  <property name="finger-present" type="b" access="read"/>
  <property name="finger-needed" type="b" access="read"/>
</interface></node>"""
PROPERTIES = {"name": GLib.Variant("s", "Stand-in reader"), "num-enroll-stages": GLib.Variant("i", 5), "scan-type": GLib.Variant("s", "press"),
              "finger-present": GLib.Variant("b", False), "finger-needed": GLib.Variant("b", False)}
fingers = {USER: ["right-index-finger"]} if USER else {}
waiting = 0


def touched(connection):
    global waiting
    waiting = 0
    print(ANSWER, flush=True)
    connection.emit_signal(None, DEVICE, f"{BUS}.Device", "VerifyStatus", GLib.Variant("(sb)", (ANSWER, True)))
    return False


def called(connection, sender, path, interface, method, parameters, invocation):
    global waiting
    print(method, *parameters.unpack(), flush=True)
    answer = None
    match method:
        case "GetDevices":
            answer = GLib.Variant("(ao)", ([DEVICE],))
        case "GetDefaultDevice":
            answer = GLib.Variant("(o)", (DEVICE,))
        case "ListEnrolledFingers":
            known = fingers.get(parameters.unpack()[0])
            if not known:
                invocation.return_dbus_error(f"{BUS}.Error.NoEnrolledPrints", "No fingerprints")
                return
            answer = GLib.Variant("(as)", (known,))
        case "VerifyStart":
            connection.emit_signal(None, DEVICE, f"{BUS}.Device", "VerifyFingerSelected", GLib.Variant("(s)", ("any",)))
            waiting = GLib.timeout_add(int(SECONDS * 1000), touched, connection)
        case "VerifyStop" if waiting:
            GLib.source_remove(waiting)
            waiting = 0
    invocation.return_value(answer)


def ready(connection, name):
    for path, interface in zip(("/net/reactivated/Fprint/Manager", DEVICE), Gio.DBusNodeInfo.new_for_xml(XML).interfaces):
        connection.register_object(path, interface, called, lambda *args: PROPERTIES[args[4]], None)


Gio.bus_own_name(Gio.BusType.SYSTEM, BUS, Gio.BusNameOwnerFlags.REPLACE, ready, lambda *_: print("ready", flush=True),
                 lambda *_: sys.exit("The name is taken"))
GLib.MainLoop().run()
