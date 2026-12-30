// Renders a repo-health JSON report entirely in the browser.
const app = document.getElementById('app');
document.getElementById('file').addEventListener('change', async (event) => {
  const text = await event.target.files[0].text();
  const data = JSON.parse(text);
  render(Array.isArray(data) ? data : [data]);
});

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}

function render(results) {
  app.innerHTML = results.map((r) => `
    <section class="card">
      <h2>${esc(r.full_name)} — ${r.overall.toFixed(2)} / 10 (grade ${esc(r.grade)})</h2>
      <table><thead><tr><th>Check</th><th>Category</th><th>Score</th><th>Detail</th></tr></thead>
      <tbody>${r.checks.map((c) => `<tr>
        <td>${esc(c.title)}</td><td>${esc(c.category)}</td>
        <td>${c.score === null ? 'n/a' : c.score.toFixed(1)}</td>
        <td>${esc(c.detail)}</td></tr>`).join('')}
      </tbody></table>
    </section>`).join('');
}
