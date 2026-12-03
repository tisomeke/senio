const toggle = document.getElementById("theme-toggle");
const storageKey = "senio-theme";

function setTheme(dark) {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    toggle.setAttribute("aria-pressed", String(dark));
}

let dark = false;
try {
    dark = localStorage.getItem(storageKey) === "dark";
} catch {
    // Storage can be disabled by the browser.
}
setTheme(dark);
toggle.hidden = false;
toggle.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme !== "dark";
    setTheme(dark);
    try {
        localStorage.setItem(storageKey, dark ? "dark" : "light");
    } catch {
        // The current page still uses the selected theme.
    }
});
