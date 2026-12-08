import { redirectIfAuthenticated, registerUser } from "./auth.js";
import { initThemeControls } from "./theme.js";

initThemeControls();
redirectIfAuthenticated();

const form = document.getElementById("registerForm");
const errBox = document.getElementById("registerError");
const submitBtn = document.getElementById("regSubmitBtn");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  errBox.style.display = "none";
  const full_name = document.getElementById("regName").value.trim();
  const email = document.getElementById("regEmail").value.trim();
  const password = document.getElementById("regPassword").value;
  const privacy_accepted = document.getElementById("regPrivacy").checked;

  if (!full_name || !email || password.length < 8) {
    errBox.textContent = "Please provide your name, a valid email, and a password of at least 8 characters.";
    errBox.style.display = "flex";
    return;
  }
  if (!privacy_accepted) {
    errBox.textContent = "Please accept the Privacy Policy to continue.";
    errBox.style.display = "flex";
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Creating account…";
  try {
    await registerUser({ full_name, email, password, privacy_accepted });
    window.location.href = "/pages/dashboard.html";
  } catch (err) {
    errBox.textContent = err.message || "Registration failed.";
    errBox.style.display = "flex";
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Create Account";
  }
});
