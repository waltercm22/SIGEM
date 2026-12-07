if (typeof Chart !== "undefined") {
  for (const canvas of document.querySelectorAll("[data-series]")) {
    const rows = JSON.parse(canvas.dataset.series);
    canvas.parentElement.hidden = false;
    new Chart(canvas, {
      type: "bar",
      data: {
        labels: rows.map(row => row[0]),
        datasets: [{data: rows.map(row => row[1]), backgroundColor: "#2563eb"}],
      },
      options: {
        animation: false,
        maintainAspectRatio: false,
        scales: {y: {beginAtZero: true, ticks: {precision: 0}}},
        plugins: {legend: {display: false}},
      },
    });
  }
}

