// Language chips, tabs, "show more / show less" and the daily poll.
// The page is complete HTML without this file: every tab's first panel shows and every list shows all rows.
(function () {
  "use strict";

  function store(op, key, value) {
    try {
      if (op === "get") return window.localStorage.getItem(key);
      window.localStorage.setItem(key, value);
    } catch (e) { /* private mode or blocked: carry on without saving */ }
    return null;
  }
  var BN_DIGITS = "০১২৩৪৫৬৭৮৯";
  function bnNum(x) { return String(x).replace(/\d/g, function (d) { return BN_DIGITS.charAt(+d); }); }

  // ---------- Tabs: [data-tabs] holds buttons [data-tab] and panels [data-panel].
  document.querySelectorAll("[data-tabs]").forEach(function (box) {
    var buttons = box.querySelectorAll("[data-tab]");
    var panels = box.querySelectorAll("[data-panel]");
    function show(name) {
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-tab") === name ? "true" : "false"); });
      panels.forEach(function (p) { p.hidden = p.getAttribute("data-panel") !== name; });
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () { show(b.getAttribute("data-tab")); });
    });
  });

  // ---------- Language chips (BN / EN) and collapsible lists.
  var lang = "";
  var saved = store("get", "bb-lang");
  if (saved === "bn" || saved === "en") lang = saved;

  var groups = [];
  document.querySelectorAll(".cgroup").forEach(function (g) {
    var cards = g.querySelectorAll(".card");
    cards.forEach(function (c) { c.classList.remove("extra"); });
    var btn = g.querySelector(".more");
    var state = { el: g, btn: btn, open: false, initial: parseInt(g.getAttribute("data-initial"), 10) || 8 };
    groups.push(state);
    if (btn) {
      btn.addEventListener("click", function () {
        state.open = !state.open;
        refresh(state);
        if (!state.open) {
          var sec = g.closest("section") || g;
          if (sec.getBoundingClientRect().top < 0) sec.scrollIntoView({ block: "start" });
        }
      });
    }
  });

  function refresh(state) {
    var shown = 0, folded = 0;
    state.el.querySelectorAll(".card").forEach(function (c) {
      if (lang && c.getAttribute("data-lang") !== lang) { c.hidden = true; return; }
      shown += 1;
      var fold = !state.open && shown > state.initial;
      c.hidden = fold;
      if (fold) folded += 1;
    });
    var btn = state.btn;
    if (!btn) return;
    if (shown <= state.initial) { btn.hidden = true; return; }
    btn.hidden = false;
    var digits = btn.getAttribute("data-bn") ? bnNum : String;
    btn.textContent = state.open
      ? btn.getAttribute("data-less")
      : btn.getAttribute("data-more") + " (" + digits(folded) + ")";
    btn.setAttribute("aria-expanded", state.open ? "true" : "false");
  }

  function applyLang() {
    document.querySelectorAll(".lb-row").forEach(function (r) {
      r.hidden = !!lang && r.getAttribute("data-lang") !== lang;
    });
    // Cards outside a collapsible list (archive and topic pages).
    document.querySelectorAll(".card").forEach(function (c) {
      if (!c.closest(".cgroup")) c.hidden = !!lang && c.getAttribute("data-lang") !== lang;
    });
    groups.forEach(refresh);
    document.querySelectorAll(".langsw button").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-f") === lang ? "true" : "false");
    });
  }

  document.querySelectorAll(".langsw button").forEach(function (b) {
    b.addEventListener("click", function () {
      var f = b.getAttribute("data-f");
      lang = lang === f ? "" : f; // pressing the active chip again shows everything
      store("set", "bb-lang", lang);
      applyLang();
    });
  });
  applyLang();

  // ---------- Daily poll. One vote per browser. Totals show only when a database address is set.
  var box = document.getElementById("poll");
  if (!box) return;
  var pollId = box.getAttribute("data-poll");
  var count = parseInt(box.getAttribute("data-n"), 10) || 0;
  var backend = (box.getAttribute("data-backend") || "").replace(/\/+$/, "");
  var num = box.getAttribute("data-bn") ? bnNum : String;
  var key = "bb-poll-" + pollId;
  var opts = box.querySelectorAll(".poll-opt");
  var status = box.querySelector(".poll-status");

  function setStatus(text) { status.textContent = text; }

  function lock(mine) {
    box.classList.add("voted");
    opts.forEach(function (b) {
      b.disabled = true;
      b.classList.toggle("mine", mine !== null && +b.getAttribute("data-i") === mine);
    });
  }

  function showCounts(data) {
    var counts = [], total = 0, i;
    for (i = 0; i < count; i++) {
      var v = data && data[i] ? Number(data[i]) : 0;
      counts.push(isFinite(v) && v > 0 ? v : 0);
      total += counts[i];
    }
    box.classList.add("results");
    opts.forEach(function (b, idx) {
      var pct = total ? Math.round(100 * counts[idx] / total) : 0;
      b.querySelector(".po-bar").style.width = pct + "%";
      b.querySelector(".po-pct").textContent = num(pct) + "%";
    });
    setStatus(num(total) + box.getAttribute("data-votes"));
  }

  function loadCounts() {
    return fetch(backend + "/polls/" + encodeURIComponent(pollId) + ".json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("bad status"); return r.json(); })
      .then(showCounts)
      .catch(function () { setStatus(box.getAttribute("data-failed")); });
  }

  function afterVote(mine) {
    lock(mine);
    if (backend) { loadCounts(); return; }
    var label = opts[mine] ? opts[mine].querySelector(".po-text").textContent : "";
    var stop = box.getAttribute("data-bn") ? "। " : ". ";
    setStatus(box.getAttribute("data-thanks") + " " + label + stop + box.getAttribute("data-no-total"));
  }

  var prev = store("get", key);
  if (prev !== null && /^\d+$/.test(prev) && +prev < count) {
    afterVote(+prev);
  } else {
    if (backend) {
      var see = document.createElement("button");
      see.type = "button";
      see.className = "poll-see";
      see.textContent = box.getAttribute("data-see");
      see.addEventListener("click", function () { loadCounts(); });
      status.appendChild(see);
    }
    opts.forEach(function (b) {
      b.addEventListener("click", function () {
        var i = +b.getAttribute("data-i");
        store("set", key, String(i));
        if (!backend) { afterVote(i); return; }
        lock(i);
        fetch(backend + "/polls/" + encodeURIComponent(pollId) + "/" + i + ".json", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ".sv": { "increment": 1 } })
        }).then(loadCounts, loadCounts);
      });
    });
  }
})();
