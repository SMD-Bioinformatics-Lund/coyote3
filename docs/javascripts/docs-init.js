// Globals used by the bundled MkDocs search and navigation scripts.
(() => {
  const page = document.currentScript.dataset;
  window.base_url = page.base;
  if (page.input) {
    window.mkdocs_page_input_path = page.input;
    window.mkdocs_page_name = page.name;
    window.mkdocs_page_url = page.url || null;
  }
  window.hljs.highlightAll();
  document.addEventListener("DOMContentLoaded", () => {
    window.SphinxRtdTheme.Navigation.enable(page.sticky === "true");
  });
})();
