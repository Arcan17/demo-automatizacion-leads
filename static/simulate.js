const f = document.getElementById("mail-form");
document.querySelectorAll(".ex").forEach((b) => b.onclick = () => {
  const ex = window.EXAMPLES[b.dataset.i];
  f.from.value = ex.from; f.subject.value = ex.subject; f.business.value = ex.business; f.text.value = ex.text;
});
f.onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/simulate-email", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.fromEntries(new FormData(f))) });
  const out = document.getElementById("result");
  if (r.status === 201) { const j = await r.json(); out.innerHTML = `Lead creado: <a href="/leads/${j.public_id}">${j.public_id}</a> (${j.category}, urgencia ${j.urgency}).`; }
  else out.textContent = "No se pudo procesar el correo (revisa remitente y mensaje).";
};
