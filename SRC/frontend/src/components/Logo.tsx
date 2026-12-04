import logo from "../assets/logo.png";

/**
 * Logo de Cotiza+. El original tiene letras oscuras: en modo oscuro se invierten
 * los colores y se rota el tono 180° para que el morado del "+" se mantenga.
 */
export function Logo({ className = "" }: { className?: string }) {
  return <img src={logo} alt="Cotiza+" width={480} height={160} className={`w-auto dark:[filter:invert(1)_hue-rotate(180deg)] ${className}`} />;
}
