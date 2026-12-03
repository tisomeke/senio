// Filters describe a single catalog page in the browser's history.
document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey) return;

    const link = event.target.closest(".tree-panel a, .filters a");
    if (!link || link.pathname !== location.pathname || link.origin !== location.origin) return;

    event.preventDefault();
    location.replace(link.href);
});

document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches(".filters, .selectors") || event.defaultPrevented) return;

    event.preventDefault();
    const url = new URL(form.action);
    url.search = new URLSearchParams(new FormData(form)).toString();
    location.replace(url);
});
