const Emails = (() => {
  const KEY = "emails.v1";
  const RX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  let list = []; // [{email, on}]
  let api;

  function load() {
    try {
      list = JSON.parse(localStorage.getItem(KEY) || "[]");
    } catch { list = []; }
    if (!Array.isArray(list)) list = [];
  }
  function save() { localStorage.setItem(KEY, JSON.stringify(list)); }

  function render() {
    const tbody = document.getElementById("emails-body");
    tbody.innerHTML = "";
    for (const item of list) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !!item.on;
      cb.addEventListener("change", () => {
        item.on = cb.checked;
        save();
        api.publish("emails:changed", null);
      });
      td1.appendChild(cb);
      const td2 = document.createElement("td");
      td2.textContent = item.email;
      const td3 = document.createElement("td");
      const del = document.createElement("button");
      del.textContent = "Delete";
      del.addEventListener("click", () => {
        list = list.filter((x) => x !== item);
        save();
        render();
        api.publish("emails:changed", null);
      });
      td3.appendChild(del);
      tr.append(td1, td2, td3);
      tbody.appendChild(tr);
    }
    const enabled = list.filter((x) => x.on).length;
    document.getElementById("emails-count").textContent =
      `${enabled} enabled / ${list.length} total`;
  }

  function importPaste() {
    const ta = document.getElementById("emails-paste");
    const lines = ta.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    let valid = 0, invalid = 0, dup = 0;
    const existing = new Set(list.map((x) => x.email.toLowerCase()));
    for (const line of lines) {
      const lower = line.toLowerCase();
      if (!RX.test(line)) { invalid++; continue; }
      if (existing.has(lower)) { dup++; continue; }
      existing.add(lower);
      list.push({ email: line, on: true });
      valid++;
    }
    save();
    render();
    ta.value = "";
    document.getElementById("emails-count").textContent =
      `imported ${valid} · duplicates ${dup} · invalid ${invalid} · total ${list.length}`;
    api.publish("emails:changed", null);
  }

  function getEnabled() {
    return list.filter((x) => x.on).map((x) => x.email);
  }

  function init(_api) {
    api = _api;
    load();
    render();
    document.getElementById("emails-import").addEventListener("click", importPaste);
    document.getElementById("emails-clear").addEventListener("click", () => {
      if (!confirm("Clear all emails?")) return;
      list = [];
      save();
      render();
      api.publish("emails:changed", null);
    });
  }

  return { init, getEnabled };
})();
