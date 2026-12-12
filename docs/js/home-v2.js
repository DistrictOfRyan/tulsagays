/* Tulsa Gays homepage, v2 (2026-12-11): day tiles, search, type chips and a flamingo
   score that stack, the day's three picks, and every event of the week in full (no
   fold, no "show more"). The same experience as pvgays.com, in Tulsa's look.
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
    agenda.appendChild(s);
  });
  if (!divider.parentNode) divider.hidden = true;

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

  var plural = function (n) { return n + (n === 1 ? " event" : " events"); };

  function filter() {
    var q = wq.value.trim().toLowerCase(), min = +wmin.value || 0;
    var narrow = !!(q || min || wType); // anything beyond the day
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
    // the flamingo key dims the scores the minimum leaves out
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
    var picks = wDay || pickDay;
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
    c.scrollIntoView({ block: "center" });
    c.classList.add("event-highlight");
    setTimeout(function () { c.classList.remove("event-highlight"); }, 2400);
  });
  filter();

  // event of the week over several nights: strike the nights gone, mark tonight, and let the date stub
  // show the next night still to come
  // tonight counts as gone three hours after the start time, so "tonight" never sits on a show that is over
  var stub = document.querySelector(".eotw-box .stub[data-runs]");
  if (stub) {
    var nowD = new Date(), mins = nowD.getHours() * 60 + nowD.getMinutes();
    var start = +(stub.getAttribute("data-start") || 1200);
    var gone = function (d) { return d < today || (d === today && mins > start + 180); };
    var all = stub.getAttribute("data-runs").split(",");
    Array.prototype.forEach.call(document.querySelectorAll(".eotw-box .runs span[data-date]"), function (r) {
      var d = r.getAttribute("data-date");
      if (gone(d)) r.classList.add("past");
      else if (d === today) r.classList.add("now");
    });
    var next = all.filter(function (d) { return !gone(d); })[0];
    var show = next || all[all.length - 1];
    var dt = new Date(show + "T12:00:00");
    stub.querySelector(".sd").textContent = dt.toLocaleDateString("en-US", { weekday: "short" });
    stub.querySelector(".sn").textContent = String(dt.getDate());
    stub.querySelector(".sm").textContent = dt.toLocaleDateString("en-US", { month: "short" });
    var copies = document.querySelectorAll(".eotw-box .d[data-date]");
    if (copies.length) Array.prototype.forEach.call(copies, function (c) { c.hidden = c.getAttribute("data-date") !== show; });
    if (!copies.length || !document.querySelector('.eotw-box .d[data-date="' + show + '"]')) Array.prototype.forEach.call(copies, function (c, k) { c.hidden = k !== 0; });
    if (!next) { // the run is over: say so, and stop selling tickets
      stub.classList.add("ended");
      var go = document.querySelector(".eotw-box .go");
      if (go) { var sp = document.createElement("span"); sp.className = "go ended"; sp.textContent = "The run has ended"; go.replaceWith(sp); }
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
      var t = wDay ? $('.day-tab[data-d="' + wDay + '"] .dn', days) : null;
      $(".wb-d", bar).textContent = t ? t.textContent : "This week";
      var m = (count.textContent.match(/(\d+)/) || [])[1] || "0";
      $(".wb-n", bar).innerHTML = "<b>" + m + "</b> of " + TOTAL + " events";
      bar.hidden = !(past && inList);
    };
    new IntersectionObserver(function (es) {
      es.forEach(function (e) { past = !e.isIntersecting && e.boundingClientRect.top < 0; });
      paint();
    }).observe(tools);
    new IntersectionObserver(function (es) {
      es.forEach(function (e) { inList = e.isIntersecting; });
      paint();
    }).observe(agenda);
    $("button", bar).addEventListener("click", function () { tools.scrollIntoView({ block: "start" }); });
    [days, types, wq, wmin, clearBtn].forEach(function (el) {
      if (el) { el.addEventListener("click", function () { setTimeout(paint, 0); }); el.addEventListener("input", function () { setTimeout(paint, 0); }); el.addEventListener("change", function () { setTimeout(paint, 0); }); }
    });
  }
})();
