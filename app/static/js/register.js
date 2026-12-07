const registration = document.querySelector("[data-public-register]");

if (registration) {
  const fields = [...registration.querySelectorAll("input:not([type=hidden])")];
  const confirmation = registration.elements.confirm;
  const password = registration.elements.password;
  const composing = new Set();
  const messages = {
    nombres: "Usa letras, espacios, guiones o apóstrofos entre palabras.",
    apellidos: "Usa letras, espacios, guiones o apóstrofos entre palabras.",
    dni: "Ingresa exactamente 8 dígitos del 0 al 9.",
    celular: "Ingresa 9 dígitos y comienza por 9.",
    email: "Ingresa un correo válido con un arroba y un dominio con punto.",
    username: "Usa letras de la A a la Z, números, puntos, guiones o guiones bajos.",
  };
  const clean = {
    nombres: value => value.replace(/[^\p{L}\p{M} '’‐‑-]/gu, ""),
    apellidos: value => value.replace(/[^\p{L}\p{M} '’‐‑-]/gu, ""),
    dni: value => value.replace(/[^0-9]/g, ""),
    celular: value => value.replace(/[^0-9]/g, "").replace(/^[0-8]+/, ""),
    email: value => value.replace(/\s/g, "").replace(/@([^]*)/, (_, domain) => "@" + domain.replace(/@/g, "")),
    username: value => value.replace(/[^a-zA-Z0-9_.-]/g, ""),
  };

  function validate(field) {
    const size = field.value.length;
    let error = "";
    if (field.required && !field.value.trim()) {
      error = "Completa este campo.";
    } else if (size && (size < field.minLength || (field.maxLength >= 0 && size > field.maxLength))) {
      error = field.minLength === field.maxLength && messages[field.name]
        ? messages[field.name]
        : "Escribe entre " + field.minLength + " y " + field.maxLength + " caracteres.";
      if (field.minLength < 0) error = "Usa como máximo " + field.maxLength + " caracteres.";
    } else if (field.validity.patternMismatch || field.validity.typeMismatch) {
      error = messages[field.name];
    } else if (field === confirmation && field.value !== password.value) {
      error = "Las contraseñas deben coincidir.";
    }

    const message = document.getElementById(field.id + "-registro");
    const prior = document.getElementById(field.id + "-errors");
    if (prior) prior.hidden = true;
    message.textContent = error;
    message.hidden = !error;
    const description = document.getElementById(field.id + "-ayuda");
    const descriptions = [description?.id, error ? message.id : null].filter(Boolean);
    if (descriptions.length) field.setAttribute("aria-describedby", descriptions.join(" "));
    else field.removeAttribute("aria-describedby");
    field.setAttribute("aria-invalid", String(Boolean(error)));
    field.classList.toggle("is-invalid", Boolean(error));
    field.classList.toggle("is-valid", !error && size > 0);
    return !error;
  }

  function update(field) {
    const filter = clean[field.name];
    if (filter) {
      const value = field.value;
      const caret = field.selectionStart;
      const cleaned = filter(value);
      if (value !== cleaned) {
        field.value = cleaned;
        if (caret !== null) {
          const position = filter(value.slice(0, caret)).length;
          field.setSelectionRange(position, position);
        }
      }
    }
    validate(field);
    if (field === password && confirmation.value) validate(confirmation);
  }

  for (const field of fields) {
    field.addEventListener("compositionstart", () => composing.add(field));
    field.addEventListener("compositionend", () => {
      composing.delete(field);
      field.dispatchEvent(new Event("input", {bubbles: true}));
    });
    field.addEventListener("input", event => {
      if (!event.isComposing && !composing.has(field)) update(field);
    }, true);
    field.addEventListener("change", () => update(field));
    field.addEventListener("paste", event => {
      const filter = clean[field.name];
      if (!filter || field.selectionStart === null || !event.clipboardData || composing.has(field)) return;
      event.preventDefault();
      const start = field.selectionStart;
      const end = field.selectionEnd;
      const before = field.value.slice(0, start);
      const after = field.value.slice(end);
      const text = event.clipboardData.getData("text");
      // Filter before applying the length limit, including the phone prefix.
      const sanitized = filter(before + text + after);
      const suffixLength = after.length;
      const prefixLength = Math.min(filter(before + text).length, Math.max(0, field.maxLength - suffixLength));
      field.value = sanitized.length > field.maxLength
        ? sanitized.slice(0, prefixLength) + sanitized.slice(sanitized.length - suffixLength)
        : sanitized;
      field.setSelectionRange(prefixLength, prefixLength);
      field.dispatchEvent(new Event("input", {bubbles: true}));
    });
  }

  registration.noValidate = true;
  registration.addEventListener("submit", event => {
    const invalid = fields.filter(field => !validate(field));
    if (invalid.length) {
      event.preventDefault();
      invalid[0].focus();
    }
  });
}
