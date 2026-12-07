for (const button of document.querySelectorAll("[data-password]")) {
  const field = document.getElementById(button.dataset.password);
  const label = button.getAttribute("aria-label").slice("Mostrar ".length);
  button.hidden = false;
  button.addEventListener("click", () => {
    const visible = field.type === "password";
    field.type = visible ? "text" : "password";
    button.textContent = visible ? "Ocultar" : "Mostrar";
    button.setAttribute("aria-label", button.textContent + " " + label);
  });
}

