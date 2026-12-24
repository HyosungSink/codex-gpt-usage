import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
let starting;
let startingPort;
let stopping = Promise.resolve();

function parsePortOption(raw, fallback = 3499) {
  if (typeof raw === "boolean" || raw === null || raw === undefined || raw === "") return fallback;
  const value = Number(raw);
  return Number.isInteger(value) && value > 0 && value < 65536 ? value : fallback;
}

const plugin = {
  id: "codex-gpt-usage",
  server: async (_input, options) => {
    const port = parsePortOption(options?.port, 3499);
    // If Magpie asks for a different configured port while running, gracefully recycle the old instance
    if (starting && startingPort !== undefined && startingPort !== port) {
      const prev = starting;
      starting = undefined;
      startingPort = undefined;
      stopping = stopping
        .catch(() => {})
        .then(() => prev.then((s) => s?.stop?.()).catch(() => {}));
    }
    if (!starting) {
      startingPort = port;
      const current = stopping
        .catch(() => {})
        .then(() => import(pathToFileURL(path.join(here, "service.mjs")).href))
        .then((module) => module.startServer({ port }))
        .then((srv) => {
          const clearIfCurrent = () => {
            if (starting === current) {
              starting = undefined;
              startingPort = undefined;
            }
          };
          if (srv?.server && typeof srv.server.once === "function") {
            srv.server.once("close", clearIfCurrent);
          }
          if (srv && typeof srv.stop === "function") {
            const origStop = srv.stop;
            let stopOnce = null;
            srv.stop = () => {
              if (stopOnce) return stopOnce;
              const isCurrent = starting === current;
              const wasListening = Boolean(srv?.server?.listening);
              // Clear `starting` synchronously before awaiting `origStop()` so concurrent
              // `plugin.server()` calls queue behind `stopping` and return a fresh server.
              if (isCurrent) {
                starting = undefined;
                startingPort = undefined;
              }
              const p = Promise.resolve()
                .then(() => origStop())
                .finally(clearIfCurrent);
              stopOnce = p;
              if (isCurrent || wasListening) {
                stopping = stopping.catch(() => {}).then(() => p.catch(() => {}));
              }
              return p;
            };
          }
          return srv;
        })
        .catch((error) => {
          if (starting === current) {
            starting = undefined;
            startingPort = undefined;
          }
          throw error;
        });
      starting = current;
    }
    return starting;
  },
};

export default plugin;
