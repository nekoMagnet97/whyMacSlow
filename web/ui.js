"use strict";

const $ = (id) => document.getElementById(id);
const set = (id, text) => { $(id).textContent = text; };
const question = $("question");
const session = document.querySelector('meta[name="session"]').content;
const gib = (value) => value == null ? "Unavailable" : `${(value / 1024 ** 3).toFixed(1)} GiB`;
const percent = (value) => value == null ? "Unavailable" : `${value}%`;
const gptEnabled = document.querySelector('meta[name="gpt-enabled"]').content === "true";
set("gpt-notice", gptEnabled
  ? "For GPT analysis, this app sends scan metrics, process names, and chat to OpenAI."
  : "GPT is off. Add your API key to local_secrets.py and restart the app.");
let current;
let scanning = false;
let asking = false;

function rate(value) {
  if (value >= 1024 ** 2) return `${(value / 1024 ** 2).toFixed(1)} MiB/s`;
  if (value >= 1024) return `${(value / 1024).toFixed(1)} KiB/s`;
  return `${value} B/s`;
}

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Session": session },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "The local app could not complete the request.");
  return result;
}

function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value != null) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function table(id, headers, rows, empty) {
  const target = $(id);
  target.replaceChildren();
  if (!rows.length) {
    target.append(node("p", empty, "muted fine"));
    return;
  }
  const wrapper = node("div", null, "table-wrap");
  const table = node("table");
  const header = table.createTHead().insertRow();
  for (const label of headers) {
    const column = node("th", label);
    column.scope = "col";
    header.append(column);
  }
  const body = table.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value;
  }
  wrapper.append(table);
  target.append(wrapper);
}

function showSnapshot(snapshot) {
  const { memory, disk, network, events, processes, browsers, timestamp, sampleSeconds } = snapshot;
  set("sample-label", `${new Date(timestamp).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} · ${sampleSeconds}s process sample`);
  set("cpu", percent(snapshot.cpu));
  set("ram", gib(memory.active));
  set("ram-note", memory.total == null ? "Active, wired and compressed" : `Of ${gib(memory.total)} total · estimated`);
  set("disk", gib(disk.free));
  set("disk-note", `Of ${gib(disk.total)} on the startup volume`);
  const traffic = network.reduce((total, link) => total + link.rx + link.tx, 0);
  set("net", network.length ? rate(traffic) : "Unavailable");
  set("net-note", "Combined download and upload");

  table("processes", ["Process", "PID", "CPU", "RSS"], processes.map((row) => [
    row.name, row.pid, percent(row.cpu), `${Math.round(row.rss / 1024 ** 2)} MiB`,
  ]), "Process data is unavailable.");
  table("browsers", ["Browser", "Processes", "RSS"], browsers.map((row) => [
    row.name, row.count, gib(row.rss),
  ]), snapshot.processCount == null ? "Browser process data is unavailable." : "No supported browser processes were detected.");
  table("activity", ["Measurement", "Rate"], [
    ["Startup disk throughput", disk.mbps == null ? "Unavailable" : `${disk.mbps} MB/s`],
    ...network.flatMap((link) => [[`${link.interface} download`, rate(link.rx)], [`${link.interface} upload`, rate(link.tx)]]),
    ...(network.length ? [] : [["Wi-Fi / Ethernet traffic", "Unavailable"]]),
  ]);
  const eventRows = events ? Object.entries(events.counts) : [];
  table("events", ["Event match", "Count"], eventRows, "Recent system events are unavailable.");
  if (events?.recent.length) {
    const list = node("ul", null, "fine");
    for (const event of events.recent) list.append(node("li", `${event.time} · ${event.category}`));
    $("events").append(list);
  }
  $("evidence").hidden = false;
}

function controls() {
  $("scan").disabled = scanning || asking;
  for (const id of ["question", "send", "suggestion"]) $(id).disabled = !current || scanning || asking;
}

async function scan() {
  if (scanning || asking) return;
  scanning = true;
  controls();
  set("status", "Sampling this Mac…");
  try {
    const result = await post("/scan", {});
    current = result.id;
    showSnapshot(result.snapshot);
    $("messages").replaceChildren();
    question.value = "";
    $("chat-empty").hidden = true;
    set("chat-status", "");
    $("confidence").hidden = true;
    $("source").hidden = true;
    $("findings").replaceChildren();
    $("diagnosis-empty").hidden = false;
    set("diagnosis-empty", "Interpreting this snapshot…");
    set("status", "Measurements collected. Preparing the diagnosis…");
    const summary = await post("/ask", { id: current });
    $("diagnosis-empty").hidden = true;
    $("findings").replaceChildren(...summary.findings.map((text) => node("p", text)));
    $("confidence").hidden = summary.confidence == null;
    set("confidence", `Confidence ${summary.confidence}%`);
    $("confidence").title = "Subjective model estimate";
    set("source", summary.source === "OpenAI GPT"
      ? "OpenAI GPT · Confidence is a model estimate"
      : `Measured summary · ${summary.gptError}`);
    $("source").hidden = false;
    set("status", "Scan complete.");
  } catch (error) {
    set("status", error.message);
    if ($("diagnosis-empty").textContent === "Interpreting this snapshot…" && !$("diagnosis-empty").hidden) {
      set("diagnosis-empty", "Couldn’t prepare the diagnosis. Try another scan.");
    }
  } finally {
    scanning = false;
    controls();
  }
}

function addMessage(text, speaker, isUser = false) {
  const message = node("div", null, isUser ? "message user" : "message");
  message.append(node("small", speaker), document.createTextNode(text));
  $("messages").append(message);
  $("messages").scrollTop = $("messages").scrollHeight;
}

async function ask(text) {
  text = text.trim();
  if (!current || scanning || asking || !text) return;
  asking = true;
  controls();
  question.value = "";
  addMessage(text, "You", true);
  set("chat-status", "Checking this scan…");
  try {
    const result = await post("/ask", { id: current, question: text });
    addMessage(result.answer, result.source);
    set("chat-status", result.gptError || "");
  } catch (error) {
    question.value = text;
    set("chat-status", error.message);
  } finally {
    asking = false;
    controls();
    question.focus();
  }
}

$("scan").addEventListener("click", scan);
$("suggestion").addEventListener("click", () => ask("What should I kill?"));
$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  ask(question.value);
});
