// Older address of the combined page: load the current one.
fetch("https://raw.githubusercontent.com/montgome007/yampa-forecast/main/site/page.js", {cache: "no-cache"})
  .then(r => { if (!r.ok) throw 0; return r.text(); })
  .then(t => { const s = document.createElement("script"); s.textContent = t; document.body.append(s); })
  .catch(() => { document.getElementById("yvg-weather").textContent = "Snow and weather are unavailable right now."; });
