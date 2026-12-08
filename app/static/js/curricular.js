for (const section of document.querySelectorAll("[data-curricular-results]")) {
  const filter = section.querySelector("[data-curricular-filter]");
  if (filter) {
    filter.addEventListener("change", () => {
      for (const row of section.querySelectorAll("[data-category]")) {
        row.hidden = Boolean(filter.value) && row.dataset.category !== filter.value;
      }
    });
  }
}

