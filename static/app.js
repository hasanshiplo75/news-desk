// Search, language filter and the trending tabs. The page is complete HTML without this file.
(function () {
  document.documentElement.classList.add("js");

  // Trending box: show one tab at a time.
  var tabs = document.querySelectorAll(".lb-tabs button");
  var panels = document.querySelectorAll(".lb-panel");
  function showTab(name) {
    tabs.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-lb") === name ? "true" : "false"); });
    panels.forEach(function (p) { p.hidden = p.getAttribute("data-lb") !== name; });
  }
  if (tabs.length) {
    tabs.forEach(function (b) { b.addEventListener("click", function () { showTab(b.getAttribute("data-lb")); }); });
    // When nothing ranks in the last hour yet, open on today's board instead.
    showTab(document.querySelector('.lb-panel[data-lb="hour"] .lb-row') ? "hour" : "day");
  }

  // Lists show a few rows first. The button opens the rest. A search or language filter opens everything.
  var lists = document.querySelectorAll(".list");
  lists.forEach(function (s) {
    var btn = s.querySelector(".more");
    if (!btn) return;
    s.setAttribute("data-collapsible", "1");
    s.classList.add("collapsed");
    btn.addEventListener("click", function () {
      s.removeAttribute("data-collapsible");
      s.classList.remove("collapsed");
      btn.hidden = true;
    });
  });

  var q = document.getElementById("q");
  var buttons = document.querySelectorAll(".langs button");
  if (!q) return;
  var lang = "all";
  function apply() {
    var term = q.value.trim().toLowerCase();
    var filtering = term !== "" || lang !== "all";
    document.querySelectorAll(".card, .lb-row").forEach(function (c) {
      var okLang = lang === "all" || c.getAttribute("data-lang") === lang;
      var okText = !term || (c.getAttribute("data-hay") || "").indexOf(term) !== -1;
      c.hidden = !(okLang && okText);
    });
    lists.forEach(function (s) {
      var btn = s.querySelector(".more");
      if (!btn) return;
      var closed = s.hasAttribute("data-collapsible");
      s.classList.toggle("collapsed", closed && !filtering);
      btn.hidden = !closed || filtering;
    });
  }
  q.addEventListener("input", apply);
  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      lang = b.getAttribute("data-f");
      buttons.forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      apply();
    });
  });
})();
