import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { config } from "../config";
import { ApiError } from "../api/errors";
import { useAuth } from "../auth/AuthContext";
import imagenLogin from "../assets/login2.jpg";
import { Campo, Entrada } from "../components/Controles";
import { Logo } from "../components/Logo";
import { useTitulo } from "../hooks/useTitulo";

function Ojo({ tachado }: { tachado: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="2.8" />
      {tachado && <path d="M4 4l16 16" />}
    </svg>
  );
}

export function LoginPage() {
  const { estado, iniciarSesion, motivoSalida } = useAuth();
  const navegar = useNavigate();
  const ubicacion = useLocation();
  const destino = (ubicacion.state as { desde?: string } | null)?.desde ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [verPassword, setVerPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  useTitulo("Iniciar sesión");

  if (estado === "autenticado") return <Navigate to={destino} replace />;

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || !password) {
      setError("Ingresa tu correo y tu contraseña.");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      await iniciarSesion(email, password);
      navegar(destino, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo iniciar sesión. Intenta de nuevo.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <main className="grid min-h-screen bg-fondo lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)]">
      {/* Portada, solo en pantallas anchas. La imagen ya incluye el logo y los beneficios (el texto
          alternativo los repite para lectores de pantalla). Su contenido está alineado a la izquierda,
          por eso se ancla a ese lado y el recorte cae a la derecha. */}
      <aside className="relative hidden overflow-hidden bg-[#16213a] lg:block">
        <img
          src={imagenLogin}
          alt="Cotiza+, gestión inteligente de cotizaciones: integra tus documentos con Google Drive, gestiona cotizaciones en segundos y revisa métricas por período, material, comuna y vendedor."
          className="absolute inset-0 h-full w-full object-cover object-left"
        />
      </aside>

      <section className="flex min-h-screen flex-col px-6 py-8 sm:px-12">
        <div className="m-auto w-full max-w-sm">
          <Logo className="-ml-1 h-11" />
          <h1 className="mt-10 text-2xl font-bold tracking-tight [font-stretch:110%]">Inicia sesión</h1>
          <p className="mt-1.5 text-texto-suave">Consulta las cotizaciones del taller y sus métricas.</p>

          {motivoSalida === "sesion-expirada" && !error && (
            <p role="status" className="mt-6 rounded-md bg-alerta-tenue px-4 py-3 text-sm text-alerta">
              Tu sesión expiró. Inicia sesión nuevamente.
            </p>
          )}

          <form onSubmit={enviar} noValidate className="mt-8 space-y-5">
            <Campo etiqueta="Correo" id="email">
              <Entrada
                id="email"
                type="email"
                autoComplete="username"
                placeholder="nombre@empresa.cl"
                className="h-11"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Campo>
            <Campo etiqueta="Contraseña" id="password">
              <div className="relative">
                <Entrada
                  id="password"
                  type={verPassword ? "text" : "password"}
                  autoComplete="current-password"
                  className="h-11 pr-11"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  onClick={() => setVerPassword((v) => !v)}
                  aria-label={verPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
                  aria-pressed={verPassword}
                  className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-md text-texto-suave hover:text-texto focus-visible:outline-2 focus-visible:outline-vidrio"
                >
                  <Ojo tachado={verPassword} />
                </button>
              </div>
            </Campo>
            {error && (
              <p role="alert" className="rounded-md bg-error-tenue px-3 py-2 text-sm font-medium text-error">
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={enviando}
              className="h-11 w-full rounded-md bg-vidrio px-4 font-semibold text-white shadow-sm transition-colors hover:bg-vidrio-fuerte disabled:opacity-60 dark:text-fondo"
            >
              {enviando ? "Iniciando sesión…" : "Iniciar sesión"}
            </button>
          </form>

          {config.apiMode === "mock" && (
            <p className="mt-6 rounded-md border border-borde bg-superficie px-4 py-3 text-sm text-texto-suave">
              Modo demostración con datos simulados. Usa <span className="font-medium text-texto">demo@cotiza.test</span> y la contraseña{" "}
              <span className="font-medium text-texto">demo1234</span>.
            </p>
          )}
        </div>

        <p className="mt-10 text-center text-xs text-texto-suave">Proyecto APT · Ingeniería en Informática · Duoc UC</p>
      </section>
    </main>
  );
}
