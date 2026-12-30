// Runs the Python program in the background, so that the page never freezes.
import { loadPyodide } from "https://unpkg.com/pyodide@314.0.8/pyodide.mjs";

const PACKAGE_FILES = [
  "__init__.py", "cli.py", "errors.py", "formatting.py", "geocode.py", "map_template.html",
  "route_map.py", "solver.py", "stops.py", "travel.py", "web.py",
];

async function download(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`could not download ${path}`);
  return response.text();
}

async function start() {
  const [python, program, example, ...files] = await Promise.all([
    loadPyodide(),
    download("run.py"),
    download("example.json"),
    ...PACKAGE_FILES.map(name => download(`../src/route_optimizer/${name}`)),
  ]);
  python.FS.mkdir("route_optimizer");
  PACKAGE_FILES.forEach((name, i) => python.FS.writeFile(`route_optimizer/${name}`, files[i]));
  python.runPython(program);
  python.globals.set("report", text => postMessage({ progress: text }));
  python.globals.get("load_example")(example);
  return python.globals.get("optimize");
}

const started = start();
started.then(() => postMessage({ ready: true }), () => postMessage({ failed: true }));

onmessage = async ({ data }) => {
  const optimize = await started;
  try {
    postMessage({ result: JSON.parse(optimize(data.addresses, data.oneWay)) });
  } catch (error) {
    console.error(error);
    postMessage({ result: { error: "Something went wrong. Reload the page and try again." } });
  }
};
