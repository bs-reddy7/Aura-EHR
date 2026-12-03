/* Flatpickr initialisation for inputs marked data-aura-datepicker.
   Server-side validation remains authoritative; this is an input aid only. */
(function () {
  "use strict";
  if (typeof window.flatpickr !== "function") { return; }
  document.querySelectorAll("input[data-aura-datepicker]").forEach(function (input) {
    window.flatpickr(input, {
      dateFormat: "Y-m-d",
      altInput: true,
      altFormat: "j M Y",
      allowInput: true,
      maxDate: input.getAttribute("data-max-date") || null,
      minDate: input.getAttribute("data-min-date") || null,
      disableMobile: true,
      onReady: function (_selected, _str, instance) {
        if (instance.altInput) {
          instance.altInput.setAttribute("aria-label", input.getAttribute("aria-label") || "Date");
          var describedBy = input.getAttribute("aria-describedby");
          if (describedBy) { instance.altInput.setAttribute("aria-describedby", describedBy); }
          if (input.id) {
            var label = document.querySelector('label[for="' + input.id + '"]');
            if (label) {
              instance.altInput.id = input.id + "-display";
              label.setAttribute("for", instance.altInput.id);
            }
          }
        }
      }
    });
  });
})();
