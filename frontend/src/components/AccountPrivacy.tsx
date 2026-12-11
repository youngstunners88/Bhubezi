import React, { useState } from 'react';
import { X, Loader2, Trash2, KeyRound } from 'lucide-react';
import { api, ApiError } from '../lib/api';
import PrivacyNotice from './PrivacyNotice';
import { CodeBox } from './RecoveryCode';

interface Props {
  onClose: () => void;
  /** The account is gone: sign out and say so. */
  onDeleted: (message: string) => void;
}

const field = 'w-full p-4 bg-white border-4 border-black rounded-2xl font-black text-sm outline-none';
const messageOf = (err: unknown) => (err instanceof ApiError ? err.message : 'Something went wrong. Try again.');

/**
 * Account & privacy: the POPIA notice, the recovery code and Delete my account.
 * It opens from the points record, so none of the protected screens change.
 */
const AccountPrivacy: React.FC<Props> = ({ onClose, onDeleted }) => {
  const [codePassword, setCodePassword] = useState('');
  const [code, setCode] = useState<string | null>(null);
  const [deletePassword, setDeletePassword] = useState('');
  const [confirmText, setConfirmText] = useState('');
  const [busy, setBusy] = useState<'code' | 'delete' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const newCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('code');
    setError(null);
    try {
      const res = await api<{ recoveryCode: string }>('/api/auth/recovery-code', { method: 'POST', body: { password: codePassword } });
      setCode(res.recoveryCode);
      setCodePassword('');
    } catch (err) {
      setError(messageOf(err));
    } finally {
      setBusy(null);
    }
  };

  const deleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (confirmText !== 'DELETE') return;
    setBusy('delete');
    setError(null);
    try {
      const res = await api<{ message: string }>('/api/auth/me', { method: 'DELETE', body: { password: deletePassword } });
      onDeleted(res.message);
    } catch (err) {
      setError(messageOf(err));
      setBusy(null);
    }
  };

  return (
    <div className="fixed inset-0 z-[250] bg-black/90 backdrop-blur-md flex items-center justify-center p-6" role="dialog" aria-modal="true" aria-label="Account and privacy">
      <div className="bg-white w-full max-w-sm rounded-[3rem] border-4 border-black overflow-hidden flex flex-col max-h-[85vh] shadow-[15px_15px_0_0_rgba(0,0,0,1)]">
        <div className="bg-yellow-400 p-6 border-b-4 border-black flex justify-between items-center">
          <h2 className="text-2xl font-black uppercase italic tracking-tighter">ACCOUNT &amp; PRIVACY</h2>
          <button onClick={onClose} aria-label="Close account and privacy" className="bg-black text-white p-2 rounded-xl border-2 border-white"><X size={20} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-6 space-y-8 no-scrollbar">
          <PrivacyNotice />

          <form onSubmit={newCode} className="space-y-3 border-t-4 border-black pt-6">
            <h3 className="text-lg font-black italic uppercase tracking-tighter flex items-center gap-2"><KeyRound size={18} /> RECOVERY CODE</h3>
            <p className="text-xs font-bold text-gray-700 leading-snug">
              Forgot your password? Your recovery code sets a new one. Making a new code replaces the old one.
            </p>
            {code ? (
              <CodeBox code={code} />
            ) : (
              <>
                <input
                  type="password" autoComplete="current-password" placeholder="PASSWORD" aria-label="Password for a new recovery code"
                  value={codePassword} onChange={e => setCodePassword(e.target.value)} className={field}
                />
                <button type="submit" disabled={!codePassword || busy !== null} className="w-full bg-black text-white py-3 rounded-2xl font-black uppercase italic text-xs border-2 border-white disabled:opacity-30">
                  {busy === 'code' ? <Loader2 className="animate-spin mx-auto" /> : 'NEW RECOVERY CODE'}
                </button>
              </>
            )}
          </form>

          <form onSubmit={deleteAccount} className="space-y-3 border-t-4 border-black pt-6">
            <h3 className="text-lg font-black italic uppercase tracking-tighter flex items-center gap-2 text-red-600"><Trash2 size={18} /> DELETE MY ACCOUNT</h3>
            <p className="text-xs font-bold text-gray-700 leading-snug">
              This erases your profile, photos, pings, posts and messages. It cannot be undone. Type DELETE and your password to confirm.
            </p>
            <input
              type="password" autoComplete="current-password" placeholder="PASSWORD" aria-label="Password to delete account"
              value={deletePassword} onChange={e => setDeletePassword(e.target.value)} className={field}
            />
            <input
              type="text" autoComplete="off" placeholder="TYPE DELETE" aria-label="Type DELETE to confirm"
              value={confirmText} onChange={e => setConfirmText(e.target.value.toUpperCase())} className={`${field} uppercase`}
            />
            <button
              type="submit"
              disabled={confirmText !== 'DELETE' || !deletePassword || busy !== null}
              className="w-full bg-red-600 text-white py-4 rounded-2xl border-4 border-black font-black uppercase italic text-xs shadow-[4px_4px_0_0_rgba(0,0,0,1)] disabled:opacity-30"
            >
              {busy === 'delete' ? <Loader2 className="animate-spin mx-auto" /> : 'DELETE MY ACCOUNT'}
            </button>
          </form>

          {error && <p className="text-red-600 font-black text-center text-xs uppercase bg-red-50 p-3 rounded-xl border-2 border-red-600" role="alert">{error}</p>}
        </div>
      </div>
    </div>
  );
};

export default AccountPrivacy;
