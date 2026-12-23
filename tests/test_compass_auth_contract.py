"""C-WP-02 customer auth/session/invitation/scope contract (Node VM simulation)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "web" / "compass" / "compass.js"

SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync("web/compass/index.html", "utf8");
const open = '<script id="compass-route-registry" type="application/json">';
const start = html.indexOf(open);
const end = html.indexOf("</script>", start);
const registry = html.slice(start + open.length, end);

const calls = [];
const responses = [];
let me = { status: 401, body: { detail: { error: { type: "unauthenticated" } } } };
function makeElement(tag) {
  return {
    tagName: tag, id: "", className: "", hidden: false, textContent: "",
    children: [], attrs: {}, style: {}, listeners: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k] ?? null; },
    appendChild(c) { this.children.push(c); return c; },
    append(...cs) { this.children.push(...cs); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    focus() {}, click() {}, replaceChildren() { this.children = []; },
    querySelector() { return null; }, querySelectorAll() { return []; },
  };
}
const elements = {};
const document = {
  title: "",
  addEventListener() {},
  createElement: makeElement,
  getElementById(id) { return elements[id] || (elements[id] = makeElement("div")); },
  querySelector() { return null; },
  querySelectorAll() { return []; },
  body: makeElement("body"),
  documentElement: makeElement("html"),
};
document.getElementById("compass-route-registry").textContent = registry;

global.window = {
  location: { hash: "#/overview", pathname: "/portal/", origin: "http://127.0.0.1:1" },
  addEventListener() {},
  history: { replaceState() {}, pushState() {} },
  setTimeout, clearTimeout,
};
global.document = document;
global.navigator = { userAgent: "node" };
global.location = global.window.location;
global.history = global.window.history;
global.localStorage = new Proxy({}, { get() { throw new Error("localStorage touched"); } });
global.sessionStorage = new Proxy({}, { get() { throw new Error("sessionStorage touched"); } });
global.fetch = async (url, opts) => {
  calls.push({ url: String(url), opts: opts || {} });
  const next = responses.length ? responses.shift() : { status: 200, body: { ok: true } };
  return {
    ok: next.status >= 200 && next.status < 300,
    status: next.status,
    json: async () => next.body,
  };
};

vm.runInThisContext(fs.readFileSync("web/compass/compass.js", "utf8"));
const C = global.window.Compass;
const out = {};
out.hasState = Boolean(C.state);
out.hasBoot = typeof C.boot === "function";
out.scopeChoicesFrom = typeof C.scopeChoicesFrom === "function";
out.loginBody = C.loginBody ? true : false;
out.safeReturnHash = C.safeReturnHash ? C.safeReturnHash("#/settings/billing") : null;
out.safeReturnHashDynamic = C.safeReturnHash ? C.safeReturnHash("#/keys/abc") : null;
out.safeReturnHashBad = C.safeReturnHash
  ? [C.safeReturnHash("https://evil.example/#/x"), C.safeReturnHash("#/sign-in")]
  : null;
out.errorCopy = {
  bad: C.errorCopy ? C.errorCopy({ status: 401 }) : null,
  rate: C.errorCopy ? C.errorCopy({ status: 429 }) : null,
  amb: C.errorCopy ? C.errorCopy({ status: 422, type: "ambiguous_organisation" }) : null,
};
out.scopeChoices = C.scopeChoicesFrom
  ? C.scopeChoicesFrom(
      {
        roles: [
          { scope_type: "org", role: "org_owner" },
          { scope_type: "workspace", role: "workspace_admin", scope_id: "w9" },
        ],
        organisation: { id: "o1", name: "Acme" },
      },
      [{ id: "w1", name: "Default" }, { id: "w2", name: "Second" }],
      { w1: "Default" }
    )
  : null;
console.log(JSON.stringify(out, null, 2));
"""


def _run(script: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not available")
    proc = subprocess.run(
        [node, "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_compass_exports_live_auth_helpers() -> None:
    out = _run(SCRIPT)
    assert out["hasState"] is True
    assert out["hasBoot"] is True
    assert out["scopeChoicesFrom"] is True
    assert out["loginBody"] is True
    assert out["safeReturnHash"] == "#/settings/billing"
    assert out["safeReturnHashDynamic"] is None
    assert out["safeReturnHashBad"] == [None, None]
    assert out["errorCopy"]["bad"]
    assert out["errorCopy"]["rate"]
    assert out["errorCopy"]["amb"]
    assert out["scopeChoices"]
    choices = out["scopeChoices"]
    assert isinstance(choices, list)
    ids = [c["id"] for c in choices]
    assert ids == ["org:o1", "workspace:w1", "workspace:w2", "workspace:w9"], ids
    assert [c["type"] for c in choices] == ["org", "workspace", "workspace", "workspace"]
    assert choices[0]["label"] == "Organisation: Acme"
    assert choices[1]["label"] == "Workspace: Default"


def test_auth_contract_no_secret_in_url_or_storage() -> None:
    js = JS.read_text(encoding="utf-8")
    assert "token=" not in js
    assert "document.cookie" not in js
    assert "localStorage" not in js
    assert "sessionStorage" not in js
    assert "https://" not in js and "http://" not in js
    assert "X-Sabi-Tenant-Request" in js or "X-Sabi-" in js
    assert "credentials" in js
    assert "same-origin" in js
