(function () {
  "use strict";

  // Mobile sidebar
  var sidebar = document.querySelector("[data-sidebar]");
  var overlay = document.querySelector("[data-overlay]");
  var menuToggle = document.querySelector("[data-menu-toggle]");

  function closeMenu() {
    if (sidebar) sidebar.classList.remove("is-open");
    if (overlay) overlay.classList.remove("is-open");
  }

  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", function () {
      sidebar.classList.toggle("is-open");
      if (overlay) overlay.classList.toggle("is-open");
    });
  }

  if (overlay) overlay.addEventListener("click", closeMenu);
  if (sidebar) {
    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", closeMenu);
    });
  }

  // Flash messages
  document.querySelectorAll("[data-flash-close]").forEach(function (button) {
    button.addEventListener("click", function () {
      var flash = button.closest(".flash");
      if (flash) flash.remove();
    });
  });

  // Confirmation for destructive actions
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        event.preventDefault();
      }
    });
  });

  // Category options follow the selected transaction type
  var typeInputs = document.querySelectorAll('input[name="type"]');
  var categorySelect = document.querySelector("[data-category-select]");

  function syncCategories() {
    if (!categorySelect) return;
    var checked = document.querySelector('input[name="type"]:checked');
    var activeType = checked ? checked.value : "expense";
    var selected = categorySelect.options[categorySelect.selectedIndex];

    Array.prototype.forEach.call(categorySelect.options, function (option) {
      var type = option.getAttribute("data-type");
      var mismatch = type && type !== activeType;
      option.hidden = mismatch;
      option.disabled = mismatch;
    });

    if (selected && selected.getAttribute("data-type") && selected.getAttribute("data-type") !== activeType) {
      categorySelect.value = "";
    }
  }

  typeInputs.forEach(function (input) {
    input.addEventListener("change", syncCategories);
  });
  syncCategories();

  // Auto-dismiss success/info messages
  document.querySelectorAll(".flash-success, .flash-info").forEach(function (flash) {
    window.setTimeout(function () {
      flash.style.transition = "opacity .4s ease, transform .4s ease";
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-4px)";
      window.setTimeout(function () { flash.remove(); }, 420);
    }, 6000);
  });
})();
