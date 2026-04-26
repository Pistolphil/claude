const Tasks = (() => {
  const LOG_KEY = "tasklog.v1";
  const LOG_CAP = 1000;
  let log = [];
  let api;
  let counts = { queued: 0, in_flight: 0, success: 0, failed: 0, error: 0, cancelled: 0, dropped: 0 };
  let running = false;

  function loadLog() {
    try { log = JSON.parse(localStorage.getItem(LOG_KEY) || "[]"); } catch { log = []; }
    if (!Array.isArray(log)) log = [];
  }
  function saveLog() {
    if (log.length > LOG_CAP) log = log.slice(log.length - LOG_CAP);
    localStorage.setItem(LOG_KEY, JSON.stringify(log));
  }

  function fmtTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleTimeString();
  }
  function hostOf(url) {
    if (!url) return "";
    try { const u = new URL(url); return `${u.hostname}:${u.port || ""}`; } catch { return url; }
  }

  function appendRow(evt) {
    const tbody = document.getElementById("log-body");
    const tr = document.createElement("tr");
    tr.classList.add("expandable");
    const cells = [
      fmtTime(evt.ts),
      evt.email || "",
      hostOf(evt.proxy),
      evt.status == null ? "—" : String(evt.status),
      evt.outcome || "",
      evt.latency_ms == null ? "—" : String(evt.latency_ms),
    ];
    cells.forEach((c, i) => {
      const td = document.createElement("td");
      if (i === 4) td.className = `outcome-${evt.outcome}`;
      td.textContent = c;
      tr.appendChild(td);
    });
    let expanded = false;
    tr.addEventListener("click", () => {
      if (expanded) {
        if (tr.nextSibling && tr.nextSibling.classList?.contains("body-row")) {
          tr.parentNode.removeChild(tr.nextSibling);
        }
        expanded = false;
      } else {
        const br = document.createElement("tr");
        br.className = "body-row";
        const td = document.createElement("td");
        td.colSpan = 6;
        td.className = "body-cell";
        td.textContent = evt.body || "(no body)";
        br.appendChild(td);
        tr.parentNode.insertBefore(br, tr.nextSibling);
        expanded = true;
      }
    });
    if (tbody.firstChild) tbody.insertBefore(tr, tbody.firstChild);
    else tbody.appendChild(tr);

    // trim DOM if huge
    while (tbody.children.length > LOG_CAP) tbody.removeChild(tbody.lastChild);
    document.getElementById("log-empty").style.display = "none";
  }

  function renderCounts() {
    document.getElementById("counters").textContent =
      `queued ${counts.queued} · in-flight ${counts.in_flight} · ` +
      `success ${counts.success} · failed ${counts.failed} · error ${counts.error}` +
      (counts.dropped ? ` · dropped ${counts.dropped}` : "") +
      (counts.cancelled ? ` · cancelled ${counts.cancelled}` : "");
    document.getElementById("start-btn").disabled = running || !canStart();
    document.getElementById("stop-btn").disabled = !running;
  }

  function canStart() {
    const consent = api.state?.consent?.accepted;
    const emails = Emails.getEnabled();
    const proxies = Proxies.getAll();
    const banner = document.getElementById("run-banner");
    const reasons = [];
    if (!consent) reasons.push("authorization consent not accepted (see Settings)");
    if (emails.length === 0) reasons.push("no enabled emails (see Emails tab)");
    if (proxies.length === 0) reasons.push("no proxies (see Proxies tab)");
    banner.textContent = reasons.length ? `Cannot start: ${reasons.join("; ")}.` : "";
    banner.classList.toggle("error", reasons.length > 0);
    return reasons.length === 0;
  }

  async function start() {
    if (!canStart()) return;
    const emails = Emails.getEnabled();
    const proxies = Proxies.getAll();
    try {
      const r = await api.getJSON("/api/run/start", {
        method: "POST",
        body: JSON.stringify({ emails, proxies }),
      });
      if (!r.ok) {
        alert("Start failed: " + (r.error || "unknown"));
        return;
      }
    } catch (e) {
      alert("Start failed: " + e.message);
    }
  }

  async function stop() {
    try { await api.getJSON("/api/run/stop", { method: "POST" }); }
    catch (e) { alert("Stop failed: " + e.message); }
  }

  async function refreshStatus() {
    try {
      const s = await api.getJSON("/api/run/status");
      counts = { ...counts, ...s };
      running = !!s.running;
      renderCounts();
    } catch {}
  }

  function clearLog() {
    log = [];
    saveLog();
    document.getElementById("log-body").innerHTML = "";
    document.getElementById("log-empty").style.display = "";
  }

  function init(_api) {
    api = _api;
    loadLog();
    document.getElementById("log-empty").style.display = log.length ? "none" : "";
    for (const evt of log.slice(-200)) appendRow(evt);

    document.getElementById("start-btn").addEventListener("click", start);
    document.getElementById("stop-btn").addEventListener("click", stop);
    document.getElementById("clear-log-btn").addEventListener("click", clearLog);

    api.on("event")((evt) => {
      if (evt.type === "result") {
        log.push(evt);
        saveLog();
        appendRow(evt);
        if (evt.proxy) {
          const status = evt.outcome === "success" ? "ok"
            : evt.outcome === "error" ? "cooldown" : "ok";
          Proxies.setStatus(evt.proxy, status);
        }
        refreshStatus();
      } else if (evt.type === "start" || evt.type === "done") {
        refreshStatus();
      }
    });

    api.on("config")(() => { renderCounts(); });
    api.on("emails:changed")(() => { renderCounts(); });
    api.on("proxies:changed")(() => { renderCounts(); });

    refreshStatus();
    setInterval(refreshStatus, 5000);
  }

  return { init };
})();
