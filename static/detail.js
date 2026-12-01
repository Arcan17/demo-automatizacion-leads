const sel = document.getElementById("status");
sel.onchange = async () => {
  const r = await fetch(`/leads/${sel.dataset.id}/status`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: sel.value }) });
  document.getElementById("msg").textContent = r.ok ? "Estado guardado." : "No se pudo guardar.";
};
