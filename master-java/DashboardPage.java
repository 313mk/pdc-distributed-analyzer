final class DashboardPage {
    private DashboardPage() {}

    static String html() {
        return """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDC Sentiment Cluster</title>
<style>
  :root { color-scheme: dark; }
  body { font-family: 'Segoe UI', Arial, sans-serif; background: #0d1420; color: #e8eef7; margin: 0; padding: 24px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  .sub { color: #8fa3bf; font-size: 13px; margin-bottom: 24px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 24px; }
  .card { background: #16202f; border: 1px solid #233248; border-radius: 10px; padding: 14px 16px; }
  .card .label { color: #8fa3bf; font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }
  .card .value { font-size: 26px; font-weight: 700; margin-top: 6px; }
  .bar-wrap { background: #16202f; border: 1px solid #233248; border-radius: 10px; padding: 16px; margin-bottom: 24px; }
  .section-title { color: #8fa3bf; font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 10px; }
  .bar-row { display: flex; align-items: center; gap: 10px; margin: 8px 0; }
  .bar-row .name { width: 80px; color: #8fa3bf; font-size: 13px; }
  .bar-row .track { flex: 1; height: 14px; background: #0d1420; border-radius: 7px; overflow: hidden; }
  .bar-row .fill { height: 100%; border-radius: 7px; transition: width 0.6s; }
  .bar-row .count { width: 60px; text-align: right; font-size: 13px; }
  .pos { background: #2ecc71; } .neg { background: #e74c3c; } .neu { background: #95a5a6; }
  table { width: 100%; border-collapse: collapse; background: #16202f; border: 1px solid #233248; border-radius: 10px; overflow: hidden; }
  th, td { text-align: left; padding: 8px 12px; font-size: 13px; border-bottom: 1px solid #233248; }
  th { color: #8fa3bf; text-transform: uppercase; font-size: 11px; letter-spacing: 0.06em; }
  .badge { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .active { background: #143d24; color: #2ecc71; }
  .done { background: #14314d; color: #4ea3e0; }
  .dead { background: #431818; color: #e74c3c; }
  .error { color: #e74c3c; font-size: 13px; }
</style>
</head>
<body>
<h1>Distributed Web Scraping &amp; Live Sentiment Analytics Cluster</h1>
<div class="sub">live view, refreshes every second <span id="error" class="error"></span></div>
<div class="grid">
  <div class="card"><div class="label">Throughput</div><div class="value" id="throughput">-</div></div>
  <div class="card"><div class="label">Pages done</div><div class="value" id="pages">-</div></div>
  <div class="card"><div class="label">Words</div><div class="value" id="words">-</div></div>
  <div class="card"><div class="label">Failed</div><div class="value" id="failed">-</div></div>
  <div class="card"><div class="label">Frontier left</div><div class="value" id="frontier">-</div></div>
  <div class="card"><div class="label">In flight</div><div class="value" id="inflight">-</div></div>
  <div class="card"><div class="label">Uptime</div><div class="value" id="uptime">-</div></div>
</div>
<div class="bar-wrap">
  <div class="section-title">Sentiment distribution</div>
  <div class="bar-row"><div class="name">positive</div><div class="track"><div class="fill pos" id="bar-pos"></div></div><div class="count" id="cnt-pos">-</div></div>
  <div class="bar-row"><div class="name">negative</div><div class="track"><div class="fill neg" id="bar-neg"></div></div><div class="count" id="cnt-neg">-</div></div>
  <div class="bar-row"><div class="name">neutral</div><div class="track"><div class="fill neu" id="bar-neu"></div></div><div class="count" id="cnt-neu">-</div></div>
</div>
<table>
  <thead><tr><th>Worker</th><th>State</th><th>Cores</th><th>Load</th><th>Batches</th><th>Pages</th><th>Last heartbeat</th></tr></thead>
  <tbody id="nodes"></tbody>
</table>
<script>
async function refresh() {
  try {
    const response = await fetch('/api/state');
    const s = await response.json();
    document.getElementById('error').textContent = '';
    document.getElementById('throughput').textContent = s.throughput.toFixed(1) + ' pages/s';
    document.getElementById('pages').textContent = s.totals.pages;
    document.getElementById('words').textContent = s.totals.words;
    document.getElementById('failed').textContent = s.totals.failed;
    document.getElementById('frontier').textContent = s.frontier_remaining;
    document.getElementById('inflight').textContent = s.batches_in_flight;
    document.getElementById('uptime').textContent = Math.round(s.uptime_s) + 's';
    const total = s.sentiment.positive + s.sentiment.negative + s.sentiment.neutral;
    const share = v => total > 0 ? (100 * v / total).toFixed(1) + '%' : '0%';
    document.getElementById('bar-pos').style.width = share(s.sentiment.positive);
    document.getElementById('bar-neg').style.width = share(s.sentiment.negative);
    document.getElementById('bar-neu').style.width = share(s.sentiment.neutral);
    document.getElementById('cnt-pos').textContent = share(s.sentiment.positive);
    document.getElementById('cnt-neg').textContent = share(s.sentiment.negative);
    document.getElementById('cnt-neu').textContent = share(s.sentiment.neutral);
    const rows = s.nodes.map(n =>
      '<tr><td>' + n.id + '</td>' +
      '<td><span class="badge ' + n.state + '">' + n.state + '</span></td>' +
      '<td>' + n.cores + '</td>' +
      '<td>' + (100 * n.load).toFixed(0) + '%</td>' +
      '<td>' + n.batches_done + '</td>' +
      '<td>' + n.pages_done + '</td>' +
      '<td>' + n.last_heartbeat_age_s.toFixed(1) + 's ago</td></tr>'
    ).join('');
    document.getElementById('nodes').innerHTML = rows || '<tr><td colspan="7">no workers connected yet</td></tr>';
  } catch (e) {
    document.getElementById('error').textContent = 'master unreachable, retrying...';
  }
}
setInterval(refresh, 1000);
refresh();
</script>
</body>
</html>
""";
    }
}
