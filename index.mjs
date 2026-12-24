import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
let starting;
let stopping = Promise.resolve();

const plugin = {
  id: "codex-gpt-usage",
  server: async (_input, options) => {
    if (!starting) {
      const value = Number(options?.port);
      const port = Number.isInteger(value) && value > 0 && value < 65536 ? value : 3499;
      const current = stopping
        .catch(() => {})
        .then(() => import(pathToFileURL(path.join(here, "service.mjs")).href))
        .then((module) => module.startServer({ port }))
        .then((srv) => {
          const clearIfCurrent = () => {
            if (starting === current) starting = undefined;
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
              if (isCurrent) starting = undefined;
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
          if (starting === current) starting = undefined;
          throw error;
        });
      starting = current;
    }
    return starting;
  },
};

export default plugin;
