/* STAGE-5 §2 C13 theme bootstrap, served same-origin so the strict Phase 17
Content-Security-Policy (script-src 'self') allows it. Loaded as a synchronous
head script before dashboard.css so the page never renders the wrong theme and
then corrects on every load. Every storage call is guarded: a private window
throws on access, and that is the normal case here, not an edge case. An
unrecognised value is treated as "system" rather than trusted, so a stale key
cannot pin a broken theme. */
(function () {
"use strict";
var stored = null;
try { stored = localStorage.getItem("sabiroute.theme"); } catch (e) { stored = null; }
if (stored !== "light" && stored !== "dark") { stored = null; }
if (!stored) {
var light = false;
try { light = window.matchMedia("(prefers-color-scheme: light)").matches; } catch (e) { light = false; }
stored = light ? "light" : "dark";
}
document.documentElement.setAttribute("data-theme", stored);
})();
