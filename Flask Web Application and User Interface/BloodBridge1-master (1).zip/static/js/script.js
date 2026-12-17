/* BloodBridge Client-Side Interactivity and Validation */
document.addEventListener("DOMContentLoaded", () => {
  // Bootstrap custom form validation
  const forms = document.querySelectorAll(".needs-validation");
  forms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });

  // Registration page: toggle role-specific fields
  const roleSelect = document.getElementById("registerRole");
  const bloodGroupWrapper = document.getElementById("bloodGroupWrapper");
  const bloodGroupSelect = document.getElementById("registerBloodGroup");
  const hospitalWrapper = document.getElementById("hospitalWrapper");

  function syncRoleFields() {
    if (!roleSelect) return;
    const role = roleSelect.value;
    if (role === "donor") {
      if (bloodGroupWrapper) bloodGroupWrapper.classList.remove("d-none");
      if (bloodGroupSelect) bloodGroupSelect.setAttribute("required", "required");
      if (hospitalWrapper) hospitalWrapper.classList.add("d-none");
    } else if (role === "recipient") {
      if (bloodGroupWrapper) bloodGroupWrapper.classList.remove("d-none");
      if (bloodGroupSelect) bloodGroupSelect.removeAttribute("required");
      if (hospitalWrapper) hospitalWrapper.classList.remove("d-none");
    }
  }

  if (roleSelect) {
    syncRoleFields();
    roleSelect.addEventListener("change", syncRoleFields);
  }

  // Confirm password match on registration
  const passwordInput = document.getElementById("registerPassword");
  const confirmInput = document.getElementById("registerConfirmPassword");
  if (passwordInput && confirmInput) {
    const checkMatch = () => {
      if (confirmInput.value && passwordInput.value !== confirmInput.value) {
        confirmInput.setCustomValidity("Passwords do not match.");
      } else {
        confirmInput.setCustomValidity("");
      }
    };
    passwordInput.addEventListener("input", checkMatch);
    confirmInput.addEventListener("input", checkMatch);
  }

  // Live search filter for tables with data-filter-table
  const tableSearchInputs = document.querySelectorAll("[data-table-search]");
  tableSearchInputs.forEach((input) => {
    const targetId = input.getAttribute("data-table-search");
    const table = document.getElementById(targetId);
    if (!table) return;

    input.addEventListener("input", () => {
      const term = input.value.trim().toLowerCase();
      const rows = table.querySelectorAll("tbody tr");
      rows.forEach((row) => {
        const text = row.textContent.toLowerCase();
        row.style.display = text.includes(term) ? "" : "none";
      });
    });
  });

  // Auto-dismiss non-error flash alerts after 6 seconds
  const autoAlerts = document.querySelectorAll(".alert.auto-dismiss");
  autoAlerts.forEach((alertEl) => {
    setTimeout(() => {
      const alertInstance = bootstrap.Alert.getOrCreateInstance(alertEl);
      alertInstance.close();
    }, 6000);
  });
});
