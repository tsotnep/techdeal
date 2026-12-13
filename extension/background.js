// techdeal price collector.
// Once a day: asks the server what to read, opens each shop category page in a minimized Chrome window,
// sends the page to the server (which reads the prices and says which page is next), then closes the window.
// Images, videos and fonts are not downloaded in that window, to save internet data.

const DEFAULTS = { server: "", token: "", runAt: "05:00", delaySec: 5, enabled: true };
const RULE_ID = 1;
const MAX_ATTEMPTS_PER_DAY = 3;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
async function settings() {
  return { ...DEFAULTS, ...(await chrome.storage.sync.get(Object.keys(DEFAULTS))) };
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.alarms.create("tick", { periodInMinutes: 10 });
  chrome.runtime.openOptionsPage();
});
chrome.runtime.onStartup.addListener(() => chrome.alarms.create("tick", { periodInMinutes: 10 }));
chrome.action.onClicked.addListener(() => chrome.runtime.openOptionsPage());
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "tick") maybeRun(); });

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd === "runNow") {
    runCollection("manual");
    reply({ started: true });
  } else if (msg.cmd === "ping") {
    ping().then(reply, (e) => reply({ ok: false, error: String(e.message || e) }));
    return true;
  }
});

async function maybeRun() {
  const s = await settings();
  if (!s.enabled || !s.server || !s.token) return;
  const st = await chrome.storage.local.get(["lastDone", "running", "heartbeat", "attemptsDay", "attempts"]);
  const day = today();
  if (st.lastDone === day) return;
  const [hh, mm] = s.runAt.split(":").map(Number);
  const now = new Date();
  if (now.getHours() * 60 + now.getMinutes() < hh * 60 + mm) return;
  if (st.running && Date.now() - (st.heartbeat || 0) < 5 * 60 * 1000) return; // still going
  const attempts = st.attemptsDay === day ? st.attempts || 0 : 0;
  if (attempts >= MAX_ATTEMPTS_PER_DAY) return; // tried enough today; try again tomorrow
  await chrome.storage.local.set({ attemptsDay: day, attempts: attempts + 1 });
  runCollection("scheduled");
}

async function api(s, path, body) {
  const url = s.server.replace(/\/+$/, "") + "/api/collector/" + path;
  const r = await fetch(url, {
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + s.token },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await r.json(); } catch (_) { /* not JSON */ }
  if (!r.ok) throw new Error(`server said ${r.status}: ${data.error || r.statusText}`);
  return data;
}

async function ping() {
  const s = await settings();
  if (!s.server || !s.token) return { ok: false, error: "Enter the server address and key first." };
  const d = await api(s, "ping");
  return { ok: true, version: d.version };
}

async function gzipBase64(text) {
  const stream = new Blob([text]).stream().pipeThrough(new CompressionStream("gzip"));
  const buf = new Uint8Array(await new Response(stream).arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return btoa(bin);
}

function waitForLoad(tabId, timeoutMs) {
  return new Promise((resolve) => {
    const done = () => { chrome.tabs.onUpdated.removeListener(onUpd); clearTimeout(t); resolve(); };
    const onUpd = (id, info) => { if (id === tabId && info.status === "complete") done(); };
    const t = setTimeout(done, timeoutMs);
    chrome.tabs.onUpdated.addListener(onUpd);
  });
}

// Runs inside the shop page.
function readPage() {
  const title = document.title || "";
  if (/just a moment|attention required|verify you are human|checking your browser/i.test(title) ||
      document.querySelector("#challenge-form, #challenge-running, .cf-turnstile, #cf-challenge-running")) {
    return { challenge: true };
  }
  window.scrollTo(0, document.body.scrollHeight);
  const body = document.body.cloneNode(true);
  body.querySelectorAll("script, style, noscript, svg, iframe, link, template, video, picture source").forEach((e) => e.remove());
  body.querySelectorAll("img").forEach((i) => { i.removeAttribute("src"); i.removeAttribute("srcset"); });
  return { html: "<html><body>" + body.innerHTML + "</body></html>" };
}

async function capture(tabId, url) {
  await chrome.tabs.update(tabId, { url });
  await waitForLoad(tabId, 60000);
  await sleep(2500); // let the shop's page finish drawing its product list
  for (let waited = 0; waited <= 30000; waited += 3000) {
    let res;
    try {
      [{ result: res }] = await chrome.scripting.executeScript({ target: { tabId }, func: readPage });
    } catch (e) {
      return { status: "error", error: String(e.message || e) };
    }
    if (res && res.html) { await sleep(800); return { status: "ok", html: res.html }; }
    // A "Just a moment" page usually clears by itself in a normal browser. If it asks for a click, we stop.
    await sleep(3000);
  }
  return { status: "blocked" };
}

async function runCollection(how) {
  const s = await settings();
  const log = [];
  const note = async (line) => {
    log.push(new Date().toLocaleTimeString() + " " + line);
    await chrome.storage.local.set({ heartbeat: Date.now(), progress: log.slice(-30) });
  };
  if (!s.server || !s.token) return;
  await chrome.storage.local.set({ running: true, heartbeat: Date.now(), progress: [] });
  let win = null;
  let runId = null;
  try {
    const start = await api(s, "start", {});
    runId = start.run_id;
    await note(`Started (${how}): ${start.jobs.length} category pages to read`);
    win = await chrome.windows.create({ url: "about:blank", state: "minimized", focused: false });
    const tabId = win.tabs[0].id;
    await chrome.declarativeNetRequest.updateSessionRules({
      removeRuleIds: [RULE_ID],
      addRules: [{ id: RULE_ID, priority: 1, action: { type: "block" },
        condition: { tabIds: [tabId], resourceTypes: ["image", "media", "font", "object", "ping", "sub_frame", "websocket"] } }],
    });
    const blocked = new Set();
    for (const job of start.jobs) {
      if (blocked.has(job.shop)) continue;
      let url = job.url;
      let page = 1;
      while (url) {
        const r = await capture(tabId, url);
        const res = await api(s, "page", {
          run_id: runId, job_id: job.id, url, status: r.status, html_gz: r.html ? await gzipBase64(r.html) : null,
        });
        if (r.status === "blocked") {
          blocked.add(job.shop);
          await note(`${job.shop}: the shop asked to verify you're human, skipped for today`);
          break;
        }
        await note(`${job.shop} ${job.category} page ${page}: ${res.found} products (${res.new} new)`);
        url = res.next;
        page++;
        await sleep((s.delaySec + Math.random() * s.delaySec * 0.5) * 1000);
      }
    }
    const fin = await api(s, "finish", { run_id: runId, log });
    await note("Finished: " + Object.entries(fin.categories || {}).map(([k, v]) => `${k} ${v}`).join(", "));
    await chrome.storage.local.set({ lastDone: today(), lastResult: { when: new Date().toISOString(), ok: true, log } });
  } catch (e) {
    await note("Stopped with a problem: " + (e.message || e));
    if (runId) { try { await api(s, "finish", { run_id: runId, log }); } catch (_) { /* ignore */ } }
    await chrome.storage.local.set({ lastResult: { when: new Date().toISOString(), ok: false, error: String(e.message || e), log } });
  } finally {
    await chrome.storage.local.set({ running: false });
    try { await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [RULE_ID] }); } catch (_) { /* ignore */ }
    if (win) { try { await chrome.windows.remove(win.id); } catch (_) { /* already closed */ } }
  }
}
