const Settings = (() => {
  let api;

  async function loadDiscord() {
    const d = await api.getJSON("/api/settings/discord");
    document.getElementById("discord-url").value = d.webhook_url || "";
  }

  async function saveDiscord() {
    const url = document.getElementById("discord-url").value.trim();
    const r = await api.getJSON("/api/settings/discord", {
      method: "PUT",
      body: JSON.stringify({ webhook_url: url }),
    });
    document.getElementById("discord-result").textContent = r.ok ? "saved" : (r.error || "failed");
  }

  async function testDiscord() {
    const el = document.getElementById("discord-result");
    el.textContent = "testing…";
    try {
      const r = await api.getJSON("/api/settings/discord/test", { method: "POST" });
      el.textContent = r.ok
        ? `✓ ${r.status}`
        : `✗ ${r.error || ("HTTP " + r.status)}`;
    } catch (e) {
      el.textContent = "✗ " + e.message;
    }
  }

  function loadConsent() {
    const c = api.state.consent || {};
    document.getElementById("consent-accepted").checked = !!c.accepted;
    document.getElementById("consent-ref").value = c.reference || "";
    const status = document.getElementById("consent-status");
    status.textContent = c.accepted
      ? `accepted ${c.accepted_at || ""}`
      : "not accepted — runs are blocked";
  }

  async function saveConsent() {
    const accepted = document.getElementById("consent-accepted").checked;
    const reference = document.getElementById("consent-ref").value.trim();
    if (accepted && !reference) {
      alert("Please enter an authorization reference (ticket / contract).");
      return;
    }
    await api.getJSON("/api/settings/consent", {
      method: "PUT",
      body: JSON.stringify({ accepted, reference }),
    });
    await api.refreshConfig();
    loadConsent();
  }

  function renderTarget() {
    const t = api.state.target;
    if (!t) return;
    document.getElementById("target-display").textContent = `${t.method} ${t.url}`;
  }

  function init(_api) {
    api = _api;
    document.getElementById("discord-save").addEventListener("click", () => {
      saveDiscord().catch((e) => alert("Save failed: " + e.message));
    });
    document.getElementById("discord-test").addEventListener("click", testDiscord);
    document.getElementById("consent-save").addEventListener("click", () => {
      saveConsent().catch((e) => alert("Save failed: " + e.message));
    });
    api.on("config")(() => { renderTarget(); loadConsent(); });
    loadDiscord().catch((e) => console.error("discord load failed", e));
  }

  return { init };
})();
