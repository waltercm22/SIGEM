for (const field of document.querySelectorAll("textarea[maxlength], input[maxlength]:is([type=text], [type=email], :not([type]))")) {
  if (field.closest("[data-sin-contador]")) continue;
  const count = document.createElement("small");
  count.className = "form-text d-block";
  const update = () => { count.textContent = field.value.length + " de " + field.maxLength + " caracteres"; };
  field.insertAdjacentElement("afterend", count);
  field.addEventListener("input", update);
  update();
}

const roleField = document.querySelector("select[name=role]");
const areaField = roleField?.form?.querySelector("select[name=area_id]");
if (areaField) {
  function updateArea() {
    const assigned = roleField.value === "trabajador";
    areaField.disabled = !assigned;
    areaField.required = assigned;
    if (!assigned) areaField.value = "0";
  }
  roleField.addEventListener("change", updateArea);
  updateArea();
}

for (const button of document.querySelectorAll("[data-scenario]")) {
  button.addEventListener("click", () => {
    const simulation = document.getElementById("simulation-form");
    for (const [name, value] of Object.entries(JSON.parse(button.dataset.scenario))) {
      simulation.elements.namedItem(name).value = value;
    }
  });
}

const photoInput = document.querySelector("input[name=imagen]");
if (photoInput) {
  const preview = document.getElementById("photo-preview");
  const currentPhoto = document.getElementById("profile-current-photo");
  let previewURL;
  photoInput.addEventListener("change", () => {
    if (previewURL) URL.revokeObjectURL(previewURL);
    const file = photoInput.files[0];
    preview.hidden = true;
    currentPhoto.hidden = false;
    if (file && /^image\/(jpeg|png|webp)$/.test(file.type) && file.size <= 2 * 1024 * 1024) {
      previewURL = URL.createObjectURL(file);
      preview.src = previewURL;
      preview.hidden = false;
      currentPhoto.hidden = true;
    }
  });
}

