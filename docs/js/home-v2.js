/* Tulsa Gays homepage, v2 (2026-12-11): day tiles, search, the day's three picks and
   an agenda that opens on each day's best eight. The same experience as pvgays.com.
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
  var FOLD = 8;
  var tiles = $$(".day-tab", days);
  var isos = tiles.map(function (t) { return t.getAttribute("data-d"); }).filter(Boolean);
  var agenda = document.getElementById("agenda");
  var wq = document.getElementById("wq"), wmin = document.getElementById("wmin");
  var open = {};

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
  var wDay = isos.indexOf(today) >= 0 ? today : isos[0];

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

  // a card added later by the community-submission injector carries none of the ranking data
  $$(".agenda-day .event-card").forEach(function (c) {
    if (!c.hasAttribute("data-r")) c.setAttribute("data-r", "0");
    if (!c.hasAttribute("data-s")) c.setAttribute("data-s", "4");
    if (!c.hasAttribute("data-q")) c.setAttribute("data-q", c.textContent.toLowerCase());
  });

  // on a phone the tiles scroll sideways: keep the chosen day in view without moving the page
  var daysRow = document.getElementById("days");
  function roveTiles() {
    Array.prototype.forEach.call(document.querySelectorAll("#days .day-tab"), function (b) {
      b.setAttribute("tabindex", b.getAttribute("aria-selected") === "true" ? "0" : "-1");
    });
    if (!document.querySelector('#days .day-tab[tabindex="0"]')) { var f = document.querySelector("#days .day-tab"); if (f) f.setAttribute("tabindex", "0"); }
  }
  function showTile() {
    if (!daysRow || daysRow.scrollWidth <= daysRow.clientWidth) return;
    var t = daysRow.querySelector('.day-tab[aria-selected="true"]');
    if (!t) return;
    var left = t.offsetLeft - daysRow.offsetLeft, pad = 18;
    if (left - pad < daysRow.scrollLeft || left + t.offsetWidth + pad > daysRow.scrollLeft + daysRow.clientWidth)
      daysRow.scrollLeft = Math.max(0, left - (daysRow.clientWidth - t.offsetWidth) / 2);
  }
  // arrow keys move along the tiles, like any tab list
  if (daysRow) daysRow.addEventListener("keydown", function (ev) {
    var k = ev.key, i = tiles.indexOf(document.activeElement);
    if (i < 0 || ["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(k) < 0) return;
    ev.preventDefault();
    var j = k === "Home" ? 0 : k === "End" ? tiles.length - 1 : (i + (k === "ArrowRight" ? 1 : -1) + tiles.length) % tiles.length;
    tiles[j].focus();
    tiles[j].click();
  });

  function filter() {
    var q = wq.value.trim().toLowerCase(), min = +wmin.value || 0;
    var day = q ? "" : wDay;
    var narrow = !!(q || min);
    var allWeek = !day && !narrow;
    tiles.forEach(function (t) {
      t.setAttribute("aria-selected", !q && t.getAttribute("data-d") === wDay ? "true" : "false");
    });
    showTile();
    roveTiles();
    var any = 0, pastShown = false;
    $$(".agenda-day", agenda).forEach(function (sec) {
      var d = sec.getAttribute("data-day");
      var cards = $$(".event-card", sec);
      var hits = cards.filter(function (c) {
        return (!day || d === day) && +(c.getAttribute("data-s") || 0) >= min &&
          (!q || (c.getAttribute("data-q") || "").indexOf(q) >= 0);
      });
      var keep;
      if (allWeek) keep = hits.filter(function (c) { return +c.getAttribute("data-r") < 3; });
      else if (narrow || open[d] || hits.length <= FOLD + 2) keep = hits;
      else keep = hits.filter(function (c) { return +c.getAttribute("data-r") < FOLD; });
      cards.forEach(function (c) { c.hidden = keep.indexOf(c) < 0; });
      $$(".blk", sec).forEach(function (b) {
        b.hidden = !$$(".event-card", b).some(function (c) { return !c.hidden; });
      });
      var more = $(".blk-more", sec);
      if (more) {
        var can = !narrow && !allWeek && d === day && hits.length > FOLD + 2;
        more.hidden = !can;
        if (can) {
          more.setAttribute("aria-expanded", open[d] ? "true" : "false");
          more.textContent = open[d] ? "Show fewer" : "Show all " + hits.length + " " + more.getAttribute("data-day-name") + " events";
        }
      }
      var go = $(".day-more", sec);
      if (go) go.hidden = !allWeek;
      sec.hidden = !(keep.length || (d === day && !narrow));
      if (!sec.hidden && d < today) pastShown = true;
      any += allWeek ? hits.length : keep.length;
    });
    divider.hidden = !(pastShown && !day);
    agenda.classList.toggle("one-day", !!day && !narrow); // the tile already says which day it is
    $$(".dpicks").forEach(function (p) { p.hidden = !(day && !narrow && p.getAttribute("data-day") === day); });
    document.getElementById("wnone").hidden = any > 0;
    var s = document.getElementById("wsearching");
    s.hidden = !q;
    if (q) {
      s.innerHTML = "";
      s.appendChild(document.createTextNode(any + (any === 1 ? " match" : " matches") + " for “" + q + "” across the whole week"));
      var b = document.createElement("button");
      b.type = "button"; b.className = "clear"; b.id = "wclear"; b.textContent = "Clear search";
      s.appendChild(b);
    }
  }

  // land a shared link (?event= or #id) on its card: open its day, unfolded
  var m = location.search.match(/[?&]event=([^&]+)/);
  var target = document.getElementById(m ? decodeURIComponent(m[1]) : location.hash.slice(1));
  if (target && target.classList.contains("event-card")) {
    var sec = target.closest(".agenda-day");
    if (sec) { wDay = sec.getAttribute("data-day"); open[wDay] = true; }
  }

  days.addEventListener("click", function (ev) {
    var t = ev.target.closest(".day-tab");
    if (!t) return;
    wDay = t.getAttribute("data-d");
    wq.value = "";
    filter();
  });
  wq.addEventListener("input", filter);
  wmin.addEventListener("change", filter);
  document.getElementById("wsearching").addEventListener("click", function (ev) {
    if (!ev.target.closest("#wclear")) return;
    wq.value = ""; filter(); wq.focus();
  });
  agenda.addEventListener("click", function (ev) {
    var go = ev.target.closest(".day-more");
    if (go) { wDay = go.getAttribute("data-go"); filter(); document.getElementById("week").scrollIntoView({ block: "start" }); return; }
    var more = ev.target.closest(".blk-more");
    if (more) {
      var sec = more.closest(".agenda-day"), d = sec.getAttribute("data-day");
      open[d] = !open[d];
      filter();
      if (!open[d]) sec.scrollIntoView({ block: "start" });
      return;
    }
    // tap a row to read its whole description
    var row = ev.target.closest(".ev");
    if (row && !ev.target.closest("a,button")) row.classList.toggle("open");
  });
  // "On the list" under a pick: open the day and go to that row
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest("[data-jump]");
    if (!a) return;
    var c = document.getElementById(a.getAttribute("data-jump"));
    if (!c) return;
    ev.preventDefault();
    var sec = c.closest(".agenda-day");
    if (sec) open[sec.getAttribute("data-day")] = true;
    filter();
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

  // the page's own script adds Tonight / Today / Tomorrow badges as the card's first child;
  // in a row they belong on the title line
  document.addEventListener("DOMContentLoaded", function () {
    $$(".ev > .urgency-badge").forEach(function (b) {
      var bd = $(".bd", b.parentNode);
      if (bd) bd.insertBefore(b, bd.firstChild);
    });
  });
})();
