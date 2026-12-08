import { loginUser, redirectIfAuthenticated } from "./auth.js";
import { initThemeControls } from "./theme.js";

initThemeControls();
redirectIfAuthenticated();

const form = document.getElementById("loginForm");
const errBox = document.getElementById("loginError");
const submitBtn = document.getElementById("loginSubmitBtn");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  errBox.style.display = "none";
  const email = document.getElementById("loginEmail").value.trim();
  const password = document.getElementById("loginPassword").value;
  if (!email || !password) {
    errBox.textContent = "Please enter both email and password.";
    errBox.style.display = "flex";
    return;
  }
  submitBtn.disabled = true;
  submitBtn.textContent = "Signing in…";
  try {
    await loginUser(email, password);
    window.location.href = "/pages/dashboard.html";
  } catch (err) {
    errBox.textContent = err.message || "Unable to sign in.";
    errBox.style.display = "flex";
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Sign In";
  }
});
