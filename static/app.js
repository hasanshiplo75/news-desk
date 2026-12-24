// Search and language filter. Works without it: the page is complete HTML already.
(function () {
  var q = document.getElementById("q");
  var buttons = document.querySelectorAll(".langs button");
  if (!q) return;
  var lang = "all";
  function apply() {
    var term = q.value.trim().toLowerCase();
    document.querySelectorAll(".card").forEach(function (c) {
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
