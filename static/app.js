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
    showTab("hour");
  }

  var q = document.getElementById("q");
  var buttons = document.querySelectorAll(".langs button");
  if (!q) return;
  var lang = "all";
  function apply() {
    var term = q.value.trim().toLowerCase();
    document.querySelectorAll(".card, .lb-row").forEach(function (c) {
      var okLang = lang === "all" || c.getAttribute("data-lang") === lang;
      var okText = !term || (c.getAttribute("data-hay") || "").indexOf(term) !== -1;
      c.hidden = !(okLang && okText);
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
