import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";

const port = Number(process.env.MOCKINTERVIEW_DEV_PORT || 8765);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("Invalid MOCKINTERVIEW_DEV_PORT");
const backend = "http://127.0.0.1:" + port;
const host = "127.0.0.1:5173";

const stylesheet = resolve(__dirname, "../src/mockinterview/web/style.css");

export default defineConfig({
  appType: "custom",
  plugins: [
    react(),
    {
      name: "interview-shell",
      configureServer(server) {
        // The stylesheet is served by Python, so Vite does not watch it. Without this an open tab runs new code
        // with old styles.
        server.watcher.add(stylesheet);
        server.watcher.on("change", (file) => {
          if (resolve(file) !== stylesheet) return;
          const timestamp = Date.now();
          const update = { type: "css-update" as const, path: "/style.css", acceptedPath: "/style.css", timestamp };
          server.ws.send({ type: "update", updates: [update] });
        });
        server.middlewares.use(async (req, res, next) => {
          // Only forward requests from the local development UI. Python still
          // issues the owner cookie and selects the enabled voice providers.
          if (
            req.headers.host !== host ||
            (req.method === "POST" && req.headers.origin !== "http://" + host)
          ) {
            res.statusCode = 403;
            return res.end();
          }
          if (req.method !== "GET" || req.url?.split("?")[0] !== "/") return next();
          try {
            const response = await fetch(backend, { headers: { cookie: req.headers.cookie || "" } });
            if (!response.ok) throw Error("Cannot load the interview server");
            const cookie = response.headers.get("set-cookie");
            if (cookie) res.setHeader("Set-Cookie", cookie);
            const html = (await response.text()).replace(
              'defer src="/app.js"',
              'type="module" src="/src/main.tsx"',
            );
            res.setHeader("Content-Type", "text/html; charset=utf-8");
            res.setHeader("Cache-Control", "no-store");
            res.end(await server.transformIndexHtml("/", html));
          } catch (error) {
            next(error);
          }
        });
      },
    },
  ],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    cors: false,
    proxy: {
      "^/(start|current|answer|voice|analyze|report|delete|capture\\.js|style\\.css|icons\\.svg|mark\\.svg|inter\\.woff2)(\\?.*)?$":
        {
          target: backend,
          changeOrigin: true,
          rewrite: (path) => path.split("?")[0], // Python serves exact paths; a refreshed stylesheet has ?t=
          headers: { Origin: backend },
        },
    },
  },
  build: {
    outDir: "../src/mockinterview/web",
    emptyOutDir: false,
    lib: { entry: "src/main.tsx", name: "InterviewStudio", formats: ["iife"], fileName: () => "app.js" },
  },
  define: { "process.env.NODE_ENV": JSON.stringify(process.env.NODE_ENV || "production") },
});
