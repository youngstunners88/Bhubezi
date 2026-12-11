import React, { useState } from 'react';
import { KeyRound, Copy, X, Loader2 } from 'lucide-react';
import { api, ApiError } from '../lib/api';

const card = 'bg-white w-full max-w-sm rounded-[3rem] border-4 border-black overflow-hidden flex flex-col shadow-[15px_15px_0_0_rgba(0,0,0,1)]';
const primary = 'w-full bg-black text-white py-4 rounded-[2rem] font-black uppercase italic tracking-tighter flex items-center justify-center gap-2 border-2 border-white shadow-[4px_4px_0_0_rgba(0,0,0,1)] active:translate-y-1 disabled:opacity-30';

/** The code itself, shown once. The app never stores it. */
export const CodeBox: React.FC<{ code: string }> = ({ code }) => (
  <div className="space-y-2">
    <p className="text-center font-mono text-2xl font-black tracking-widest bg-yellow-400 border-4 border-black rounded-2xl py-4" aria-label="Your recovery code">
      {code}
    </p>
    <button
      type="button"
      onClick={() => {
        navigator.clipboard.writeText(code).then(
          () => alert('Recovery code copied. Keep it somewhere safe.'),
          () => alert(code),
        );
      }}
      className="w-full bg-gray-50 border-2 border-dashed border-gray-300 py-2 rounded-2xl flex items-center justify-center gap-2 text-[10px] font-black uppercase text-gray-500"
    >
      <Copy size={14} /> COPY CODE
    </button>
  </div>
);

interface ShownProps {
  code: string;
  onDone: () => void;
}

/** After sign-up or a password reset: the fresh code, once. */
export const RecoveryCodeShown: React.FC<ShownProps> = ({ code, onDone }) => (
  <div className="fixed inset-0 z-[300] bg-black/90 flex items-center justify-center p-6" role="dialog" aria-modal="true" aria-label="Your recovery code">
    <div className={card}>
      <div className="bg-yellow-400 p-6 border-b-4 border-black flex items-center gap-3">
        <KeyRound />
        <h2 className="text-2xl font-black uppercase italic tracking-tighter">SAVE YOUR RECOVERY CODE</h2>
      </div>
      <div className="p-6 space-y-4">
        <p className="text-xs font-bold text-gray-700 leading-snug">
          If you forget your password, this code lets you set a new one. Write it down or screenshot it. You will not see it again.
        </p>
        <CodeBox code={code} />
        <button onClick={onDone} className={primary}>I SAVED IT</button>
      </div>
    </div>
  </div>
);

interface PromptProps {
  onDone: () => void;
}

/** Accounts from before recovery codes existed are asked once to make one. */
export const RecoveryCodePrompt: React.FC<PromptProps> = ({ onDone }) => {
  const [password, setPassword] = useState('');
  const [code, setCode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ recoveryCode: string }>('/api/auth/recovery-code', { method: 'POST', body: { password } });
      setCode(res.recoveryCode);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Something went wrong. Try again.');
    } finally {
      setBusy(false);
    }
  };

  if (code) return <RecoveryCodeShown code={code} onDone={onDone} />;
  return (
    <div className="fixed inset-0 z-[300] bg-black/90 flex items-center justify-center p-6" role="dialog" aria-modal="true" aria-label="Create a recovery code">
      <form onSubmit={create} className={card}>
        <div className="bg-yellow-400 p-6 border-b-4 border-black flex justify-between items-center">
          <h2 className="text-2xl font-black uppercase italic tracking-tighter">FORGOT-PASSWORD CODE</h2>
          <button type="button" onClick={onDone} aria-label="Later" className="bg-black text-white p-2 rounded-xl border-2 border-white"><X size={20} /></button>
        </div>
        <div className="p-6 space-y-4">
          <p className="text-xs font-bold text-gray-700 leading-snug">
            Bhubezi can now get you back in if you forget your password. Enter your password to create your one-time recovery code.
          </p>
          <input
            type="password" autoComplete="current-password" placeholder="PASSWORD" aria-label="Password for recovery code"
            value={password} onChange={e => setPassword(e.target.value)}
            className="w-full p-4 bg-white border-4 border-black rounded-2xl font-black text-sm outline-none"
          />
          {error && <p className="text-red-600 font-black text-xs uppercase" role="alert">{error}</p>}
          <button type="submit" disabled={!password || busy} className={primary}>
            {busy ? <Loader2 className="animate-spin" /> : 'CREATE MY CODE'}
          </button>
          <button type="button" onClick={onDone} className="w-full text-xs font-black uppercase italic underline">Later (in Account &amp; privacy)</button>
        </div>
      </form>
    </div>
  );
};
