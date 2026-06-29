// Change this to wherever your Flask backend is running/deployed.
// Local dev example: "http://127.0.0.1:5000"
// Deployed example:  "https://your-backend-service.run.app"
const API_BASE_URL = "http://136.113.186.140:5000";

const form = document.getElementById("userForm");
const submitBtn = document.getElementById("submitBtn");
const messageBox = document.getElementById("message");

const usernameInput = document.getElementById("username");
const ageInput = document.getElementById("age");
const emailInput = document.getElementById("email");

const usernameError = document.getElementById("usernameError");
const ageError = document.getElementById("ageError");
const emailError = document.getElementById("emailError");

function clearErrors() {
  [usernameInput, ageInput, emailInput].forEach((el) => el.classList.remove("invalid"));
  usernameError.textContent = "";
  ageError.textContent = "";
  emailError.textContent = "";
  messageBox.textContent = "";
  messageBox.className = "message";
}

function showFieldError(input, errorEl, text) {
  input.classList.add("invalid");
  errorEl.textContent = text;
}

function isValidEmail(email) {
  // Simple, practical email check (not a full RFC 5322 validator)
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

function validateForm() {
  let valid = true;

  const username = usernameInput.value.trim();
  const age = ageInput.value.trim();
  const email = emailInput.value.trim();

  if (username.length < 3) {
    showFieldError(usernameInput, usernameError, "Username must be at least 3 characters.");
    valid = false;
  }

  if (!age || Number(age) < 1 || Number(age) > 120) {
    showFieldError(ageInput, ageError, "Enter a valid age between 1 and 120.");
    valid = false;
  }

  if (!isValidEmail(email)) {
    showFieldError(emailInput, emailError, "Enter a valid email address.");
    valid = false;
  }

  return valid;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors();

  if (!validateForm()) return;

  const payload = {
    username: usernameInput.value.trim(),
    age: Number(ageInput.value),
    email: emailInput.value.trim().toLowerCase(),
  };

  submitBtn.disabled = true;
  submitBtn.textContent = "Submitting...";

  try {
    const response = await fetch(`${API_BASE_URL}/api/users`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();

    if (response.ok) {
      messageBox.textContent = `User created successfully (id: ${data.id}).`;
      messageBox.classList.add("success");
      form.reset();
    } else if (response.status === 409) {
      // Email already exists
      showFieldError(emailInput, emailError, data.error || "This email is already registered.");
    } else {
      messageBox.textContent = data.error || "Something went wrong. Please try again.";
      messageBox.classList.add("error");
    }
  } catch (err) {
    messageBox.textContent = "Could not reach the server. Is the backend running?";
    messageBox.classList.add("error");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Submit";
  }
});
