import { useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { safeNext, useAuth } from "../auth/AuthContext";
import {
  Card,
  ErrorState,
  Notice,
  PageHeader,
  buttonClass,
  inputClass,
  labelClass,
} from "../components/ui";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export const MIN_PASSWORD = 12;

/** Field-level messages from an API validation error (e.g. weak_password details). */
function apiFieldErrors(error: unknown): string[] {
  if (!(error instanceof ApiError) || !Array.isArray(error.details)) return [];
  return (error.details as { msg?: string }[]).map((d) => d.msg ?? "").filter(Boolean);
}

function FormError({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError && [401, 409, 422, 429].includes(error.status)) {
    const details = apiFieldErrors(error);
    return (
      <div
        role="alert"
        className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900"
      >
        <p className="font-medium">{error.message}</p>
        {details.length > 0 && error.code !== "validation_error" && (
          <ul className="mt-1 list-disc pl-5">
            {details.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        )}
      </div>
    );
  }
  return <ErrorState error={error} />;
}

export function LoginPage() {
  const { login, status, expired } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (status === "authenticated") return <Navigate to={next} replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(email.trim(), password);
      navigate(next, { replace: true });
    } catch (err) {
      setError(err);
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader title="Log in" crumbs={[{ label: "Home", to: "/" }, { label: "Log in" }]} />
      <Card>
        {expired && (
          <div className="mb-4">
            <Notice tone="warning">Your session has ended. Please log in again.</Notice>
          </div>
        )}
        {params.get("next") && !expired && (
          <p className="mb-4 text-sm text-slate-600">Log in to continue.</p>
        )}
        <form onSubmit={submit} className="space-y-4" noValidate>
          <div>
            <label htmlFor="login-email" className={labelClass}>
              Email
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              className={inputClass}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="login-password" className={labelClass}>
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              className={inputClass}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <FormError error={error} />
          <button
            type="submit"
            className={`${buttonClass} w-full`}
            disabled={busy || !email || !password}
          >
            {busy ? "Logging in…" : "Log in"}
          </button>
        </form>
        <p className="mt-4 text-sm text-slate-600">
          No account?{" "}
          <Link
            className="font-medium text-pitch-800 underline"
            to={`/register${params.get("next") ? `?next=${encodeURIComponent(next)}` : ""}`}
          >
            Create one
          </Link>
        </p>
      </Card>
    </div>
  );
}

export function registerProblems(email: string, password: string, confirm: string): string[] {
  const problems: string[] = [];
  if (!EMAIL.test(email.trim())) problems.push("Enter a valid email address.");
  if (password.length < MIN_PASSWORD) problems.push(`Use at least ${MIN_PASSWORD} characters.`);
  if (password && password.trim() !== password)
    problems.push("Do not start or end the password with spaces.");
  if (confirm !== password) problems.push("The passwords do not match.");
  return problems;
}

export function RegisterPage() {
  const { register, status } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [touched, setTouched] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (status === "authenticated") return <Navigate to={next} replace />;
  const problems = registerProblems(email, password, confirm);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    setError(null);
    if (problems.length) return;
    setBusy(true);
    try {
      await register(email.trim(), password, name.trim() || undefined);
      navigate(next, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader
        title="Create an account"
        subtitle="Save favourite players and comparisons."
        crumbs={[{ label: "Home", to: "/" }, { label: "Register" }]}
      />
      <Card>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <div>
            <label htmlFor="reg-email" className={labelClass}>
              Email
            </label>
            <input
              id="reg-email"
              type="email"
              autoComplete="email"
              className={inputClass}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="reg-name" className={labelClass}>
              Display name (optional)
            </label>
            <input
              id="reg-name"
              autoComplete="nickname"
              maxLength={80}
              className={inputClass}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="reg-password" className={labelClass}>
              Password
            </label>
            <input
              id="reg-password"
              type="password"
              autoComplete="new-password"
              className={inputClass}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby="reg-password-hint"
            />
            <p id="reg-password-hint" className="mt-1 text-xs text-slate-600">
              At least {MIN_PASSWORD} characters; avoid common passwords and your email name.
            </p>
          </div>
          <div>
            <label htmlFor="reg-confirm" className={labelClass}>
              Confirm password
            </label>
            <input
              id="reg-confirm"
              type="password"
              autoComplete="new-password"
              className={inputClass}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </div>
          {touched && problems.length > 0 && (
            <ul
              role="alert"
              className="list-disc rounded-lg border border-red-200 bg-red-50 py-2 pl-8 pr-3 text-sm text-red-900"
            >
              {problems.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          )}
          <FormError error={error} />
          <button type="submit" className={`${buttonClass} w-full`} disabled={busy}>
            {busy ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className="mt-4 text-sm text-slate-600">
          Already registered?{" "}
          <Link className="font-medium text-pitch-800 underline" to="/login">
            Log in
          </Link>
        </p>
      </Card>
    </div>
  );
}
