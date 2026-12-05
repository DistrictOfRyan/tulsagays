/* Inline newsletter signup (2026-12-05).
 *
 * Why: the only signup form lived on /newsletter.html, which had at most 24
 * visitors from September through November while the homepage was the landing
 * page for 919 sessions in 90 days (GA4). This turns each newsletter call-to-
 * action block into an email form right where readers already are.
 *
 * It posts to Kit form 9410973, the same endpoint /newsletter.html uses. Kit
 * still sends the double opt-in confirmation, so scripted signups (which never
 * confirm) are filtered exactly as before. Without JavaScript the plain
 * "Subscribe" link stays and goes to /newsletter.html.
 *
 * A block opts in with data-nl-inline="<where>" (homepage) or the class
 * newsletter-cta-block (blog guides, added by tools/elevate_blog.py). <where>
 * rides along to the thank-you page as ?src= and to GA4 as event
 * newsletter_signup {location}, so each placement can be measured.
 */
(function () {
  var ACTION = 'https://app.convertkit.com/forms/9410973/subscriptions';
  var CSS = '.nl-inline-form{display:flex;flex-wrap:wrap;gap:.5rem;justify-content:center;max-width:460px;margin:0 auto;position:relative}' +
    '.nl-inline-form input[type=email]{flex:1 1 220px;min-width:0;padding:.65rem .8rem;font-size:1rem;border-radius:6px;' +
    'border:1px solid rgba(128,128,128,.55);background:transparent;color:inherit}' +
    '.nl-inline-form button{cursor:pointer;flex:0 0 auto}' +
    '.nl-inline-form button[disabled]{opacity:.7;cursor:wait}' +
    '.nl-inline-hp{position:absolute;left:-9999px;width:1px;height:1px;opacity:0}' +
    '.nl-inline-msg{flex-basis:100%;margin:.4rem 0 0;font-size:.85rem}';

  function track(name, params) {
    try { if (typeof window.gtag === 'function') { window.gtag('event', name, params); } } catch (e) { /* analytics never blocks a signup */ }
  }

  function addStyles() {
    if (document.getElementById('nl-inline-css')) { return; }
    var s = document.createElement('style');
    s.id = 'nl-inline-css';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  function enhance(block, n) {
    var link = block.querySelector('a[data-nl-link], a.ncta-btn');
    if (!link || block.querySelector('form.nl-inline-form')) { return; }
    var where = block.getAttribute('data-nl-inline') ||
      ('blog:' + (location.pathname.split('/').pop() || '').replace(/\.html$/, ''));

    var form = document.createElement('form');
    form.className = 'nl-inline-form';
    form.action = ACTION;
    form.method = 'POST';

    var hp = document.createElement('input');
    hp.type = 'text'; hp.name = 'hp_email'; hp.tabIndex = -1; hp.autocomplete = 'off';
    hp.className = 'nl-inline-hp'; hp.setAttribute('aria-hidden', 'true');

    var email = document.createElement('input');
    email.type = 'email'; email.name = 'email_address'; email.required = true;
    email.autocomplete = 'email'; email.placeholder = 'you@example.com';
    email.id = 'nl-inline-email-' + n;
    email.setAttribute('aria-label', 'Email address');

    var btn = document.createElement('button');
    btn.type = 'submit';
    btn.className = link.className;
    btn.style.cssText = link.style.cssText;
    btn.textContent = 'Sign me up';

    var msg = document.createElement('p');
    msg.className = 'nl-inline-msg';
    msg.setAttribute('role', 'status');

    form.appendChild(hp); form.appendChild(email); form.appendChild(btn); form.appendChild(msg);

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (hp.value) { return; } // bot trap: drop silently
      if (!email.value || !email.checkValidity()) { email.reportValidity(); return; }
      btn.disabled = true;
      btn.textContent = 'Signing you up...';
      msg.textContent = '';
      var body = new URLSearchParams();
      body.append('email_address', email.value);
      fetch(ACTION, { method: 'POST', headers: { 'Accept': 'application/json' }, body: body })
        .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
        .then(function () {
          track('newsletter_signup', { location: where });
          window.location.href = '/newsletter-thanks.html?src=' + encodeURIComponent(where);
        })
        .catch(function () {
          btn.disabled = false;
          btn.textContent = 'Sign me up';
          msg.innerHTML = 'That did not go through. Try again, or use the <a href="/newsletter.html">full signup page</a>.';
        });
    });

    link.parentNode.replaceChild(form, link);
  }

  function init() {
    var blocks = document.querySelectorAll('[data-nl-inline], .newsletter-cta-block');
    if (!blocks.length || !window.fetch || !window.URLSearchParams) { return; }
    addStyles();
    for (var i = 0; i < blocks.length; i++) { enhance(blocks[i], i); }
  }

  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})();
