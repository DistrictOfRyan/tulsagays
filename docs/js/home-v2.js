/* Tulsa Gays homepage, v2 (2026-12-11): day tiles, search, type chips and a driller
   score that stack, the day's three picks, and every event of the week in full (no
   fold, no "show more"). Drawn in Tulsa's look.
   Loaded right before the page's own inline script, which still does the Tonight /
   Tomorrow badges, card ids, ?event= deep links and the Share button. Without this
   file the page still lists every event, today first. */
(function () {
  "use strict";
  var days = document.getElementById("days");
  if (!days || !document.body.classList.contains("tgv2")) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var pad = function (n) { return (n < 10 ? "0" : "") + n; };
  var now = new Date();
  var today = now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
  var plural = function (n) { return n + (n === 1 ? " event" : " events"); };
  var tiles = $$(".day-tab", days);
  var isos = tiles.map(function (t) { return t.getAttribute("data-d"); }).filter(Boolean);
  var agenda = document.getElementById("agenda");
  var wq = document.getElementById("wq"), wmin = document.getElementById("wmin");
  var types = document.getElementById("wtypes");
  var chips = types ? $$(".chip", types) : [];
  var count = document.getElementById("wcount"), clearBtn = document.getElementById("wclear");
  // the filters: a day ("" is the whole week), a type ("" is every type), a minimum score and a search.
  // They combine with AND; the whole week, every type, is where the page starts.
  var wDay = "", wType = "";

  // today and the days already gone, from the reader's clock (the page is built once a week)
  tiles.forEach(function (t) {
    var d = t.getAttribute("data-d");
    if (!d) return;
    if (d < today) t.classList.add("past");
    if (d === today) {
      var s = document.createElement("span");
      s.className = "hoy"; s.textContent = "Today";
      t.insertBefore(s, t.firstChild);
    }
  });
  // the picks the page opens on: today's, else the next day still to come (none once the week is over)
  var pickDay = isos.indexOf(today) >= 0 ? today : (isos.filter(function (d) { return d > today; })[0] || "");

  // the whole-week order: today onward, then the days already gone
  var secs = $$(".agenda-day", agenda);
  var divider = $(".earlier-this-week", agenda);
  if (divider) divider.parentNode.removeChild(divider); // placed again below, from the reader's date
  else {
    divider = document.createElement("div");
    divider.className = "earlier-this-week";
    divider.innerHTML = "<span>Earlier this week</span>";
  }
  secs.sort(function (a, b) {
    var pa = a.getAttribute("data-day") < today, pb = b.getAttribute("data-day") < today;
    return pa === pb ? (a.getAttribute("data-day") < b.getAttribute("data-day") ? -1 : 1) : (pa ? 1 : -1);
  }).forEach(function (s) {
    if (s.getAttribute("data-day") < today && !divider.parentNode) agenda.appendChild(divider);
    // the days already gone keep every row, set lighter (home.css .agenda-day.past)
    s.classList.toggle("past", s.getAttribute("data-day") < today);
    agenda.appendChild(s);
  });
  if (!divider.parentNode) divider.hidden = true;

  // On a phone the days already gone sit behind one button at the end of the list (round 6: on a Saturday they were
  // 12,700px, 44 percent of the page). Every row stays in the page: the button says how many, one tap shows them all,
  // and any filter, day tile, "On the list" link or deep link opens the group for good. Wider screens, a reader with
  // JavaScript off, a week already over and a deep link all get every day in full.
  var pastSecs = secs.filter(function (s) { return s.getAttribute("data-day") < today; });
  var pastRows = pastSecs.reduce(function (n, s) { return n + $$(".event-card", s).length; }, 0);
  var aheadDays = secs.length - pastSecs.length;
  var phone = window.matchMedia ? window.matchMedia("(max-width: 640px)") : null;
  var deep = /[?&]event=|^#event-/.test(location.search + " " + location.hash) || /^#event-/.test(location.hash);
  var pastBtn = null;
  function openPast() {
    if (!pastBtn) return;
    agenda.classList.remove("past-closed");
    pastBtn.setAttribute("aria-expanded", "true");
  }
  if (phone && phone.matches && pastRows && aheadDays && !deep && divider.parentNode) {
    var first = new Date(pastSecs[0].getAttribute("data-day") + "T12:00:00");
    var last = new Date(pastSecs[pastSecs.length - 1].getAttribute("data-day") + "T12:00:00");
    var wk = function (d) { return d.toLocaleDateString("en-US", { weekday: "short" }); };
    pastBtn = document.createElement("button");
    pastBtn.type = "button";
    pastBtn.className = "past-toggle";
    pastBtn.setAttribute("aria-expanded", "false");
    pastBtn.innerHTML = '<span class="pt-t">Earlier this week</span><span class="pt-c"></span>' +
      '<svg viewBox="0 0 12 8" width="12" height="8" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M1 1.5l5 5 5-5"/></svg>';
    $(".pt-c", pastBtn).textContent = plural(pastRows) + " \u00b7 " + (pastSecs.length > 1 ? wk(first) + " to " + wk(last) : wk(first));
    divider.classList.add("has-toggle");
    divider.appendChild(pastBtn);
    agenda.classList.add("past-closed");
    pastBtn.addEventListener("click", function () {
      var open = pastBtn.getAttribute("aria-expanded") === "true";
      agenda.classList.toggle("past-closed", open);
      pastBtn.setAttribute("aria-expanded", open ? "false" : "true");
    });
    // a phone turned sideways past 640px gets the full list, as every wider screen does
    var wide = function () { if (!phone.matches) openPast(); };
    if (phone.addEventListener) phone.addEventListener("change", wide); else if (phone.addListener) phone.addListener(wide);
  }

  // a card added later by the community-submission injector carries none of the filter data
  var cards = $$(".agenda-day .event-card");
  cards.forEach(function (c) {
    if (!c.hasAttribute("data-r")) c.setAttribute("data-r", "0");
    if (!c.hasAttribute("data-s")) c.setAttribute("data-s", "4");
    if (!c.hasAttribute("data-c")) c.setAttribute("data-c", "community");
    if (!c.hasAttribute("data-q")) c.setAttribute("data-q", c.textContent.toLowerCase());
  });
  var TOTAL = cards.length;

  // on a phone the tiles scroll sideways: keep the chosen day in view without moving the page
  function roveTiles() {
    tiles.forEach(function (b) { b.setAttribute("tabindex", b.getAttribute("aria-selected") === "true" ? "0" : "-1"); });
  }
  function showTile() {
    if (days.scrollWidth <= days.clientWidth) return;
    var t = days.querySelector('.day-tab[aria-selected="true"]');
    if (!t) return;
    var left = t.offsetLeft - days.offsetLeft, gap = 18;
    if (left - gap < days.scrollLeft || left + t.offsetWidth + gap > days.scrollLeft + days.clientWidth)
      days.scrollLeft = Math.max(0, left - (days.clientWidth - t.offsetWidth) / 2);
  }
  // arrow keys move along the tiles, like any tab list
  days.addEventListener("keydown", function (ev) {
    var k = ev.key, i = tiles.indexOf(document.activeElement);
    if (i < 0 || ["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(k) < 0) return;
    ev.preventDefault();
    var j = k === "Home" ? 0 : k === "End" ? tiles.length - 1 : (i + (k === "ArrowRight" ? 1 : -1) + tiles.length) % tiles.length;
    tiles[j].focus();
    tiles[j].click();
  });


  function filter() {
    var q = wq.value.trim().toLowerCase(), min = +wmin.value || 0;
    var narrow = !!(q || min || wType); // anything beyond the day
    if (narrow || wDay) openPast(); // a filter shows its matches on every day, the days gone included
    var passRest = function (c) { // every filter but the day
      return +(c.getAttribute("data-s") || 0) >= min && (!wType || c.getAttribute("data-c") === wType) &&
        (!q || (c.getAttribute("data-q") || "").indexOf(q) >= 0);
    };
    var perDay = {}, perType = {}, allRest = 0;
    cards.forEach(function (c) {
      var d = c.getAttribute("data-date"), rest = passRest(c);
      if (rest) { perDay[d] = (perDay[d] || 0) + 1; allRest++; }
      // the type counts follow the day, the score and the search, but not the type itself
      if ((!wDay || d === wDay) && +(c.getAttribute("data-s") || 0) >= min && (!q || (c.getAttribute("data-q") || "").indexOf(q) >= 0)) {
        var k = c.getAttribute("data-c") || "other";
        perType[k] = (perType[k] || 0) + 1;
        perType[""] = (perType[""] || 0) + 1;
      }
      c.hidden = !(rest && (!wDay || d === wDay));
    });
    // tiles: which is chosen, and how many events each day has under the other filters
    tiles.forEach(function (t) {
      var d = t.getAttribute("data-d"), n = d ? (perDay[d] || 0) : allRest;
      t.setAttribute("aria-selected", d === wDay ? "true" : "false");
      var ct = $(".dct", t);
      if (ct) ct.textContent = plural(n);
      t.classList.toggle("zero", !n && d !== wDay);
    });
    chips.forEach(function (b) {
      var k = b.getAttribute("data-c"), n = perType[k] || 0, on = k === wType;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      var ct = $(".c", b);
      if (ct) ct.textContent = String(n);
      b.classList.toggle("zero", !n && !on);
    });
    // the driller key dims the scores the minimum leaves out
    Array.prototype.forEach.call(document.querySelectorAll("#flkey .flk"), function (li) {
      var m = li.className.match(/\bs(\d)\b/);
      li.classList.toggle("dim", !!m && +m[1] < min);
    });
    showTile();
    roveTiles();
    var shown = 0, pastShown = false;
    $$(".agenda-day", agenda).forEach(function (sec) {
      var d = sec.getAttribute("data-day");
      var vis = $$(".event-card", sec).filter(function (c) { return !c.hidden; }).length;
      var tot = $$(".event-card", sec).length;
      $$(".blk", sec).forEach(function (b) {
        b.hidden = !$$(".event-card", b).some(function (c) { return !c.hidden; });
      });
      var n = $("h3 .n", sec);
      if (n) n.textContent = narrow && tot ? vis + " of " + plural(tot) : plural(tot);
      // the chosen day always shows, saying so when nothing on it matches; other days drop out when empty
      sec.hidden = wDay ? d !== wDay : (narrow && !vis);
      var none = $(".day-none", sec);
      if (none) none.hidden = !(d === wDay && tot && !vis);
      if (!sec.hidden && d < today) pastShown = true;
      shown += vis;
    });
    divider.hidden = !(pastShown && !wDay);
    agenda.classList.toggle("one-day", !!wDay); // the tile already says which day it is
    // with the specials rail on the page, a day's picks wait until its tile is tapped
    var picks = wDay || (document.getElementById("specials") ? "" : pickDay);
    $$(".dpicks").forEach(function (p) { p.hidden = !(picks && !narrow && p.getAttribute("data-day") === picks); });
    document.getElementById("wnone").hidden = shown > 0;
    var active = !!(wDay || narrow);
    if (count) {
      count.innerHTML = "";
      count.appendChild(document.createTextNode(active ? "Showing " : "Showing all "));
      var b = document.createElement("b");
      b.textContent = String(shown);
      count.appendChild(b);
      count.appendChild(document.createTextNode(active ? " of " + plural(TOTAL) + (q ? " for \u201c" + q + "\u201d" : "") : " events"));
    }
    if (clearBtn) clearBtn.hidden = !active;
    didYouMean(q, shown);
  }

  // a search that finds nothing offers the nearest word the week's titles and venues actually use, one edit away
  // for a short word and two for a longer one (round 7: "karoke" and "majestc" found nothing and said only that)
  var vocab = null, wdym = document.getElementById("wdym");
  function words() {
    if (vocab) return vocab;
    var seen = {};
    $$(".event-card .event-name, .event-card .event-venue").forEach(function (el) {
      (el.textContent || "").toLowerCase().split(/[^a-z']+/).forEach(function (w) {
        w = w.replace(/^'+|'+$/g, "");
        if (w.length >= 4) seen[w] = 1;
      });
    });
    vocab = Object.keys(seen);
    return vocab;
  }
  // edit distance with swaps counted as one edit, giving up past the cap
  function edits(a, b, cap) {
    if (Math.abs(a.length - b.length) > cap) return cap + 1;
    var p2 = [], p1 = [], cur, i, j;
    for (j = 0; j <= b.length; j++) p1[j] = j;
    for (i = 1; i <= a.length; i++) {
      cur = [i];
      var best = i;
      for (j = 1; j <= b.length; j++) {
        cur[j] = Math.min(p1[j] + 1, cur[j - 1] + 1, p1[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cur[j] = Math.min(cur[j], p2[j - 2] + 1);
        if (cur[j] < best) best = cur[j];
      }
      if (best > cap) return cap + 1;
      p2 = p1; p1 = cur;
    }
    return p1[b.length];
  }
  function didYouMean(q, shown) {
    if (!wdym) return;
    wdym.hidden = true;
    wdym.textContent = "";
    if (!q || shown || /\s/.test(q) || q.length < 4) return;
    var cap = q.length <= 5 ? 1 : 2, best = "", bd = cap + 1;
    words().forEach(function (w) {
      var d = edits(q, w, cap);
      if (d > 0 && (d < bd || (d === bd && w.length < best.length))) { bd = d; best = w; }
    });
    if (!best) return;
    wdym.appendChild(document.createTextNode("Did you mean "));
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = best;
    b.addEventListener("click", function () { wq.value = best; filter(); wq.focus(); });
    wdym.appendChild(b);
    wdym.appendChild(document.createTextNode("?"));
    wdym.hidden = false;
  }

  function clearAll() {
    wDay = ""; wType = ""; wq.value = ""; wmin.value = "0";
    filter();
  }

  days.addEventListener("click", function (ev) {
    var t = ev.target.closest(".day-tab");
    if (!t) return;
    wDay = t.getAttribute("data-d");
    filter();
  });
  if (types) types.addEventListener("click", function (ev) {
    var b = ev.target.closest(".chip");
    if (!b) return;
    var k = b.getAttribute("data-c");
    wType = k === wType ? "" : k; // a second tap on a chosen type lets it go
    filter();
  });
  wq.addEventListener("input", filter);
  // What people look for, and what we don't have. Only the words, two seconds after they stop typing,
  // and nothing that looks like an email or a phone number.
  var noteWait, noteLast = "";
  wq.addEventListener("input", function () {
    clearTimeout(noteWait);
    noteWait = setTimeout(function () {
      var s = wq.value.trim().toLowerCase().slice(0, 40), none = document.getElementById("wnone");
      if (s.length < 3 || s === noteLast || /@|\d{4}/.test(s) || typeof window.gtag !== "function") return;
      noteLast = s; window.gtag("event", none && !none.hidden ? "search_none" : "site_search", { search_term: s });
    }, 2000);
  });
  wmin.addEventListener("change", filter);
  if (clearBtn) clearBtn.addEventListener("click", function () { clearAll(); wq.focus(); });
  document.addEventListener("click", function (ev) {
    if (ev.target.closest("[data-clear]")) { clearAll(); return; }
    // "On the list" under a pick: go to that row, clearing any filter that hides it
    var a = ev.target.closest("[data-jump]");
    if (!a) return;
    var c = document.getElementById(a.getAttribute("data-jump"));
    if (!c) return;
    ev.preventDefault();
    if (c.hidden || (c.closest(".agenda-day") || {}).hidden) clearAll();
    if (c.closest(".agenda-day.past")) openPast();
    c.scrollIntoView({ block: "center" });
    c.classList.add("event-highlight");
    setTimeout(function () { c.classList.remove("event-highlight"); }, 2400);
  });
  filter();
  // on a phone the tiles open on today, not on All, Mon, Tue, Wed with today off to the right (round 5); All
  // stays selected, the strip only scrolls
  (function () {
    var t = days.querySelector('.day-tab[data-d="' + (pickDay || today) + '"]');
    if (!t || days.scrollWidth <= days.clientWidth) return;
    var left = t.offsetLeft - days.offsetLeft;
    if (left + t.offsetWidth > days.clientWidth) days.scrollLeft = Math.max(0, left - 12);
  })();

  // the search hint, the longest one that fits the box as drawn (round 6: 'Search the' was all that showed at 390;
  // round 8: a width rule left "...a bar's nam" cut off from 448 to 768). Measured, so it holds at every width.
  (function () {
    var hints = [wq.getAttribute("placeholder") || "Search the week: drag, karaoke, a bar's name",
                 "Search: drag, karaoke, a bar's name", "Search: drag, karaoke, a bar", "Search: drag, karaoke", "Search"];
    var cv = document.createElement("canvas").getContext("2d");
    var fit = function () {
      var st = getComputedStyle(wq);
      var room = wq.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight);
      if (!cv || !(room > 0)) return;
      cv.font = st.fontStyle + " " + st.fontWeight + " " + st.fontSize + " " + st.fontFamily;
      for (var k = 0; k < hints.length; k++) {
        if (cv.measureText(hints[k]).width <= room || k === hints.length - 1) { wq.setAttribute("placeholder", hints[k]); return; }
      }
    };
    fit();
    window.addEventListener("resize", fit);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  })();

  // minutes into a row's own date: a 12:30 AM competition after a Friday show is minute 1470 of Friday, so at 12:45 AM
  // Saturday the Friday pick is still on (round 8: Bad Boys On The Block read Over at 10:45 PM)
  var dayMin = function (d, mm) {
    if (d === today) return mm;
    var y = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    if (d === y.getFullYear() + "-" + pad(y.getMonth() + 1) + "-" + pad(y.getDate())) return mm + 1440;
    return d < today ? Infinity : -Infinity;
  };

  // a pick whose start was more than three hours ago says so, the event-of-the-week box's rule (round 6: at 9:30 PM the
  // day's picks still offered a brunch and a matinee that had ended)
  (function () {
    var m = now.getHours() * 60 + now.getMinutes();
    $$(".dpick[data-date]").forEach(function (p) {
      // over once its end has passed, or three hours after its LAST show starts (round 7: a pick with a 2:00 and a
      // 7:00 show read Over at 5 PM)
      var d = p.getAttribute("data-date"), st = p.getAttribute("data-start"), en = p.getAttribute("data-end");
      var x = dayMin(d, m);
      if (!(st === null ? d < today : x > (en !== null ? +en : +st + 180))) return;
      p.classList.add("over");
      var tag = document.createElement("span");
      tag.className = "over-tag"; tag.textContent = "Over";
      var hd = $(".hd", p);
      if (hd) hd.insertBefore(tag, $(".n", hd));
    });
  })();

  // a phone's first screen answers "what's on tonight?": the day's own picks, the ones not over yet, each with its reason to go (2026-12-31,
  // the owner: "people know that we're looking for a quick answer as to what's happening tonight"). Once they are down to one or two, what
  // else is still on steps in (data-next, tools/home_v2.py stand_ins), one bar night at most while anything else is on; and only when nothing
  // is left tonight does it name the next day (2027-01-01: on a Saturday at 9:30 PM it was already on to Sunday)
  (function () {
    var box = document.getElementById("now");
    if (!box) return;
    var m = now.getHours() * 60 + now.getMinutes();
    var json = function (el, k) { try { return JSON.parse(el && el.getAttribute(k) || "[]"); } catch (err) { return []; } };
    // the start a reader can still make: a play until 45 minutes in, a class for an hour and a half, a bar night for three hours, or until the
    // posted end; of two shows the next one (at 6:30 PM the box gave a play's matinee time). null when it is over.
    var soon = function (r, d) {
      if (r.s === null) return d >= today ? r : null;
      var x = dayMin(d, m), list = r.sh && r.sh.length ? r.sh : [[+r.s, r.h, r.a]], stay = { show: 45, out: 90 }[r.k] || 180;
      for (var i = 0; i < list.length; i++) {
        if (x <= (r.k !== "show" && +r.e && i === list.length - 1 ? +r.e : list[i][0] + stay)) { r.s = list[i][0]; r.h = list[i][1]; r.a = list[i][2]; return r; }
      }
      return null;
    };
    var ahead = function (list, d) { return list.map(function (r) { return soon(r, d); }).filter(Boolean); };
    var row = function (p) {
      var t = $(".event-time", p), ap = $(".event-ampm", p), l = $("h4 a", p), w = $(".at", p), tag = $(".tag", p), hk = $(".hk", p), why = tag ? tag.textContent.trim() : "";
      return { n: p.getAttribute("data-short") || ($("h4", p) || p).textContent.trim(), v: w ? w.textContent.trim() : "", u: l ? l.href : "", out: l && l.target,
        w: why === "Top pick" ? "" : why, s: p.getAttribute("data-start"), e: p.getAttribute("data-end"), k: p.getAttribute("data-kind"), r: p.getAttribute("data-weekly") ? 1 : 0, sh: json(p, "data-shows"),
        h: t ? t.textContent : "", a: ap ? ap.textContent : "", hk: hk ? hk.textContent : "" };
    };
    var day = "", picks = [];
    isos.slice().sort().forEach(function (d) {
      if (day) return;
      var evening = d < today || (d === today && m >= 960), rows = ahead($$('.dpicks[data-day="' + d + '"] .dpick').map(row), d);
      var next = ahead(json($('.dpicks[data-day="' + d + '"]'), "data-next"), d);   // what else is on that day
      var timed = rows.filter(function (r) { return r.s !== null; });
      if (evening) rows = timed;   // an exhibition with no hour is not what is on tonight
      // one bar night at most while anything else is on; after that a second one only when it isn't on every week. A day posted before that
      // rule can have two among its three: the one that isn't on every week stays, the other goes to the end of the line.
      var bar = function (r) { return r.k === "bar"; }, bars = rows.filter(bar), stays = bars.filter(function (r) { return !r.r; })[0] || bars[0];
      rows = rows.filter(function (r) { return !bar(r) || r === stays; });
      next = next.concat(bars.filter(function (r) { return r !== stays; }));
      [false, true].forEach(function (any) {
        next.forEach(function (x) {
          if (rows.length < 3 && !rows.some(function (r) { return r === x || r.v === x.v; }) && (!bar(x) || any && !x.r || !rows.some(bar))) rows.push(x);
        });
      });
      if (rows.length) { day = d; picks = rows.sort(function (p, q) { return (p.s === null ? 9999 : +p.s) - (q.s === null ? 9999 : +q.s); }); }
    });
    if (!day) return;
    var a = new Date(day + "T12:00:00"), gap = Math.round((a - new Date(today + "T12:00:00")) / 864e5);
    var word = gap < 0 || (gap === 0 && m >= 960) ? "Tonight" : gap === 0 ? "Today" : gap === 1 ? "Tomorrow" : a.toLocaleDateString("en-US", { weekday: "long" });
    var add = function (to, tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; to.appendChild(n); return n; };
    var hd = add(box, "div", "now-h");
    add(hd, "b", "", word); add(hd, "span", "", a.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" }));
    var ul = add(box, "ul");
    picks.forEach(function (p) {
      var li = add(ul, "li");
      li.setAttribute("data-start", p.s || ""); li.setAttribute("data-end", p.e || ""); li.setAttribute("data-kind", p.k || ""); li.setAttribute("data-weekly", p.r ? "1" : "");
      var tm = add(li, "div", "tm"); add(tm, "b", "", p.h); add(tm, "small", "", p.a);
      var bd = add(li, "div", "bd"), link = add(bd, "a", "", p.n);
      if (p.u) { link.href = p.u; if (p.out || p.u.indexOf("http") === 0 && p.u.indexOf(location.origin) !== 0) { link.target = "_blank"; link.rel = "noopener"; } }
      if (p.hk) add(bd, "div", "hk", p.hk);
      var sub = add(bd, "div", "sub");
      if (p.w) { add(sub, "i", "", p.w); sub.appendChild(document.createTextNode(" \u00b7 ")); }
      sub.appendChild(document.createTextNode(p.v));
    });
    var n = $$('.event-card[data-date="' + day + '"]', agenda).length;
    var all = add(box, "a", "all", "All " + plural(n) + (gap === 0 ? " today" : " on " + a.toLocaleDateString("en-US", { weekday: "long" })));
    all.href = "#days";
    all.addEventListener("click", function (ev) {
      var tile = days.querySelector('.day-tab[data-d="' + day + '"]');
      if (!tile) return;
      ev.preventDefault(); tile.click(); days.scrollIntoView({ block: "start" });
    });
    box.setAttribute("data-day", day);
    box.hidden = false;
  })();

  // "Not every week": the reader's day has its own list, best first (data-on="2027-01-01:0" is a card's place that day), so a party
  // that is over makes room for the next one (2026-12-31: New Year's Eve would have led the row until Monday). A night runs to 5 AM.
  (function () {
    var rail = document.getElementById("specials"), row = rail && $(".sp-row", rail);
    if (!row) return;
    var m = now.getHours() * 60 + now.getMinutes(), c = new Date(now.getTime() - 5 * 36e5);
    var night = c.getFullYear() + "-" + pad(c.getMonth() + 1) + "-" + pad(c.getDate());
    var cards = $$(".spk[data-on]", row), dates = [];
    var place = function (k, d) {
      var x = (" " + k.getAttribute("data-on")).split(" " + d + ":")[1];
      return x === undefined ? -1 : parseInt(x, 10);
    };
    var over = function (k) {
      var d = k.getAttribute("data-date"), st = k.getAttribute("data-start"), en = k.getAttribute("data-end"), x = dayMin(d, m);
      return st === null ? d < night : x > (en !== null ? +en : +st + 180);
    };
    var list = function (d) {
      return cards.filter(function (k) { return place(k, d) >= 0; }).sort(function (a, b) { return place(a, d) - place(b, d); });
    };
    cards.forEach(function (k) {
      k.getAttribute("data-on").split(" ").forEach(function (x) { x = x.split(":")[0]; if (dates.indexOf(x) < 0) dates.push(x); });
    });
    dates.sort();
    if (!cards.length || night < dates[0]) return; // built ahead of its week: leave it as it is
    var from = dates.filter(function (d) { return d >= night; });
    var show = [], most = from.length ? list(from[0]).length : 0;
    from.forEach(function (d) {
      list(d).forEach(function (k) { if (show.length < most && !over(k) && show.indexOf(k) < 0) show.push(k); });
    });
    cards.forEach(function (k) { k.hidden = show.indexOf(k) < 0; });
    show.concat(cards.filter(function (k) { return k.hidden; })).forEach(function (k) { row.appendChild(k); });
    rail.hidden = !show.length;
  })();

  // a build that is late on Monday leaves last week up: say so at the top, with the way to the archive
  (function () {
    var st = document.getElementById("stale"), end = st && st.getAttribute("data-end");
    if (!st || !end || today <= end) return;
    var hero = document.querySelector(".hero");
    if (hero && hero.parentNode) hero.parentNode.insertBefore(st, hero);
    st.hidden = false;
  })();

  // event of the week: strike the nights gone, mark tonight, let the date stub show the next night still to come,
  // and once the last night is over, retire the box (round 5: from late Friday through Sunday it showed "Closing night
  // ... Last chance" beside "The run has ended"). Tonight counts as gone three hours after the start time.
  var box = document.querySelector(".eotw-box[data-nights]");
  if (box) {
    var nowD = new Date(), mins = nowD.getHours() * 60 + nowD.getMinutes();
    var startAt = function (el) { return +(el.getAttribute("data-start") || 1200); };
    var gone = function (d, st, en) { return dayMin(d, mins) > (en ? +en : st + 180); };
    var start = startAt(box), ends = box.getAttribute("data-end");
    var all = box.getAttribute("data-nights").split(",").filter(Boolean);
    Array.prototype.forEach.call(box.querySelectorAll(".runs span[data-date]"), function (r) {
      var d = r.getAttribute("data-date");
      if (gone(d, start, ends)) r.classList.add("past");
      else if (d === today) r.classList.add("now");
    });
    var next = all.filter(function (d) { return !gone(d, start, ends); })[0];
    var show = next || all[all.length - 1];
    var stub = box.querySelector(".stub[data-runs]");
    if (stub && show) {
      var dt = new Date(show + "T12:00:00");
      stub.querySelector(".sd").textContent = dt.toLocaleDateString("en-US", { weekday: "short" });
      stub.querySelector(".sn").textContent = String(dt.getDate());
      stub.querySelector(".sm").textContent = dt.toLocaleDateString("en-US", { month: "short" });
    }
    var copies = box.querySelectorAll(".d[data-date]");
    if (copies.length) Array.prototype.forEach.call(copies, function (c) { c.hidden = c.getAttribute("data-date") !== show; });
    if (copies.length && !box.querySelector('.d[data-date="' + show + '"]')) Array.prototype.forEach.call(copies, function (c, k) { c.hidden = k !== 0; });
    var after = box.querySelector(".eotw-next");
    if (!next && after) { // the run is over: no last-chance copy, no ticket link, the next pick still ahead
      box.classList.add("wrapped");
      after.hidden = false;
      var ahead = Array.prototype.filter.call(after.querySelectorAll(".nx"), function (p) {
        var en = p.getAttribute("data-end"), d = p.getAttribute("data-date");
        return en !== null ? dayMin(d, mins) <= +en : !gone(d, startAt(p));
      })[0];
      if (ahead) {
        ahead.hidden = false;
        // already started tonight (a karaoke night, a brunch's first show): say it is on now, not still ahead
        var lbl = ahead.querySelector(".nl"), at = dayMin(ahead.getAttribute("data-date"), mins);
        if (lbl && at !== Infinity && at >= startAt(ahead)) lbl.textContent = "On now:";
      }
    }
  }

  // the page's own script adds a Tonight / Today / Tomorrow badge to every card; under a heading that
  // already names the day that was 38 badges on one Friday (2026-12-11 review). The day heading says it once.
  var tmr = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  var tomorrow = tmr.getFullYear() + "-" + pad(tmr.getMonth() + 1) + "-" + pad(tmr.getDate());
  secs.forEach(function (sec) {
    var d = sec.getAttribute("data-day"), h = $("h3", sec);
    if (!h || (d !== today && d !== tomorrow)) return;
    var w = document.createElement("span");
    w.className = "when"; w.textContent = d === today ? "Today" : "Tomorrow";
    h.insertBefore(w, $(".n", h));
  });
  document.addEventListener("DOMContentLoaded", function () {
    $$(".ev .urgency-badge").forEach(function (b) { b.parentNode.removeChild(b); });
  });

  // a small bar that stays on screen once the filters scroll away: the day, the live count, and a
  // button back up to the filters (on a phone the filters were 4,000px behind by Sunday)
  var tools = document.getElementById("wtools");
  if (tools && count && "IntersectionObserver" in window) {
    var bar = document.createElement("div");
    bar.className = "wbar"; bar.id = "wbar"; bar.hidden = true;
    bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "Filters");
    bar.innerHTML = '<span class="wb-d"></span><span class="wb-n"></span><button type="button">Filters</button>';
    document.body.appendChild(bar);
    var past = false, inList = false;
    var paint = function () {
      // read the places afresh: a jump (a deep link, "On the list", the past-days button) can carry the filters from
      // below the screen to above it without ever crossing it, and an observer only reports a crossing (round 6)
      var tr = tools.getBoundingClientRect(), ar = agenda.getBoundingClientRect();
      past = tr.bottom < 0;
      inList = ar.top < window.innerHeight && ar.bottom > 0;
      var t = wDay ? $('.day-tab[data-d="' + wDay + '"] .dn', days) : null;
      $(".wb-d", bar).textContent = t ? t.textContent : "This week";
      var m = (count.textContent.match(/(\d+)/) || [])[1] || "0";
      $(".wb-n", bar).innerHTML = "<b>" + m + "</b> of " + TOTAL + " events";
      bar.hidden = !(past && inList);
    };
    new IntersectionObserver(paint).observe(tools);
    new IntersectionObserver(paint).observe(agenda);
    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function () { ticking = false; paint(); });
    }, { passive: true });
    // back up to the day tiles, clear of the sticky header (round 5: scrolling to the tools block cut the tiles off)
    $("button", bar).addEventListener("click", function () {
      var head = document.querySelector(".site-header"), hh = 0;
      if (head && /sticky|fixed/.test(getComputedStyle(head).position)) hh = head.getBoundingClientRect().height;
      window.scrollTo({ top: Math.max(0, days.getBoundingClientRect().top + window.pageYOffset - hh - 12), behavior: "smooth" });
    });
    [days, types, wq, wmin, clearBtn].forEach(function (el) {
      if (el) { el.addEventListener("click", function () { setTimeout(paint, 0); }); el.addEventListener("input", function () { setTimeout(paint, 0); }); el.addEventListener("change", function () { setTimeout(paint, 0); }); }
    });
  }
})();
