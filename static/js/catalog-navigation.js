// Filters describe a single catalog page in the browser's history.
document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey) return;

    const link = event.target.closest(".tree-panel a, .filters a");
    if (!link || link.pathname !== location.pathname || link.origin !== location.origin) return;

    event.preventDefault();
    location.replace(link.href);
});

const filters = document.querySelector(".filters");
const search = filters?.querySelector('[name="q"]');
let timer;
let pending;

function formUrl(form) {
    const url = new URL(form.action);
    url.search = new URLSearchParams(new FormData(form)).toString();
    return url;
}

function cancelSearch() {
    clearTimeout(timer);
    pending?.abort();
}

async function updateMatches() {
    const url = formUrl(filters);
    const controller = new AbortController();
    pending = controller;
    try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) throw new Error("Catalog request failed");
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        if (controller.signal.aborted) return;
        const tree = document.querySelector(".tree-panel details");
        const nextTree = page.querySelector(".tree-panel details");
        nextTree.open = tree.open;
        tree.replaceWith(nextTree);
        document.querySelector("#catalog-matches").replaceWith(page.querySelector("#catalog-matches"));
        history.replaceState(history.state, "", url);
    } catch (error) {
        if (!controller.signal.aborted) location.replace(url);
    }
}

search?.addEventListener("input", (event) => {
    cancelSearch();
    if (!event.isComposing) timer = setTimeout(updateMatches, 250);
});

filters?.addEventListener("change", (event) => {
    if (event.target.matches("select")) event.currentTarget.requestSubmit();
});

document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches(".filters, .selectors") || event.defaultPrevented) return;

    event.preventDefault();
    cancelSearch();
    location.replace(formUrl(form));
});
