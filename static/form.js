document.getElementById("lead-form").onsubmit = async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target));
  const r = await fetch("/api/leads", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  const out = document.getElementById("result");
  if (r.status === 201) { const j = await r.json(); out.textContent = `¡Gracias! Recibimos tu mensaje (referencia ${j.public_id}). Es una demo con datos ficticios.`; e.target.reset(); }
  else out.textContent = "Revisa los datos del formulario (correo válido y mensaje no vacío).";
};
