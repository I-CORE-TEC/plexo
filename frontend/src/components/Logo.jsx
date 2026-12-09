import { NOMBRE_SISTEMA, PERFIL } from "@/lib/marca";
import { identidadDe } from "@/clientes/identidad";

// Verde oscuro del paquete de marca de Plexo.
const VERDE_PLEXO = "#079B9D";

/**
 * Arma los componentes de marca para un perfil.
 *  - `nombre`: nombre visible del sistema (aria-label de la marca cuadrada).
 *  - `nombreLogo`: texto del logotipo, fijo por perfil (no sigue a `VITE_NOMBRE_SISTEMA`).
 *  - `identidad`: assets del perfil (ver `clientes/identidad.js`).
 * `LogoBase.jsx` lo usa con Plexo para la landing comercial.
 */
export function crearLogos({ nombre, nombreLogo, identidad }) {
  const { logoClaro, logoOscuro, isotipoClaro, isotipoOscuro } = identidad;

  /**
   * Marca para espacios chicos (menú colapsado). Con isotipo en el perfil se usa
   * el isotipo; si no (Plexo, cuyo paquete no trae isotipo) se usa la inicial
   * sobre el verde del logotipo.
   */
  function LogoMark({ size = 40 }) {
    if (isotipoClaro) {
      const estilo = { width: size, height: size };
      return (
        <span role="img" aria-label={nombre} className="inline-flex flex-none">
          <img src={isotipoClaro} alt="" className="dark:hidden" style={estilo} />
          <img src={isotipoOscuro ?? isotipoClaro} alt="" className="hidden dark:block" style={estilo} />
        </span>
      );
    }
    return (
      <span
        role="img"
        aria-label={nombre}
        className="inline-flex flex-none items-center justify-center rounded-md font-bold tracking-tight text-white"
        style={{ width: size, height: size, fontSize: size * 0.5, background: VERDE_PLEXO }}
      >
        {nombre.charAt(0)}
      </span>
    );
  }

  /**
   * Logotipo del perfil. Es fijo: no sigue a `VITE_NOMBRE_SISTEMA`. `size` es la
   * altura en píxeles; `light` fuerza la versión para fondos oscuros. Sin
   * `light`, esa versión aparece sola en tema oscuro.
   */
  function LogoFull({ size = 44, light = false }) {
    const estilo = { height: size, width: "auto" };
    if (light) return <img src={logoOscuro} alt={nombreLogo} className="inline-block flex-none" style={estilo} />;
    return (
      <span role="img" aria-label={nombreLogo} className="inline-flex flex-none">
        <img src={logoClaro} alt="" className="dark:hidden" style={estilo} />
        <img src={logoOscuro} alt="" className="hidden dark:block" style={estilo} />
      </span>
    );
  }

  function Logo(props) {
    return <LogoMark {...props} />;
  }

  return { LogoMark, LogoFull, Logo };
}

// Instancias del perfil activo (`VITE_CLIENTE`).
export const { LogoMark, LogoFull, Logo } = crearLogos({
  nombre: NOMBRE_SISTEMA,
  nombreLogo: PERFIL.nombre,
  identidad: identidadDe(PERFIL.id),
});
