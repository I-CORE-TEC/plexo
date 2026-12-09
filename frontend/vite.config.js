import { readFileSync } from "node:fs";
import { fileURLToPath, URL } from "node:url";

import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

import { aplicarIdentidadAlHtml, faviconGenerado, resolverImportLanding } from "./src/clientes/indexHtml.mjs";
import { resolverPerfil } from "./src/clientes/perfiles.js";

// Destino del proxy hacia Django. En local apunta a 127.0.0.1:8000; dentro de
// Docker Compose se inyecta VITE_PROXY_TARGET=http://backend:8000.
const proxyTarget = process.env.VITE_PROXY_TARGET || "http://127.0.0.1:8000";

// Perfil de cliente elegido en build con VITE_CLIENTE (ver docs/TEMAS-POR-CLIENTE.md).
// Un valor desconocido lanza al cargar la config: el build y el servidor de
// desarrollo fallan a la vista en vez de caer en otro tema.
function identidadCliente(env) {
  const perfil = resolverPerfil(env.VITE_CLIENTE);
  // VITE_NOMBRE_SISTEMA sigue siendo un override explícito del nombre del perfil.
  const nombre = env.VITE_NOMBRE_SISTEMA?.trim() || perfil.nombre;
  const favicon = perfil.favicon
    ? `data:image/svg+xml,${encodeURIComponent(readFileSync(fileURLToPath(new URL(`./${perfil.favicon}`, import.meta.url)), "utf8"))}`
    : faviconGenerado(nombre);
  return { perfil, nombre, favicon };
}

// Completa el <title>, el favicon, las fuentes y el data-tema de index.html. El
// resto de la app lee el nombre de src/lib/marca.js, con el mismo valor por
// defecto. Ver docs/NOMBRE-DEL-SISTEMA.md.
function identidadSistema(identidad) {
  return {
    name: "identidad-sistema",
    // «pre»: Vite decodifica las URL del HTML y `%FAVICON_SISTEMA%` no es válida.
    transformIndexHtml: {
      order: "pre",
      handler: (html) => aplicarIdentidadAlHtml(html, identidad),
    },
  };
}

// La landing comercial no cambia con el perfil: sus imports de identidad se
// resuelven a las variantes base. Se redirige con `this.resolve` para que el alias
// «@» siga aplicando.
function aislarLanding() {
  return {
    name: "aislar-landing",
    enforce: "pre",
    resolveId(source, importer) {
      const redirigido = resolverImportLanding(source, importer);
      return redirigido ? this.resolve(redirigido, importer, { skipSelf: true }) : null;
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [aislarLanding(), react(), tailwindcss(), identidadSistema(identidadCliente(loadEnv(mode, process.cwd(), "VITE_")))],
  // Caché de dependencias pre-empaquetadas. Se puede mover con VITE_CACHE_DIR para
  // que dos servidores que comparten node_modules (worktrees) no choquen al
  // renombrar node_modules/.vite/deps_temp_* (EPERM en Windows).
  cacheDir: process.env.VITE_CACHE_DIR || "node_modules/.vite",
  resolve: {
    // Alias «@» → src/. Lo usan los componentes nuevos (y lo requiere shadcn/ui).
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    host: true, // escucha en 0.0.0.0 para ser accesible desde fuera del contenedor.
    port: 5173,
    // En Docker sobre Windows/Mac el bind mount no propaga eventos inotify;
    // el polling hace que Vite detecte los cambios y recargue (HMR) igual.
    watch: { usePolling: true, interval: 300 },
    proxy: {
      /*
       * Rutas servidas por Django (con DEBUG=true sirve /media, /static y /admin).
       *
       * Van como expresión regular —Vite trata la clave como regex si empieza con
       * `^`— y terminan en `(/|$)` a propósito. Con las claves simples el proxy
       * hace coincidencia por PREFIJO, así que `/admin` se llevaba también
       * `/administracion`, que es una ruta del frontend: la pantalla no cargaba
       * con F5 ni por link directo, el pedido iba a Django y devolvía un 404.
       */
      "^/api(/|$)": proxyTarget,
      "^/media(/|$)": proxyTarget,
      "^/static(/|$)": proxyTarget,
      "^/admin(/|$)": proxyTarget,
    },
  },
}));
