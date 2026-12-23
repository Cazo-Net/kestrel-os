#!/usr/bin/env python3
"""Load a made-up Active Directory into a new BloodHound and check the attack path it draws.

sealed_test.sh runs this as root in a container. It logs in with the first password, chooses
a new one and sends files in SharpHound's format, as a tester does in the browser.
"""
import json, sys, time, urllib.request

DOMAIN, SID = "NORTHWIND.TEST", "S-1-5-21-1111111111-2222222222-3333333333"
ALICE, BOB, DAVE, HELPDESK, ADMINS, PC = (f"{SID}-{n}" for n in (1101, 1102, 1103, 1201, 512, 1301))
EXPECTED = [("ALICE", "MemberOf", "HELPDESK"), ("HELPDESK", "AdminTo", "PC01"),
            ("PC01", "HasSession", "BOB"), ("BOB", "MemberOf", "DOMAIN ADMINS")]
token = None


def api(method, path, body=None):
    request = urllib.request.Request("http://127.0.0.1:8080/api/v2/" + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    if token:
        request.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(request, timeout=60) as reply:
        data = reply.read()
    return json.loads(data)["data"] if data else None


def log_in(password):
    return api("POST", "login", {"login_method": "secret", "username": "admin", "secret": password})["session_token"]


def thing(sid, name, properties=None, **more):
    return {"ObjectIdentifier": sid, "Properties": {"domain": DOMAIN, "domainsid": SID, "name": name, **(properties or {})},
            "Aces": [], "IsDeleted": False, "IsACLProtected": False, "ContainedBy": None, **more}


def user(sid, name):
    return thing(sid, f"{name}@{DOMAIN}", {"enabled": True, "samaccountname": name.lower()}, PrimaryGroupSID=f"{SID}-513",
                 AllowedToDelegate=[], SPNTargets=[], HasSIDHistory=[])


def group(sid, name, *members):
    return thing(sid, f"{name}@{DOMAIN}", Members=[{"ObjectIdentifier": m, "ObjectType": "User"} for m in members])


def collected(*results):
    return {"Results": list(results), "Collected": True, "FailureReason": None}


FILES = {
    "domains": [thing(SID, DOMAIN, {"collected": True}, Trusts=[], Links=[], ChildObjects=[])],
    "users": [user(ALICE, "ALICE"), user(BOB, "BOB"), user(DAVE, "DAVE")],
    "groups": [group(ADMINS, "DOMAIN ADMINS", BOB), group(HELPDESK, "HELPDESK", ALICE)],
    "computers": [thing(PC, f"PC01.{DOMAIN}", {"enabled": True}, PrimaryGroupSID=f"{SID}-515",
                        AllowedToDelegate=[], AllowedToAct=[], HasSIDHistory=[], DumpSMSAPassword=[],
                        Sessions=collected({"UserSID": BOB, "ComputerSID": PC}),
                        PrivilegedSessions=collected(), RegistrySessions=collected(),
                        LocalGroups=[{"ObjectIdentifier": f"{PC}-544", "Name": f"ADMINISTRATORS@PC01.{DOMAIN}", "LocalNames": [],
                                      **collected({"ObjectIdentifier": HELPDESK, "ObjectType": "Group"})}],
                        UserRights=[], Status=None)]}

with open("/var/lib/bloodhound/first-login") as f:
    first = f.read().strip().split("=", 1)[1]
token = log_in(first)
own = "Only-For-This-Test-1!"
api("PUT", f"bloodhound-users/{api('GET', 'self')['id']}/secret", {"current_secret": first, "secret": own, "needs_password_reset": False})
token = None
token = log_in(own)

job = api("POST", "file-upload/start")["id"]
for kind, data in FILES.items():
    api("POST", f"file-upload/{job}", {"data": data, "meta": {"methods": 0, "type": kind, "count": len(data), "version": 6}})
api("POST", f"file-upload/{job}/end")
for _ in range(60):
    state = next(j for j in api("GET", "file-upload") if j["id"] == job)
    if state["status"] == 2:   # complete
        break
    time.sleep(2)
else:
    sys.exit(f"FAIL bloodhound: the data was not loaded: {state}")

path = api("GET", f"graphs/shortest-path?start_node={ALICE}&end_node={ADMINS}")
name = {key: node["label"].split("@")[0].split(".")[0] for key, node in path["nodes"].items()}
steps = [(name[e["source"]], e["label"], name[e["target"]]) for e in path["edges"]]
if sorted(steps) != sorted(EXPECTED):
    sys.exit(f"FAIL bloodhound: {steps}")
print("PASS bloodhound")
