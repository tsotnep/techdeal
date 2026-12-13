const DEFAULTS = { server: "", token: "", runAt: "05:00", delaySec: 5, enabled: true };
const $ = (id) => document.getElementById(id);

function say(text, good) {
  $("msg").textContent = text;
  $("msg").className = good === undefined ? "" : good ? "ok" : "bad";
}

async function load() {
  const s = { ...DEFAULTS, ...(await chrome.storage.sync.get(Object.keys(DEFAULTS))) };
  $("server").value = s.server;
  $("token").value = s.token;
  $("runAt").value = s.runAt;
  $("delaySec").value = s.delaySec;
  $("enabled").checked = s.enabled;
  showStatus();
}

async function showStatus() {
  const st = await chrome.storage.local.get(["running", "progress", "lastResult", "lastDone"]);
  let text = "";
  if (st.running) text += "Collecting right now…\n\n" + (st.progress || []).join("\n");
  else if (st.lastResult) {
    const when = new Date(st.lastResult.when).toLocaleString();
    text += (st.lastResult.ok ? "Finished " : "Stopped with a problem ") + when + "\n";
    if (st.lastResult.error) text += st.lastResult.error + "\n";
    text += "\n" + (st.lastResult.log || []).slice(-40).join("\n");
  } else text = "Nothing yet.";
  $("status").textContent = text;
}

$("save").addEventListener("click", async () => {
  let server = $("server").value.trim().replace(/\/+$/, "");
  if (server && !/^https:\/\//.test(server)) { say("The server address must start with https://", false); return; }
  if (server) {
    // Chrome asks once for permission to send data to your server
    const ok = await chrome.permissions.request({ origins: [new URL(server).origin + "/*"] });
    if (!ok) { say("Chrome permission to contact the server was not given.", false); return; }
  }
  const delay = Math.max(3, Math.min(30, parseInt($("delaySec").value, 10) || 5));
  await chrome.storage.sync.set({
    server, token: $("token").value.trim(), runAt: $("runAt").value || "05:00", delaySec: delay, enabled: $("enabled").checked,
  });
  say("Saved.", true);
});

$("test").addEventListener("click", async () => {
  say("Testing…");
  const r = await chrome.runtime.sendMessage({ cmd: "ping" });
  say(r.ok ? `Connected. Server version ${r.version}.` : "Not connected: " + r.error, r.ok);
});

$("run").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ cmd: "runNow" });
  say("Started. A minimized window will read the shops; this takes about 15–30 minutes.", true);
});

chrome.storage.onChanged.addListener(showStatus);
load();
