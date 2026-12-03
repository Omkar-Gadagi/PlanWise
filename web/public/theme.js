// Runs before the page is drawn, so the page never flashes in the wrong theme.
// Everybody starts with the same theme; only the user's own choice changes it.
// A separate file because the Content-Security-Policy forbids inline scripts.
(function () {
  var saved = null;
  try {
    saved = localStorage.getItem("planwise.theme");
  } catch (e) {
    /* storage blocked: use the default */
  }
  document.documentElement.dataset.theme = saved === "light" ? "light" : "dark";
})();
