const canvas = document.getElementById("matrix-chart");

if (canvas && typeof Chart !== "undefined") {
  const labels = JSON.parse(canvas.dataset.labels);
  const matrix = JSON.parse(canvas.dataset.matrix);
  const colors = ["#2563eb", "#0f766e", "#c2410c"];

  canvas.parentElement.hidden = false;
  new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: labels.map((label, column) => ({
        label: "Predicha: " + label,
        data: matrix.map(row => row[column]),
        backgroundColor: colors[column],
      })),
    },
    options: {
      animation: false,
      maintainAspectRatio: false,
      scales: {
        x: {stacked: true, title: {display: true, text: "Prioridad real"}},
        y: {stacked: true, title: {display: true, text: "Expedientes sintéticos"}},
      },
    },
  });
}
