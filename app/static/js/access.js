function formatClock(seconds) {
  return String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0');
}

function countDown(seconds, render) {
  const end = performance.now() + seconds * 1000;
  const tick = () => render(Math.max(0, Math.ceil((end - performance.now()) / 1000)));
  tick();
  return setInterval(tick, 1000);
}

const form = document.querySelector("[data-otp]");
if (form) {
  const fields = Array.from(form.querySelectorAll("[inputmode=numeric]"));
  function distribute(text, start) {
    const digits = text.replace(/[^0-9]/g, "").slice(0, fields.length);
    if (!digits.length) return;
    if (digits.length === fields.length) start = 0;
    const values = digits.slice(0, fields.length - start);
    Array.from(values).forEach((digit, index) => { fields[start + index].value = digit; });
    fields[Math.min(start + values.length, fields.length - 1)].focus();
  }

  fields.forEach((field, index) => {
    field.addEventListener("input", () => {
      if (/^[0-9]$/.test(field.value)) {
        fields[index + 1]?.focus();
      } else {
        const value = field.value;
        field.value = "";
        distribute(value, index);
      }
    });
    field.addEventListener("paste", event => {
      event.preventDefault();
      distribute(event.clipboardData.getData("text"), index);
    });
    field.addEventListener("keydown", event => {
      if (event.key === "Backspace" && !field.value) fields[index - 1]?.focus();
    });
  });

  const expiry = document.querySelector("[data-otp-expires]");
  const resend = document.querySelector("[data-otp-wait]");
  countDown(Number(expiry.dataset.otpExpires), seconds => {
    expiry.textContent = formatClock(seconds);
  });
  if (resend) countDown(Number(resend.dataset.otpWait), seconds => {
    resend.disabled = seconds > 0;
    resend.textContent = seconds ? "Reenviar código (" + seconds + " s)" : "Reenviar código";
  });
}


const clock = document.querySelector("[data-session-url]");
if (clock) {
  const warning = document.getElementById("session-warning");
  const idleDisplay = document.getElementById("session-idle");
  const badges = document.querySelectorAll("[data-notification-url]");
  let absoluteEnd = performance.now() + Number(clock.dataset.absolute) * 1000;
  let idleEnd = performance.now() + Number(clock.dataset.idle) * 1000;
  let polling = false;
  let nextPoll;
  let lastPoll = -Infinity;

  function tick() {
    const elapsed = performance.now();
    const absolute = Math.max(0, Math.ceil((absoluteEnd - elapsed) / 1000));
    const idle = Math.max(0, Math.ceil((idleEnd - elapsed) / 1000));
    clock.textContent = formatClock(absolute);
    idleDisplay.textContent = "Por inactividad: " + formatClock(idle);
    idleDisplay.hidden = idle >= absolute;
    warning.hidden = Math.min(absolute, idle) > Number(clock.dataset.warning);
    const message = idle < absolute ? "Tu sesión está por cerrarse por inactividad."
                                    : "Tu sesión está por alcanzar el límite total.";
    if (warning.textContent !== message) warning.textContent = message;
    if ((!absolute || !idle) && elapsed - lastPoll >= 5000) sync();
  }

  async function sync() {
    if (document.hidden || polling) return;
    clearTimeout(nextPoll);
    polling = true;
    try {
      const started = performance.now();
      lastPoll = started;
      const response = await fetch(clock.dataset.sessionUrl, {cache: "no-store"});
      if (response.status === 401) {
        window.location.replace(clock.dataset.login);
        return;
      }
      if (response.ok) {
        const state = await response.json();
        absoluteEnd = Math.min(absoluteEnd, started + state.absoluto * 1000);
        idleEnd = started + state.inactividad * 1000;
        for (const badge of badges) {
          badge.textContent = String(state.pendientes);
          badge.hidden = false;
        }
      }
    } catch {
      // Conserva los l?mites conocidos durante una interrupci?n local.
    } finally {
      polling = false;
      if (!document.hidden) nextPoll = setTimeout(sync, 20000);
    }
  }

  setInterval(() => { if (!document.hidden) tick(); }, 1000);
  document.addEventListener("visibilitychange", () => {
    clearTimeout(nextPoll);
    if (!document.hidden) { tick(); sync(); }
  });
  tick();
  sync();
}
