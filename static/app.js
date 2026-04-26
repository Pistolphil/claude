/* global Tasks, Emails, Proxies, Settings */
const App = (() => {
  const state = {
    target: null,
    consent: { accepted: false, reference: "", accepted_at: null },
    eventSource: null,
  };

  const subscribers = new Set();

  function on(evt) { return (cb) => { subscribers.add({ evt, cb }); }; }
  function publish(evt, payload) {
    for (const s of subscribers) if (s.evt === evt) s.cb(payload);
  }

  async function getJSON(url, opts = {}) {
    const r = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (!r.ok) {
      const text = await r.text();
      throw new Error(`${r.status}: ${text}`);
    }
    return r.json();
  }

  async function refreshConfig() {
    const cfg = await getJSON("/api/config");
    state.target = { url: cfg.target_url, method: cfg.target_method };
    state.consent = cfg.consent || { accepted: false, reference: "" };
    document.getElementById("target-banner").textContent =
      `Target: ${state.target.method} ${state.target.url}`;
    publish("config", cfg);
  }

  function selectTab(name) {
    document.querySelectorAll(".tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === name);
    });
    document.querySelectorAll(".view").forEach((v) => {
      v.classList.toggle("active", v.id === `view-${name}`);
    });
    publish("tab", name);
  }

  function startEventStream() {
    if (state.eventSource) state.eventSource.close();
    const es = new EventSource("/api/run/events");
    es.onmessage = (e) => {
      let evt;
      try { evt = JSON.parse(e.data); } catch { return; }
      publish("event", evt);
    };
    es.onerror = () => {
      // EventSource auto-reconnects; nothing to do.
    };
    state.eventSource = es;
  }

  function init() {
    document.querySelectorAll(".tab").forEach((b) => {
      b.addEventListener("click", () => selectTab(b.dataset.tab));
    });
    refreshConfig().catch((e) => console.error("config load failed", e));
    startEventStream();

    if (typeof Emails !== "undefined") Emails.init({ on, publish, getJSON });
    if (typeof Proxies !== "undefined") Proxies.init({ on, publish, getJSON });
    if (typeof Tasks !== "undefined") Tasks.init({ on, publish, getJSON, state });
    if (typeof Settings !== "undefined") Settings.init({ on, publish, getJSON, state, refreshConfig });
  }

  return { init, on, publish, getJSON, state };
})();
