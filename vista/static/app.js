"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
let state = null, toastTimer = 0, picked = null, busy = false, checking = false;
const page = document.documentElement.dataset;
const installed = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 1600);
}
async function api(path, body) {
  const opt = body === undefined ? { signal: AbortSignal.timeout(20000) } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || "Request failed");
  return j;
}
const getPath = (o, k) => k.split(".").reduce((a, p) => a[p], o);
const setPath = (k, v) => k.split(".").reduceRight((acc, p) => ({ [p]: acc }), v);

async function save(key, value) {
  try { state = await api("/api/config", setPath(key, value)); render(); toast("SAVED"); }
  catch (e) { toast(e.message.toUpperCase()); }
}
function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids);
  return n;
}

function render() {
  const c = state.config, s = state.status;
  $("#status").textContent = s.setup ? "SETUP MODE" : s.alert ? s.alert.toUpperCase() : s.temp === null ? (s.error ? "NO WEATHER YET" : "LOADING...") : `${s.temp}\u00B0 ${s.label}`.toUpperCase();
  $("#place").textContent = c.location.name.toUpperCase();
  $("#net").textContent = (s.setup ? "SETUP HOTSPOT" : s.wifi || "NOT CONNECTED").toUpperCase() + (s.ip ? "  " + s.ip : "");
  $("#foot").textContent = (s.updated_min === null ? "NO WEATHER YET" : `WEATHER UPDATED ${s.updated_min} MIN AGO`) + (s.screen ? "" : " / NO OLED FOUND") + (s.error ? " / " + s.error.toUpperCase() : "");
  $$(".seg").forEach(seg => {
    const v = String(getPath(c, seg.dataset.key));
    $$("button", seg).forEach(b => b.classList.toggle("on", b.dataset.val === v));
  });
  $$("input[data-key]").forEach(i => {
    if (document.activeElement === i) return;
    const v = getPath(c, i.dataset.key);
    if (i.type === "checkbox") i.checked = !!v; else i.value = v;
  });
  $$(".step").forEach(st => { $("b", st).textContent = getPath(c, st.dataset.key); });
  $(".keys [data-key=select]").classList.toggle("on", s.paused);
  $("#version").textContent = "VERSION " + String(s.version).toUpperCase();
  const note = s.update_offer ? `VERSION ${s.update_offer} IS READY. PRESS THE MIDDLE BUTTON ON THE STATION TO INSTALL IT.`
    : s.update_failed ? s.update_failed.toUpperCase() : "";
  if (!checking) { $("#upnote").textContent = note; $("#upnote").hidden = !note; }

  // how to add the app: from the .local name, because the icon keeps the address it was added from
  $("#install").hidden = installed || s.setup || !/iPhone|iPad/.test(navigator.userAgent);
  $("#install-here").hidden = location.hostname !== page.host;
  $("#install-there").hidden = !$("#install-here").hidden;

  // screens: enabled ones in order (with move arrows), then the rest
  const box = $("#screens"); box.textContent = "";
  const names = Object.fromEntries(state.all_screens.map(x => [x.id, x.name]));
  const order = [...c.screens, ...state.all_screens.map(x => x.id).filter(id => !c.screens.includes(id))];
  order.forEach(id => {
    const on = c.screens.includes(id), i = c.screens.indexOf(id);
    const cb = el("input", { type: "checkbox", checked: on });
    cb.onchange = () => {
      const next = on ? c.screens.filter(x => x !== id) : [...c.screens, id];
      if (!next.length) { cb.checked = true; return toast("KEEP AT LEAST ONE"); }
      save("screens", next);
    };
    const label = el("label", { className: "check grow" }, cb, el("i"), names[id].toUpperCase() + (id === "indoor" && !s.sensor ? " (NO SENSOR)" : ""));
    const row = el("div", {}, label);
    if (on) {
      const mv = d => () => { const a = [...c.screens]; const j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; save("screens", a); };
      row.append(el("button", { className: "mini", textContent: "\u25B2", onclick: mv(-1), ariaLabel: "Move " + names[id] + " up", disabled: i === 0 }),
                 el("button", { className: "mini", textContent: "\u25BC", onclick: mv(1), ariaLabel: "Move " + names[id] + " down", disabled: i === c.screens.length - 1 }));
    }
    box.append(row);
  });
}

async function load() {
  let next;
  try { next = await api("/api/state"); }
  catch (e) { $("#status").textContent = "CAN'T REACH THE STATION. CHECK THAT IT IS PLUGGED IN AND THIS DEVICE IS ON THE SAME WI-FI."; return; }
  // an app has no reload button, so fetch the matching page once a new version is running
  if (next.status.running !== page.running) return location.reload();
  state = next; render();
}

// settings controls
document.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  const seg = b.closest(".seg"), step = b.closest(".step"), keys = b.closest(".keys");
  if (seg) { const v = b.dataset.val; save(seg.dataset.key, v === "true" ? true : v === "false" ? false : v); }
  else if (step) {
    const cur = getPath(state.config, step.dataset.key);
    const v = Math.max(+step.dataset.min, Math.min(+step.dataset.max, cur + (+b.dataset.d) * (+step.dataset.step)));
    if (v !== cur) save(step.dataset.key, v);
  }
  else if (keys) api("/api/button", { name: b.dataset.key }).then(() => { tick(); setTimeout(load, 200); }).catch(() => {});
});
document.addEventListener("change", e => {
  const i = e.target; if (!i.dataset || !i.dataset.key) return;
  save(i.dataset.key, i.type === "checkbox" ? i.checked : i.type === "range" ? +i.value : i.value);
});

// location search
$("#find").addEventListener("submit", async e => {
  e.preventDefault();
  const box = $("#results"); box.textContent = "";
  const q = $("#q").value.trim(); if (q.length < 2) return;
  toast("SEARCHING");
  try {
    const r = await api("/api/geocode?q=" + encodeURIComponent(q));
    if (!r.results.length) return toast(r.error ? "NO INTERNET" : "NOTHING FOUND");
    r.results.forEach(p => box.append(el("button", { type: "button", textContent: p.name.toUpperCase(),
      onclick: () => { box.textContent = ""; $("#q").value = ""; save("location", p); } })));
  } catch (err) { toast("SEARCH FAILED"); }
});

// wi-fi
$("#scan").addEventListener("click", async () => {
  const box = $("#nets"); box.textContent = ""; toast("LOOKING");
  try {
    const r = await api("/api/wifi");
    if (!r.networks.length) return toast("NONE FOUND");
    r.networks.forEach(n => {
      const bars = "\u2588".repeat(Math.max(1, Math.round(n.signal / 25)));
      box.append(el("button", { type: "button", onclick: () => { picked = n; $("#ssid").textContent = n.ssid; $("#join").hidden = false; $("#pw").hidden = !n.secure; $("#pw").value = ""; if (n.secure) $("#pw").focus(); } },
        el("span", { className: "grow", textContent: n.ssid }), el("span", { className: "sig", textContent: bars })));
    });
  } catch (e) { toast("SCAN FAILED"); }
});
$("#join").addEventListener("submit", async e => {
  e.preventDefault(); if (!picked) return;
  const again = installed ? "OPEN THIS APP AGAIN" : "RELOAD THIS PAGE";
  try {
    const name = picked.ssid;
    const r = await api("/api/wifi", { ssid: name, password: $("#pw").value });
    $("#join").hidden = true; $("#nets").textContent = "";
    const box = $("#joined"); box.textContent = ""; box.hidden = false;
    [ "JOINING " + name.toUpperCase() + ". THIS TAKES ABOUT A MINUTE.",
      r.setup ? "THE VISTA-SETUP HOTSPOT IS NOW TURNING OFF, SO THIS PAGE WILL STOP RESPONDING. THAT IS NORMAL."
              : "THIS PAGE MAY STOP RESPONDING WHILE THE STATION CHANGES NETWORKS.",
      "WATCH THE STATION'S SCREEN. WHEN IT SAYS WI-FI JOINED, PUT THIS PHONE BACK ON " + name.toUpperCase() +
        " AND OPEN THE ADDRESS ON THE SCREEN, OR:",
      "http://" + r.host,
      "IF THE SCREEN SAYS IT COULD NOT JOIN" + (r.setup ? `, JOIN VISTA-SETUP AGAIN, ${again} AND TRY AGAIN.` : `, ${again} AND TRY AGAIN.`)
    ].forEach(t => box.append(el("p", { className: "value", textContent: t })));
    box.scrollIntoView({ block: "nearest" });
    toast("JOINING - WATCH THE SCREEN");
  } catch (err) { toast(err.message.toUpperCase()); }
});
$("#refresh").addEventListener("click", () => api("/api/refresh", {}).then(() => { toast("UPDATING"); setTimeout(load, 3000); }).catch(() => toast("FAILED")));

// updates
$("#upcheck").addEventListener("click", async () => {
  const n = $("#upnote");
  n.textContent = "LOOKING FOR A NEWER VERSION. THIS CAN TAKE A MINUTE..."; n.hidden = false; checking = true;
  try {
    const r = await api("/api/update/check", {});
    checking = false;
    if (r.newer) await load(); else { n.textContent = "THIS IS THE NEWEST VERSION."; }
  } catch (e) { checking = false; n.textContent = e.message.toUpperCase(); }
});

// live view of the OLED
function tick() {
  if (busy || document.hidden) return;
  busy = true;
  const img = new Image();
  img.onload = () => { $("#screen").src = img.src; busy = false; };
  img.onerror = () => { busy = false; };
  img.src = "/screen.png?t=" + Date.now();
}
// coming back to the app: catch up now, not at the next timer
document.addEventListener("visibilitychange", () => { if (!document.hidden) { busy = false; tick(); load(); } });
setInterval(tick, 1000);
setInterval(load, 20000);
load();
