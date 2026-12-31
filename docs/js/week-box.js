/* The "this week" box in the articles. It shows what the front page's first rail shows on the reader's day: what doesn't happen every week and
   isn't over yet, five at most, in the order of the week. tools/home_v2.py box_rows() writes the list, tools/elevate_blog.py puts it here. */
(function () {
  var w = document.getElementById('lew-list');
  if (!w) return;
  var tz = 'America/Chicago', t = new Date(), all = '<a href="/">tulsagays.com</a>';
  var day = new Intl.DateTimeFormat('en-CA', { timeZone: tz }).format(new Date(t - 18e6));   // a night counts until 5 AM
  var c = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit' }).format(t).split(':');
  var now = +c[0] * 60 + +c[1] + (+c[0] < 5 ? 1440 : 0);
  function esc(s) { return String(s || '').replace(/[&<>"]/g, function (x) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[x]; }); }
  function rank(e) {
    var n = 99;
    (e.on || []).forEach(function (o) { var p = o.split(':'); if (p[0] === day) n = +p[1]; });
    return n;
  }
  function row(e) {
    var tonight = e.date === day, d = tonight ? (+e.till <= 1140 ? 'Today' : 'Tonight') : e.day_short;
    var name = e.url ? '<a href="' + esc(e.url) + '" target="_blank" rel="noopener" style="color:inherit">' + esc(e.name) + '</a>' : esc(e.name);
    var more = [e.why, e.when, e.place || e.venue].filter(Boolean).map(esc).join(' \u00b7 ');
    return '<div class="lew-event"><span class="lew-day" style="flex:none;width:4.4em">' + esc(d) + '</span><span class="lew-name">' + name
      + (more ? '<span style="display:block;color:var(--text-muted,#888);font-size:.78rem;line-height:1.5">' + more + '</span>' : '') + '</span></div>';
  }
  fetch('/data/events-current.json').then(function (r) { return r.ok ? r.json() : Promise.reject(); }).then(function (list) {
    var left = list.filter(function (e) { return e.date > day || (e.date === day && (!e.till || +e.till > now)); });
    left.sort(function (a, b) { return rank(a) - rank(b); });
    left = left.slice(0, 5).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : list.indexOf(a) - list.indexOf(b); });
    w.innerHTML = left.length ? left.map(row).join('')
      : '<p class="lew-empty">Nothing special is left on this week\'s list. The next one goes up Monday morning, and the regular nights are at ' + all + '.</p>';
  }).catch(function () { w.innerHTML = '<p class="lew-empty">See ' + all + ' for this week\'s events.</p>'; });
})();
