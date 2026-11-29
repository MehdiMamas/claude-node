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

function group(n) {
  var sec = document.createElement("section"); sec.className = "group";
  var h = document.createElement("h2");
  var t = document.createElement("span"); t.textContent = n.node; t.title = n.url;
  var p = document.createElement("span"); p.className = "pill" + (n.ok ? "" : " off");
  p.textContent = n.ok ? "online" : "unreachable";
  h.append(t, p);
  var ul = document.createElement("ul"); ul.append.apply(ul, n.sessions.map(row));
  sec.append(h, ul);
  return sec;
}

function render() {
  var off = !data || Date.now() - last > 30000;
  $("off").classList.toggle("on", off);
  var c = $("conn"); c.textContent = off ? "offline" : "online"; c.className = "pill" + (off ? " off" : "");
  if (!data) return;
  var me = data.nodes[0];
  $("node").textContent = me.node;
  $("upd").textContent = "updated " + ago(last / 1000) + " ago";
  $("src").textContent = me.agents ? "" : "hooks only";
  var all = [].concat.apply([], data.nodes.map(function (x) { return x.sessions; }));
  var n = all.filter(function (r) { return r.state === "waiting"; }).length;
  document.title = (n ? "(" + n + ") " : "") + "Needs you";
  var l = $("list"); l.replaceChildren.apply(l, data.nodes.map(group));
  $("empty").hidden = all.length > 0;
}

function got(j) { data = j; last = Date.now(); render(); }
function load() { fetch("/api/nodes").then(function (r) { return r.json(); }).then(got).catch(render); }

load();
var es = new EventSource("/events");
es.onmessage = function (e) { got(JSON.parse(e.data)); };
es.onerror = function () { render(); };
setInterval(render, 5000);
