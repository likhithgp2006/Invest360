// Theme management: Light / Dark / System with localStorage & media query listener
const STORAGE_KEY = "invest360_theme_choice";

export function getThemeChoice() {
  return localStorage.getItem(STORAGE_KEY) || "system";
}

export function resolveEffectiveTheme(choice) {
  if (choice === "light" || choice === "dark") return choice;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(choice = getThemeChoice()) {
  const effective = resolveEffectiveTheme(choice);
  document.documentElement.dataset.theme = effective;
  document.documentElement.dataset.themeChoice = choice;
  updateThemeButtons(choice);
  window.dispatchEvent(new CustomEvent("invest360:themechange", { detail: { theme: effective, choice } }));
}

export function setThemeChoice(choice) {
  localStorage.setItem(STORAGE_KEY, choice);
  applyTheme(choice);
}

export function updateThemeButtons(activeChoice = getThemeChoice()) {
  document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.themeChoice === activeChoice);
  });
}

export function initThemeControls() {
  applyTheme(getThemeChoice());
  document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
    btn.addEventListener("click", () => setThemeChoice(btn.dataset.themeChoice));
  });
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  if (!window.__invest360ThemeMediaBound) {
    media.addEventListener("change", () => {
      if (getThemeChoice() === "system") {
        applyTheme("system");
      }
    });
    window.__invest360ThemeMediaBound = true;
  }
}
