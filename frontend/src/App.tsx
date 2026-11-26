import { useState } from "react";
import type { Role } from "./api/types";
import Login from "./views/Login";
import Chat from "./views/Chat";

export interface Session {
  token: string;
  role: Role;
  username: string;
}

export default function App() {
  // The token lives in memory only: a page refresh returns to the login view by design.
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function handleExpired() {
    setSession(null);
    setNotice("Session expirée, reconnectez-vous.");
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <strong>Atlas Nova Services</strong>
          <span className="muted"> · Assistant documentaire interne</span>
        </div>
        {session && (
          <div className="session">
            <span className={`badge role-${session.role}`}>{session.role}</span>
            <span className="muted">{session.username}</span>
            <button className="link" onClick={() => setSession(null)}>
              Se déconnecter
            </button>
          </div>
        )}
      </header>
      <main>
        {session ? (
          <Chat session={session} onExpired={handleExpired} />
        ) : (
          <Login
            notice={notice}
            onLogin={(s) => {
              setNotice(null);
              setSession(s);
            }}
          />
        )}
      </main>
    </div>
  );
}
