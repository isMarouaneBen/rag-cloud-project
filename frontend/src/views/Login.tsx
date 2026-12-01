import { useState, type FormEvent } from "react";
import { ApiError, login } from "../api/client";
import type { Role } from "../api/types";
import type { Session } from "../App";

const DEMO_ACCOUNTS: { username: Role; label: string }[] = [
  { username: "it", label: "IT — périmètres public + IT" },
  { username: "rh", label: "RH — périmètres public + RH" },
  { username: "admin", label: "Admin — tous les périmètres" },
];

interface Props {
  notice: string | null;
  onLogin: (session: Session) => void;
}

export default function Login({ notice, onLogin }: Props) {
  const [username, setUsername] = useState<string>("it");
  const [password, setPassword] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const token = await login(username.trim(), password);
      onLogin({ token: token.access_token, role: token.role, username: token.username });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Connexion impossible.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card login">
      <h1>Connexion</h1>
      <p className="muted">
        Comptes de démonstration. Le rôle est porté par le jeton et vérifié côté serveur :
        il détermine les documents accessibles.
      </p>
      {notice && <p className="notice">{notice}</p>}
      <form onSubmit={submit}>
        <fieldset className="accounts">
          {DEMO_ACCOUNTS.map((account) => (
            <label key={account.username} className={username === account.username ? "selected" : ""}>
              <input
                type="radio"
                name="account"
                value={account.username}
                checked={username === account.username}
                onChange={() => setUsername(account.username)}
              />
              <span className={`badge role-${account.username}`}>{account.username}</span>
              <span>{account.label}</span>
            </label>
          ))}
        </fieldset>
        <label className="field">
          Mot de passe
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button type="submit" disabled={busy || !password}>
          {busy ? "Connexion…" : "Se connecter"}
        </button>
      </form>
    </section>
  );
}
