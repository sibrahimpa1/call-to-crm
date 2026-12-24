/* The call as something you can play: who speaks when, where the quotes are, and the lines read aloud by the
   browser's own voices (this demo has no recordings). Without a local voice the playhead moves at reading pace. */
(function (A) {
  "use strict";
  var S = A.S, R = A.R, esc = A.esc, BARS = 110, P = { on: false, rate: 1, mute: false, timer: null, id: 0 };
  A.quoted = function (c) { var m = {}; c.items.forEach(function (i) { if (i.line != null) (m[i.line] = m[i.line] || []).push(i); }); return m; };
  function bad(list) { return list.some(function (i) { return R.blocked(i) && i.state === "proposed"; }); }
  function end(c, k) { return k + 1 < c.lines.length ? c.lines[k + 1].t : c.duration; }

  /* one bar per slice of the call; its height is the length of the word spoken there */
  A.wave = function (c, n) {
    var h = "", k = -1;
    for (var i = 0; i < n; i++) {
      var t = c.duration * (i + 0.5) / n;
      while (k + 1 < c.lines.length && c.lines[k + 1].t <= t) k++;
      if (k < 0) { h += "<i></i>"; continue; }
      var l = c.lines[k], w = l.text.split(/\s+/), at = Math.min(w.length - 1, Math.floor(w.length * (t - l.t) / Math.max(1, end(c, k) - l.t)));
      h += '<i class="' + (A.ours(l.who) ? "us" : "them") + '" style="height:' + Math.min(100, 22 + 9 * w[at].length) + '%"></i>';
    }
    return h;
  };
  function reached(c) { return S.line == null ? 0 : c.lines[S.line].t / c.duration; }

  A.player = function (c) {
    var ev = A.quoted(c), l = S.line == null ? null : c.lines[S.line], pc = function (t) { return (100 * t / c.duration).toFixed(2) + "%"; };
    var sides = Object.keys(c.speakers).map(function (w) { return '<span class="spk">' + A.face(c.speakers[w], A.ours(w) ? "on" : "") + esc(A.first(w)) + "</span>"; }).join("");
    return '<section class="card hero player" id="tape" aria-label="Call player">' + '<div class="pl-top"><div class="spks">' + sides + '</div><output><b id="now">' + A.mmss(l ? l.t : 0) + "</b> / " + A.mmss(c.duration) + "</output></div>" +
      '<div id="scrub" role="slider" tabindex="0" aria-label="Position in the call" aria-valuemin="0" aria-valuemax="' + (c.lines.length - 1) + '" aria-valuenow="' + (S.line || 0) + '" aria-valuetext="' + (l ? esc(A.mmss(l.t) + ", " + A.name(l.who)) : "Start") + '">' +
      '<div class="wave">' + A.wave(c, BARS) + "</div>" + Object.keys(ev).map(function (n) { return '<b class="' + (bad(ev[n]) ? "bad" : "") + '" style="left:' + pc(c.lines[n].t) + '"></b>'; }).join("") + '<u style="left:' + pc(l ? l.t : 0) + '"></u></div>' +
      '<div class="pl-ctl">' + A.btn("", "quote-prev", { icon: "skip-back", bare: 1, cls: "ctl", aria: "Previous quote" }) + A.btn("", "play", { icon: P.on ? "pause" : "play", bare: 1, cls: "ctl play", aria: P.on ? "Pause" : "Play, read aloud" }) + A.btn("", "quote-next", { icon: "skip-forward", bare: 1, cls: "ctl", aria: "Next quote" }) +
      '<p class="cap" id="cap">' + (l ? A.text(l.text) : esc(A.words(Object.keys(ev).length, "quoted line"))) + "</p>" + A.btn(P.rate + "×", "speed", { bare: 1, cls: "ctl txt", aria: "Speed " + P.rate + " times" }) + A.btn("", "mute", { icon: P.mute ? "volume-x" : "volume-2", bare: 1, cls: "ctl", aria: "Sound", pressed: !P.mute }) + "</div></section>";
  };

  /* moves the playhead without rebuilding the page, so an open edit is never touched */
  A.track = function (c, scroll) {
    var el = A.$("#scrub"); if (!el) return;
    var l = c.lines[S.line == null ? 0 : S.line], f = reached(c), bars = el.querySelectorAll(".wave i");
    bars.forEach(function (b, i) { b.classList.toggle("past", (i + 0.5) / bars.length < f); });
    el.querySelector("u").style.left = 100 * f + "%";
    el.setAttribute("aria-valuenow", S.line || 0); el.setAttribute("aria-valuetext", A.mmss(l.t) + ", " + A.name(l.who));
    if (!scroll) return;
    A.$("#now").textContent = A.mmss(l.t); A.$("#cap").innerHTML = A.text(l.text);
    document.querySelectorAll(".lines .now").forEach(function (x) { x.classList.remove("now"); });
    var li = A.$("#L" + S.line), box = li && li.closest(".tx"); if (!li) return;
    li.classList.add("now");
    if (box.scrollHeight > box.clientHeight + 1) box.scrollTo({ top: li.offsetTop - box.clientHeight / 3, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
  };

  /* ---------- playing */
  function voice(ours) {
    var vs = window.speechSynthesis ? speechSynthesis.getVoices().filter(function (v) { return v.localService && /^en/i.test(v.lang); }) : [];
    return vs.length ? vs[ours ? 0 : Math.min(vs.length - 1, 1)] : null;
  }
  function quiet() { clearTimeout(P.timer); P.id++; if (window.speechSynthesis) speechSynthesis.cancel(); }
  function step() {
    var c = A.call(S.call), my, l = c.lines[S.line], v = P.mute ? null : voice(A.ours(l.who)), text = l.text.replace(/\[(\w+)\]/g, "$1 removed");
    quiet(); my = P.id;
    A.track(c, true);
    var next = function () { if (!P.on || my !== P.id) return; if (S.line + 1 < c.lines.length) { S.line++; step(); } else A.pause(); };
    if (!v) { P.timer = setTimeout(next, Math.max(900, text.length * 55 / P.rate)); return; }
    var u = new SpeechSynthesisUtterance(text);
    u.voice = v; u.rate = P.rate; u.pitch = A.ours(l.who) ? 1 : 0.85; u.onend = next; u.onerror = function () { if (my === P.id) P.timer = setTimeout(next, text.length * 55 / P.rate); };
    speechSynthesis.speak(u);
  }
  function face() { var b = A.$('[data-act="play"]'); if (b) { b.innerHTML = A.icon(P.on ? "pause" : "play"); b.setAttribute("aria-label", P.on ? "Pause" : "Play, read aloud"); } }
  A.pause = function () { if (!P.on) return; P.on = false; quiet(); face(); };
  A.resume = function () { if (P.on) step(); };      // after a jump, carry on from there
  A.acts.play = function () {
    if (P.on) return A.pause();
    var c = A.call(S.call);
    if (S.line == null || S.line >= c.lines.length - 1) S.line = 0;
    P.on = true; face(); step();
  };
  A.acts.speed = function () { P.rate = { 1: 1.5, 1.5: 2, 2: 1 }[P.rate]; var b = A.$('[data-act="speed"]'); b.textContent = P.rate + "×"; b.setAttribute("aria-label", "Speed " + P.rate + " times"); A.resume(); };
  A.acts.mute = function () { P.mute = !P.mute; var b = A.$('[data-act="mute"]'); b.innerHTML = A.icon(P.mute ? "volume-x" : "volume-2"); b.setAttribute("aria-pressed", !P.mute); A.resume(); };
  window.addEventListener("pagehide", function () { A.pause(); });

  /* ---------- moving by hand */
  function toLine(n) {
    var c = A.call(S.call), hit = (A.quoted(c)[n] || [])[0];
    A.go(c, Math.max(0, Math.min(c.lines.length - 1, n)), hit && hit.id);
  }
  function hop(dir) {
    var ks = Object.keys(A.quoted(A.call(S.call))).map(Number).sort(function (a, b) { return a - b; });
    if (!ks.length) return toLine((S.line == null ? -1 : S.line) + dir);
    var nx = dir > 0 ? ks.filter(function (k) { return S.line == null || k > S.line; })[0] : ks.filter(function (k) { return S.line != null && k < S.line; }).pop();
    toLine(nx == null ? (dir > 0 ? ks[0] : ks[ks.length - 1]) : nx);
  }
  A.acts["quote-next"] = function () { hop(1); };
  A.acts["quote-prev"] = function () { hop(-1); };
  A.acts.seek = function (id, arg) { toLine(+arg); };
  document.addEventListener("pointerdown", function (e) {
    var s = e.target.closest("#scrub"); if (!s) return;
    var c = A.call(S.call), b = s.getBoundingClientRect(), t = c.duration * (e.clientX - b.left) / b.width, n = 0;
    c.lines.forEach(function (l, k) { if (l.t <= t) n = k; });
    e.preventDefault(); toLine(n); A.$("#scrub").focus({ preventScroll: true });
  });
  document.addEventListener("keydown", function (e) {
    if (e.target.id !== "scrub") return;
    var k = S.line == null ? -1 : S.line, last = A.call(S.call).lines.length - 1, to = { ArrowRight: k + 1, ArrowUp: k + 1, ArrowLeft: k - 1, ArrowDown: k - 1, Home: 0, End: last, PageUp: k + 3, PageDown: k - 3 }[e.key];
    if (e.key === " ") { e.preventDefault(); A.acts.play(); }
    if (to != null) { e.preventDefault(); toLine(to); }
  });
})(App);
