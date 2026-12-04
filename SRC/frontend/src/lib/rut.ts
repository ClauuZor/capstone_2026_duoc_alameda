/** "123456785" → "12.345.678-5" si el dígito verificador es correcto; si no, null (igual que el backend). */
export function normalizarRut(rut: string): string | null {
  const limpio = rut.replace(/[^0-9kK]/g, "").toUpperCase();
  if (limpio.length < 2) return null;
  const cuerpo = limpio.slice(0, -1);
  const dv = limpio.slice(-1);
  if (!/^\d+$/.test(cuerpo)) return null;
  let suma = 0;
  let factor = 2;
  for (const d of [...cuerpo].reverse()) {
    suma += Number(d) * factor;
    factor = factor === 7 ? 2 : factor + 1;
  }
  const esperado = 11 - (suma % 11);
  const dvCalculado = esperado === 11 ? "0" : esperado === 10 ? "K" : String(esperado);
  if (dv !== dvCalculado) return null;
  const conPuntos = String(Number(cuerpo)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${conPuntos}-${dv}`;
}
