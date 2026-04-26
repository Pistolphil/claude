const Proxies = (() => {
  const KEY = "proxies.v1";
  let list = []; // [{url, status, lastUsed}]
  let api;

  function load() {
    try {
      list = JSON.parse(localStorage.getItem(KEY) || "[]");
    } catch { list = []; }
    if (!Array.isArray(list)) list = [];
  }
  function save() { localStorage.setItem(KEY, JSON.stringify(list)); }

  function badge(status) {
    const cls = status === "ok" ? "badge-ok"
      : status === "cooldown" ? "badge-cooldown"
      : status === "error" ? "badge-error"
      : "badge-idle";
    const span = document.createElement("span");
    span.className = `badge ${cls}`;
    span.textContent = status || "idle";
    return span;
  }

  function hostOf(url) {
    try {
      const u = new URL(url);
      return `${u.protocol}//${u.hostname}:${u.port || ""}`;
    } catch { return url; }
  }

  function render() {
    const tbody = document.getElementById("proxies-body");
    tbody.innerHTML = "";
    for (const item of list) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.textContent = hostOf(item.url);
      const td2 = document.createElement("td");
      td2.appendChild(badge(item.status || "idle"));
      const td3 = document.createElement("td");
      const del = document.createElement("button");
      del.textContent = "Delete";
      del.addEventListener("click", () => {
        list = list.filter((x) => x !== item);
        save();
        render();
        api.publish("proxies:changed", null);
      });
      td3.appendChild(del);
      tr.append(td1, td2, td3);
      tbody.appendChild(tr);
    }
    document.getElementById("proxies-count").textContent =
      `${list.length} proxies`;
  }

  async function importPaste() {
    const ta = document.getElementById("proxies-paste");
    const text = ta.value;
    if (!text.trim()) return;
    const result = await api.getJSON("/api/proxies/parse", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    const existing = new Set(list.map((x) => x.url));
    let added = 0;
    for (const url of result.valid) {
      if (existing.has(url)) continue;
      existing.add(url);
      list.push({ url, status: "idle" });
      added++;
    }
    save();
    render();
    ta.value = "";

    const invalidEl = document.getElementById("proxies-invalid");
    invalidEl.innerHTML = "";
    for (const inv of result.invalid) {
      const li = document.createElement("li");
      li.textContent = `line ${inv.line}: ${inv.error} (${inv.raw})`;
      invalidEl.appendChild(li);
    }
    document.getElementById("proxies-count").textContent =
      `imported ${added} · invalid ${result.invalid.length} · total ${list.length}`;
    api.publish("proxies:changed", null);
  }

  function getAll() { return list.map((x) => x.url); }

  function setStatus(url, status) {
    const item = list.find((x) => x.url === url);
    if (!item) return;
    item.status = status;
    save();
    render();
  }

  function init(_api) {
    api = _api;
    load();
    render();
    document.getElementById("proxies-import").addEventListener("click", () => {
      importPaste().catch((e) => alert("Parse failed: " + e.message));
    });
    document.getElementById("proxies-clear").addEventListener("click", () => {
      if (!confirm("Clear all proxies?")) return;
      list = [];
      save();
      render();
      api.publish("proxies:changed", null);
    });
  }

  return { init, getAll, setStatus };
})();
