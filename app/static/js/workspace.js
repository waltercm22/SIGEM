const counter = document.querySelector("[data-notification-url]");

if (counter) {
  async function loadUnread() {
    if (document.hidden) return;
    try {
      const response = await fetch(counter.dataset.notificationUrl, {redirect: "error"});
      if (response.ok) {
        const data = await response.json();
        counter.textContent = String(data.pendientes);
        counter.hidden = false;
      }
    } catch (error) {
      counter.hidden = true;
    }
  }

  loadUnread();
  setInterval(loadUnread, 30000);
  document.addEventListener("visibilitychange", loadUnread);
}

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

