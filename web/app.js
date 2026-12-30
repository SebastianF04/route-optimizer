const MAX_STOPS = 50; // the free map servers are shared, so keep requests small

const find = id => document.getElementById(id);
const stops = find("stops");
const status = find("status");
const go = find("go");
const stop = find("stop");

let worker;
let ready = false;
let example = "";

function startWorker() {
  ready = false;
  worker = new Worker("web/worker.js", { type: "module" });
  worker.onerror = couldNotStart;
  worker.onmessage = ({ data }) => {
    if (data.ready) {
      ready = true;
      stop.hidden = !go.disabled;
    }
    if (data.failed) couldNotStart();
    if (data.progress) say(data.progress);
    if (data.result) finish(data.result);
  };
}

function couldNotStart() {
  setWorking(false);
  say("Python could not start in this browser. Check your connection and reload the page.", true);
  go.disabled = true;
}

function say(text, isError = false) {
  status.textContent = text;
  status.classList.toggle("error", isError);
  if (text) status.scrollIntoView({ block: "nearest" });
}

function setWorking(working) {
  go.disabled = working;
  find("example").disabled = working;
  find("clear").disabled = working;
  stops.readOnly = working;
  stop.hidden = !working || !ready; // before that, stopping would only restart the download
}

// The first line is the start, so it gets an S like on the map.
function numberLines() {
  find("example").hidden = stops.value === example;
  let count = 0;
  const labels = stops.value.split("\n").map(line => {
    if (!line.trim()) return "";
    return count++ === 0 ? "S" : String(count - 1);
  });
  find("numbers").replaceChildren(...labels.map(label => {
    const badge = document.createElement("span");
    badge.textContent = label;
    if (label === "S") badge.className = "start";
    return badge;
  }));
  alignNumbers();
}

function alignNumbers() {
  find("numbers").style.transform = `translateY(${-stops.scrollTop}px)`;
}

function optimize(event) {
  event.preventDefault();
  const count = stops.value.split("\n").filter(line => line.trim()).length;
  if (count < 2) return say("Enter a start and at least one stop.", true);
  if (count > MAX_STOPS + 1) {
    return say(`This page takes up to ${MAX_STOPS} stops, because it uses free public map ` +
      "servers. For longer routes, use the command line version.", true);
  }
  setWorking(true);
  say(ready ? "Starting…" : "Starting Python. The first visit downloads about 7 MB, which can " +
    "take a minute on a slow connection…");
  // Pasted lists can have numbers or bullets, like "1. 25 4th Ave".
  const addresses = stops.value.replace(/^\s*(?:\d{1,2}[.)]|[-•*])\s+/gm, "");
  worker.postMessage({ addresses, oneWay: !find("return").checked });
}

function finish(result) {
  setWorking(false);
  if (result.error) return say(result.error, true);
  say("");
  showPlaces(result.places);
  // A new frame each time, so that the browser's back button returns to the stops.
  const frame = document.createElement("iframe");
  frame.title = "Map of the fastest route";
  frame.srcdoc = result.map;
  find("map").replaceChildren(frame);
  if (history.state !== "route") history.pushState("route", "");
  showRoute(true);
  find("back").focus();
}

// Addresses can match the wrong place, so list what was found.
function showPlaces(places) {
  const unsure = places.filter(place => !place.exact).length;
  find("places-title").textContent = unsure
    ? `Check ${unsure} ${unsure === 1 ? "address" : "addresses"}`
    : "Addresses found";
  find("places").classList.toggle("unsure", unsure > 0);
  find("places").open = false;
  find("places-list").replaceChildren(...[...places]
    .sort((a, b) => a.exact - b.exact)
    .map(place => {
      const item = document.createElement("li");
      const typed = document.createElement("strong");
      typed.textContent = place.address;
      item.append(typed, place.exact ? place.match : `Only found the street or area: ${place.match}`);
      return item;
    }));
}

function showRoute(show) {
  find("form-view").hidden = show;
  find("route-view").hidden = !show;
}

function changeStops() {
  showRoute(false);
  // Not the main button: pressing Enter twice would start the search again.
  find("form-view").focus();
}

function setStops(text) {
  stops.value = text;
  stops.scrollTop = 0;
  numberLines();
  if (!go.disabled) say(""); // keep the message if Python could not start
}

find("form").addEventListener("submit", optimize);
stops.addEventListener("input", numberLines);
stops.addEventListener("scroll", alignNumbers);
find("example").addEventListener("click", () => { setStops(example); go.focus(); });
find("clear").addEventListener("click", () => { setStops(""); stops.focus(); });
find("back").addEventListener("click", () => {
  changeStops(); // right away, so that a double click cannot go back twice and leave the page
  history.back();
});
stop.addEventListener("click", () => {
  worker.terminate();
  startWorker();
  setWorking(false);
  say("Stopped.");
});
window.addEventListener("popstate", () => {
  if (history.state === "route" && find("map").childElementCount > 0) showRoute(true);
  else changeStops();
});
// Clicking the map moves the focus into its frame.
window.addEventListener("blur", () => { find("places").open = false; });

history.replaceState(null, "");
setWorking(false); // Firefox remembers a disabled button after a reload
startWorker();
fetch("examples/brooklyn.txt").then(response => response.text()).then(text => {
  example = text.trim();
  if (!stops.value) setStops(example);
  else numberLines();
});
