import test from "node:test";
import assert from "node:assert/strict";

import { PERFILES } from "./perfiles.js";
import { aplicarIdentidadAlHtml, faviconGenerado, resolverImportLanding } from "./indexHtml.mjs";

const HTML = `<html lang="es"><head>%FUENTES_TEMA%<link rel="icon" href="%FAVICON_SISTEMA%" /><title>%NOMBRE_SISTEMA%</title></head></html>`;
const INTER = PERFILES.plexo.fuentes[0];
const PLEX = PERFILES.ostel.fuentes[0];

const enlaces = (html) => html.match(/<link [^>]*rel="stylesheet"[^>]*>/g) ?? [];

test("build base: sin data-tema y una sola hoja de fuentes", () => {
  const out = aplicarIdentidadAlHtml(HTML, { perfil: PERFILES.plexo, nombre: "PLEXO", favicon: "data:x" });
  assert.ok(out.includes('<html lang="es">'));
  assert.ok(!out.includes("data-tema"));
  assert.equal(enlaces(out).length, 1);
  assert.ok(enlaces(out)[0].includes(`href="${INTER}"`));
  assert.ok(out.includes("<title>PLEXO</title>"));
  assert.ok(out.includes('href="data:x"'));
  assert.ok(!out.includes("%"));
});

test("build con tema: data-tema y fuentes base primero", () => {
  const out = aplicarIdentidadAlHtml(HTML, { perfil: PERFILES.ostel, nombre: "OSTEL", favicon: "data:y" });
  assert.ok(out.includes('<html lang="es" data-tema="ostel">'));
  const l = enlaces(out);
  assert.equal(l.length, 2);
  assert.ok(l[0].includes(INTER));
  assert.ok(l[1].includes(PLEX));
  assert.ok(out.includes("<title>OSTEL</title>"));
});

test("escapa el nombre", () => {
  const out = aplicarIdentidadAlHtml(HTML, { perfil: PERFILES.plexo, nombre: `A<b>&"'`, favicon: "d" });
  assert.ok(out.includes("<title>A&#60;b&#62;&#38;&#34;&#39;</title>"));
});

test("faviconGenerado usa la inicial escapada", () => {
  const uri = faviconGenerado("<x");
  assert.ok(uri.startsWith("data:image/svg+xml,"));
  assert.ok(decodeURIComponent(uri).includes("&#60;</text>"));
  assert.ok(decodeURIComponent(uri).includes("#079B9D"));
});

test("resolverImportLanding fija la landing a las variantes base", () => {
  for (const imp of ["/a/frontend/src/pages/Presentacion.jsx", "C:\\a\\frontend\\src\\pages\\Presentacion.jsx"]) {
    assert.equal(resolverImportLanding("@/lib/marca", imp), "@/lib/marcaBase");
    assert.equal(resolverImportLanding("@/components/Logo", imp), "@/components/LogoBase");
    assert.equal(resolverImportLanding("@/components/ui", imp), null);
  }
  // El alias «@» de Vite corre antes que los plugins: el import llega ya resuelto.
  const imp = "/app/src/pages/Presentacion.jsx";
  assert.equal(resolverImportLanding("/app/src/lib/marca", imp), "@/lib/marcaBase");
  assert.equal(resolverImportLanding("C:/a/frontend/src/components/Logo", imp), "@/components/LogoBase");
  assert.equal(resolverImportLanding("C:\\a\\frontend\\src\\lib\\marca.js", imp), "@/lib/marcaBase");
  assert.equal(resolverImportLanding("/app/src/lib/marcaBase", imp), null);
  assert.equal(resolverImportLanding("/app/src/components/LogoBase", imp), null);
  assert.equal(resolverImportLanding("@/lib/marca", "/a/src/pages/Login.jsx"), null);
  assert.equal(resolverImportLanding("@/lib/marca", undefined), null);
});
