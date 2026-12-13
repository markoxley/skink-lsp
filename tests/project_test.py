#!/usr/bin/env python3
"""Project-aware Baby-Skink regression tests for skink-lsp.

These tests guard the embedded-project contract:
  * initializationOptions.babySkink.cliPath makes the server discover the
    compiler's module overlay with --print-module-home;
  * the nearest skink.toml containing [baby-skink] selects mcu/* completion
    for that document;
  * a nearer non-Baby manifest shadows an outer Baby project;
  * save diagnostics come from baby-skink --check and retain the correct
    source positions in the edited document.

The tests skip cleanly when the sibling baby-skink checkout/binary is not
present; the base LSP suite remains independent of the embedded compiler.
"""

import json
import os
import select
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKINK_LSP = os.environ.get("SKINK_LSP", os.path.join(HERE, "..", "skink-lsp"))
BABY_SKINK = os.environ.get(
    "BABY_SKINK",
    os.path.abspath(os.path.join(HERE, "..", "..", "..", "baby-skink", "baby-skink")),
)

if not os.path.exists(BABY_SKINK):
    print(f"skip: baby-skink compiler not found at {BABY_SKINK}")
    sys.exit(0)

env = dict(os.environ)
env["SKINK_HOME"] = os.environ.get("SKINK_HOME", "/usr/local/lib/skink/std")

p = subprocess.Popen(
    [SKINK_LSP], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    stderr=subprocess.PIPE, env=env,
)
failures = []


def check(name, cond, extra=""):
    tag = "ok " if cond else "FAIL"
    print(f"  [{tag}] {name}{(' — ' + extra) if extra and not cond else ''}")
    if not cond:
        failures.append(name)


def send(obj):
    body = json.dumps(obj).encode()
    p.stdin.write(b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
    p.stdin.flush()


def recv(timeout=10):
    fd = p.stdout.fileno()
    if not select.select([fd], [], [], timeout)[0]:
        return None
    headers = {}
    while True:
        line = p.stdout.readline()
        if not line or line in (b"\r\n", b"\n"):
            break
        k, v = line.decode().split(":", 1)
        headers[k] = v.strip()
    return json.loads(p.stdout.read(int(headers["Content-Length"])))


def request(i, method, params):
    send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
    while True:
        m = recv()
        if m is None:
            raise RuntimeError(f"timed out waiting for {method}")
        if m.get("id") == i:
            return m


def notify(method, params):
    send({"jsonrpc": "2.0", "method": method, "params": params})


def open_doc(uri, text, version=1):
    notify("textDocument/didOpen", {"textDocument": {
        "uri": uri, "languageId": "skink", "version": version, "text": text}})


def completion_labels(uri, line, character, request_id):
    r = request(request_id, "textDocument/completion", {
        "textDocument": {"uri": uri},
        "position": {"line": line, "character": character}})
    items = (r.get("result") or {}).get("items") or []
    return [item["label"] for item in items]


def wait_for_diags(uri, predicate, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        m = recv(max(1, int(deadline - time.time())))
        if m is None:
            break
        if m.get("method") != "textDocument/publishDiagnostics":
            continue
        params = m.get("params") or {}
        if params.get("uri") == uri and predicate(params.get("diagnostics") or []):
            return params.get("diagnostics") or []
    return None


root = tempfile.mkdtemp(prefix="skink_lsp_baby_project_")
with open(os.path.join(root, "skink.toml"), "w") as f:
    f.write('[package]\nname = "fixture"\n\n[baby-skink]\nboard = "arduino/uno"\n')

r = request(1, "initialize", {
    "processId": None,
    "rootUri": "file://" + root,
    "capabilities": {},
    "initializationOptions": {"babySkink": {"cliPath": BABY_SKINK}},
})
check("initialize succeeds", "result" in r, json.dumps(r))
server_info = ((r.get("result") or {}).get("serverInfo") or {})
check("server reports project-aware version",
      tuple(int(x) for x in (server_info.get("version") or "0.0.0").split(".")) >= (0, 2, 123),
      json.dumps(server_info))
notify("initialized", {})

# ---- Baby module overlay completion -------------------------------------
COMPLETION_DOC = """module main

import "mcu/gpio"

fn main() {
    gpio.
}
"""
completion_path = os.path.join(root, "completion.skink")
with open(completion_path, "w") as f:
    f.write(COMPLETION_DOC)
completion_uri = "file://" + completion_path
open_doc(completion_uri, COMPLETION_DOC)
# Consume the immediate lexical publish if it arrives before the response;
# request() already skips notifications.

print("== baby-skink project awareness ==")
labels = completion_labels(completion_uri, 5, len("    gpio."), 10)
check("baby document completes mcu/gpio members",
      all(x in labels for x in ("Mode", "Write", "Read", "PIN_OUTPUT")),
      str(labels))

# A nearer skink.toml without [baby-skink] shadows the outer project. The
# host standard library has no mcu/gpio overlay, so embedded members must
# disappear rather than leaking across the workspace boundary.
host_dir = os.path.join(root, "host-tool")
os.mkdir(host_dir)
with open(os.path.join(host_dir, "skink.toml"), "w") as f:
    f.write('[package]\nname = "host-tool"\n')
host_path = os.path.join(host_dir, "host.skink")
with open(host_path, "w") as f:
    f.write(COMPLETION_DOC)
host_uri = "file://" + host_path
open_doc(host_uri, COMPLETION_DOC)
host_labels = completion_labels(host_uri, 5, len("    gpio."), 11)
check("nearer host manifest shadows outer baby manifest",
      "Write" not in host_labels and "PIN_OUTPUT" not in host_labels,
      str(host_labels))

# Runtime configuration is authoritative: clearing the compiler disables the
# embedded overlay, and restoring the canonical nested cliPath re-enables it
# without restarting the server.
notify("workspace/didChangeConfiguration", {"settings": {"babySkink": {"cliPath": ""}}})
cleared_labels = completion_labels(completion_uri, 5, len("    gpio."), 12)
check("clearing baby configuration disables embedded overlay",
      "Write" not in cleared_labels and "PIN_OUTPUT" not in cleared_labels,
      str(cleared_labels))
notify("workspace/didChangeConfiguration", {"settings": {"babySkink": {"cliPath": BABY_SKINK}}})
restored_labels = completion_labels(completion_uri, 5, len("    gpio."), 13)
check("restoring baby configuration re-enables embedded overlay",
      all(x in restored_labels for x in ("Mode", "Write", "Read", "PIN_OUTPUT")),
      str(restored_labels))
notify("workspace/didChangeConfiguration", {"settings": {"skink": {"enableLSP": True}}})
unrelated_labels = completion_labels(completion_uri, 5, len("    gpio."), 14)
check("unrelated configuration does not clear embedded overlay",
      all(x in unrelated_labels for x in ("Mode", "Write", "Read", "PIN_OUTPUT")),
      str(unrelated_labels))

# ---- Delegated compiler diagnostics --------------------------------------
ERROR_DOC = """module main

import "mcu/gpio"

fn main() {
    missing()
    gpio.Mode(13, gpio.PIN_OUTPUT)
}
"""
error_path = os.path.join(root, "main.skink")
with open(error_path, "w") as f:
    f.write(ERROR_DOC)
error_uri = "file://" + error_path
open_doc(error_uri, ERROR_DOC)
notify("textDocument/didSave", {"textDocument": {"uri": error_uri}})
diags = wait_for_diags(error_uri, lambda ds: any(
    d.get("source") == "baby-skink" for d in ds))
matching = [d for d in diags if "undefined variable: missing" in d.get("message", "")]
check("save publishes baby-skink compiler diagnostic", bool(matching), json.dumps(diags))
if matching:
    pos = matching[0]["range"]["start"]
    check("baby diagnostic maps to source line and column",
          pos.get("line") == 5 and pos.get("character") == 4,
          json.dumps(pos))

# Board metadata is re-read on every save. The Uno exposes ADC channels 0..5
# while the Nano exposes 0..7, so this fixture also proves a manifest edit
# changes target-sensitive diagnostics without restarting the server.
ADC_DOC = """module main

import "mcu/adc"

fn main() {
    adc.Init()
    v := adc.Read(6)
    if v > 0 {
        adc.Init()
    }
}
"""
adc_path = os.path.join(root, "adc.skink")
with open(adc_path, "w") as f:
    f.write(ADC_DOC)
adc_uri = "file://" + adc_path
open_doc(adc_uri, ADC_DOC)
notify("textDocument/didSave", {"textDocument": {"uri": adc_uri}})
adc_diags = wait_for_diags(adc_uri, lambda ds: any(
    "ADC channel 6" in d.get("message", "") for d in ds))
check("board capability diagnostic uses target validation format",
      bool(adc_diags), json.dumps(adc_diags))
if adc_diags:
    adc_diag = next(d for d in adc_diags if "ADC channel 6" in d.get("message", ""))
    pos = adc_diag["range"]["start"]
    check("capability diagnostic maps to ADC call position",
          pos.get("line") == 6 and pos.get("character") == 18,
          json.dumps(pos))

manifest_path = os.path.join(root, "skink.toml")
with open(manifest_path) as f:
    manifest_text = f.read()
with open(manifest_path, "w") as f:
    f.write(manifest_text.replace('"arduino/uno"', '"arduino/nano"'))
notify("textDocument/didSave", {"textDocument": {"uri": adc_uri}})
clean_diags = wait_for_diags(adc_uri, lambda ds: not any(
    "ADC channel 6" in d.get("message", "") for d in ds))
check("editing the manifest board refreshes the next save",
      clean_diags is not None, json.dumps(clean_diags))
with open(manifest_path, "w") as f:
    f.write(manifest_text)

# A broken project manifest must surface as a document diagnostic instead of
# silently disabling embedded checking.
bad_dir = os.path.join(root, "broken")
os.mkdir(bad_dir)
with open(os.path.join(bad_dir, "skink.toml"), "w") as f:
    f.write("[baby-skink]\n")
bad_path = os.path.join(bad_dir, "main.skink")
with open(bad_path, "w") as f:
    f.write("module main\nfn main() {}\n")
bad_uri = "file://" + bad_path
open_doc(bad_uri, "module main\nfn main() {}\n")
notify("textDocument/didSave", {"textDocument": {"uri": bad_uri}})
bad_diags = wait_for_diags(bad_uri, lambda ds: any(
    "[baby-skink].board" in d.get("message", "") for d in ds))
check("manifest configuration errors are surfaced",
      bool(bad_diags), json.dumps(bad_diags))

# Shutdown cleanly.
request(99, "shutdown", None)
notify("exit", {})
try:
    p.wait(timeout=5)
except subprocess.TimeoutExpired:
    p.kill()
    p.wait()

if failures:
    print(f"\n{len(failures)} project-aware LSP checks failed")
    sys.exit(1)
print("\nall project-aware checks passed")
