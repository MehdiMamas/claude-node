"use strict";
var $ = function (id) { return document.getElementById(id); };
var last = 0, data = null;

function ago(t) {
  var s = Math.max(0, Math.round(Date.now() / 1000 - t));
  if (s < 60) return s + " s";
  if (s < 3600) return Math.round(s / 60) + " min";
  return Math.round(s / 3600) + " h";
}

function row(r) {
  var li = document.createElement("li");
  li.className = "row " + r.state;
  var top = document.createElement("div"); top.className = "top";
  var b = document.createElement("b"); b.textContent = r.name; b.title = r.cwd;
  var p = document.createElement("span"); p.className = "pill " + r.state;
  p.textContent = r.state[0].toUpperCase() + r.state.slice(1);
  top.append(b, p);
  var d = document.createElement("div"); d.className = "detail"; d.textContent = r.detail || "";
  var s = document.createElement("div"); s.className = "since"; s.textContent = r.state + " " + ago(r.since);
  var a = document.createElement("a"); a.className = "go"; a.href = "https://claude.ai/code";
  a.rel = "noopener"; a.textContent = r.state === "waiting" ? "Answer on claude.ai/code" : "Open claude.ai/code";
  li.append(top);
  if (r.detail) li.append(d);
  li.append(s, a);
  return li;
}

function render() {
  var off = !data || Date.now() - last > 30000;
  $("off").classList.toggle("on", off);
  var c = $("conn"); c.textContent = off ? "offline" : "online"; c.className = "pill" + (off ? " off" : "");
  if (!data) return;
  $("node").textContent = data.node;
  $("upd").textContent = "updated " + ago(last / 1000) + " ago";
  $("src").textContent = data.agents ? "" : "hooks only";
  var n = data.sessions.filter(function (r) { return r.state === "waiting"; }).length;
  document.title = (n ? "(" + n + ") " : "") + "Needs you";
  var ul = $("list"); ul.replaceChildren.apply(ul, data.sessions.map(row));
  $("empty").hidden = data.sessions.length > 0;
}

function got(j) { data = j; last = Date.now(); render(); }
function load() { fetch("/api/sessions").then(function (r) { return r.json(); }).then(got).catch(render); }

load();
var es = new EventSource("/events");
es.onmessage = function (e) { got(JSON.parse(e.data)); };
es.onerror = function () { render(); };
setInterval(render, 5000);
