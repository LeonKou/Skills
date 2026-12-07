/* dev-standards bridge protocol 1; self-host as a classic script. */
(() => {
  "use strict";
  if (window.DevBridge) return;
  const protocol = "dev-standards/1";
  const locales = new Set(["zh-Hans", "zh-Hant", "en", "ar"]);
  const valid = s => s && typeof s === "object" && locales.has(s.locale) && Number.isSafeInteger(s.revision) && s.revision >= 0 && Object.keys(s).every(k => ["locale", "revision"].includes(k));
  const packet = (type, payload, session) => ({protocol, type, payload, session});
  function child() {
    if (window.parent === window) throw Error("Child requires iframe");
    let session = null, revision = -1;
    const receive = e => {
      const m = e.data;
      if (e.origin !== location.origin || e.source !== parent || !m || m.protocol !== protocol || typeof m.session !== "string") return;
      if (m.type === "connect") {
        if (session !== m.session) revision = -1;
        session = m.session;
        parent.postMessage(packet("ready", {}, session), location.origin);
      } else if (m.type === "state" && m.session === session && valid(m.payload) && m.payload.revision > revision) {
        revision = m.payload.revision;
        document.documentElement.lang = m.payload.locale;
        document.documentElement.dir = m.payload.locale === "ar" ? "rtl" : "ltr";
        window.dispatchEvent(new CustomEvent("devbridge:state", {detail: Object.freeze({...m.payload})}));
      }
    };
    window.addEventListener("message", receive);
    return {emit(name) {
      if (!["refresh", "close"].includes(name) || !session) throw Error("Unsupported event or not ready");
      parent.postMessage(packet("event", {name}, session), location.origin);
    }, dispose() { window.removeEventListener("message", receive); }};
  }
  function mount(frame, options) {
    const {sdk, css = [], allowedResources, onError = console.error, onEvent = () => {}, timeout = 5000} = options;
    if (!(frame instanceof HTMLIFrameElement) || !Array.isArray(allowedResources) || !valid(options.state)) throw Error("Invalid mount configuration");
    const allow = new Set(allowedResources.map(u => new URL(u, location.href).href));
    const resource = u => {
      const url = new URL(u, location.href);
      if (url.origin !== location.origin || !allow.has(url.href)) throw Error("Resource not allowlisted");
      return url.href;
    };
    const scriptUrl = resource(sdk), styles = css.map(resource);
    let state = {...options.state}, session = "", ready = false, timer, disposed = false;
    const send = (type, payload) => frame.contentWindow.postMessage(packet(type, payload, session), location.origin);
    const receive = e => {
      const m = e.data;
      if (e.origin !== location.origin || e.source !== frame.contentWindow || !m || m.protocol !== protocol || m.session !== session) return;
      if (m.type === "ready") { ready = true; clearTimeout(timer); send("state", state); }
      else if (m.type === "event" && ready && m.payload && Object.keys(m.payload).length === 1 && ["refresh", "close"].includes(m.payload.name)) onEvent(m.payload.name);
    };
    const inject = async () => {
      ready = false; clearTimeout(timer);
      session = crypto.randomUUID();
      const generation = session;
      try {
        const doc = frame.contentDocument;
        if (!doc || frame.contentWindow.location.origin !== location.origin) throw Error("Same-origin iframe required");
        const load = (url, kind) => new Promise((resolve, reject) => {
          const key = kind + ":" + url;
          const existing = Array.from(doc.querySelectorAll("[data-devbridge-resource]")).find(n => n.dataset.devbridgeResource === key);
          if (existing) { if (existing.dataset.loaded === "true") resolve(); else reject(Error("Resource pending or failed")); return; }
          const el = doc.createElement(kind === "css" ? "link" : "script");
          el.dataset.devbridgeResource = key;
          if (kind === "css") { el.rel = "stylesheet"; el.href = url; } else el.src = url;
          const deadline = setTimeout(() => reject(Error("Resource timeout: " + url)), timeout);
          el.onload = () => { clearTimeout(deadline); el.dataset.loaded = "true"; resolve(); };
          el.onerror = () => { clearTimeout(deadline); reject(Error("Resource failed: " + url)); };
          doc.head.append(el);
        });
        await Promise.all(styles.map(u => load(u, "css")));
        await load(scriptUrl, "js");
        if (disposed || generation !== session) return;
        timer = setTimeout(() => onError(Error("Ready handshake timeout")), timeout);
        send("connect", {});
      } catch (error) { if (!disposed) onError(error); }
    };
    frame.addEventListener("load", inject);
    window.addEventListener("message", receive);
    return {update(next) {
      if (!valid(next) || next.revision <= state.revision) throw Error("State revision must increase");
      state = {...next}; if (ready) send("state", state);
    }, reconnect: inject, dispose() { disposed = true; clearTimeout(timer); frame.removeEventListener("load", inject); window.removeEventListener("message", receive); }};
  }
  function selectLocale({query, cookie, acceptLanguage, defaultLocale}) {
    if (!locales.has(defaultLocale)) throw Error("Explicit supported defaultLocale required");
    for (const value of [query, cookie]) if (locales.has(value)) return value;
    if (acceptLanguage) {
      const candidates = acceptLanguage.split(",").map((part, index) => {
        const [tag, ...params] = part.trim().split(";");
        const q = params.find(p => p.trim().startsWith("q="));
        return {tag, q: q ? Number(q.trim().slice(2)) : 1, index};
      }).filter(c => Number.isFinite(c.q) && c.q > 0 && c.q <= 1).sort((a, b) => b.q - a.q || a.index - b.index);
      for (const c of candidates) if (locales.has(c.tag)) return c.tag;
    }
    return defaultLocale;
  }
  function formatTime(ms) {
    if (!Number.isSafeInteger(ms)) throw Error("Integer milliseconds required");
    const d = new Date(ms); if (!Number.isFinite(d.getTime())) throw Error("Invalid date");
    const pad = n => String(n).padStart(2, "0");
    return `${String(d.getFullYear()).padStart(4, "0")}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }
  window.DevBridge = Object.freeze({mount, child, selectLocale, formatTime});
  if (window.parent !== window) window.DevBridgeChild = child();
})();
