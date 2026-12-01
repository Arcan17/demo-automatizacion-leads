const msg = document.getElementById("msg");
document.getElementById("btn-export").onclick = async () => {
  const r = await fetch("/api/export", { method: "POST" });
  const j = await r.json();
  msg.textContent = j.sheets && j.sheets.enabled ? "Exportado a CSV y Google Sheets." : "Exportado a " + j.csv;
};
document.getElementById("btn-report").onclick = async () => {
  const r = await fetch("/api/jobs/daily-report", { method: "POST" });
  const j = await r.json();
  const pre = document.getElementById("report");
  pre.hidden = false;
  pre.textContent = j.body_markdown;
  msg.textContent = (j.emailed || j.telegrammed ? "Enviado. " : "Guardado en " ) + (j.emailed || j.telegrammed ? "" : j.artifact_path);
};
