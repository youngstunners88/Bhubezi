import React, { useRef, useState } from 'react';
import { UserRole } from '../../types';
import type { UserRoleType } from '../../types';
import { User, Camera, Car, Briefcase, ChevronRight, X, Loader2, CheckCircle2, Type, Phone, Lock, LogIn } from 'lucide-react';
import { api, ApiError, setToken, type ApiToken } from '../../lib/api';
import { toApiRole } from '../../lib/mappers';
import { downscaleImage } from '../../lib/media';

interface Props {
  onAuthenticated: (response: ApiToken, isNewAccount: boolean) => void;
}

const SA_PHONE = /^(\+?27|0)\d{9}$/;
const inputClass = 'w-full p-5 bg-white border-4 border-black rounded-2xl font-black text-sm uppercase outline-none shadow-[4px_4px_0_0_rgba(0,0,0,1)]';
const secretClass = 'w-full p-5 bg-white border-4 border-black rounded-2xl font-black text-sm outline-none shadow-[4px_4px_0_0_rgba(0,0,0,1)]';
const primaryButton = 'w-full bg-black text-white py-5 rounded-[2rem] font-black uppercase italic tracking-tighter flex items-center justify-center gap-2 border-2 border-white shadow-[4px_4px_0_0_rgba(0,0,0,1)] active:translate-y-1 disabled:opacity-30';

const normalisePhone = (raw: string) => raw.replace(/[\s\-().]/g, '');
const messageOf = (error: unknown) => (error instanceof ApiError ? error.message : (error as Error)?.message || 'Something went wrong. Try again.');

const OnboardingFlow: React.FC<Props> = ({ onAuthenticated }) => {
  const [step, setStep] = useState<number>(1);
  const [role, setRole] = useState<UserRoleType | null>(null);
  const [details, setDetails] = useState({ name: '', age: '', gender: '', phone: '', password: '' });
  const [signIn, setSignIn] = useState({ phone: '', password: '' });
  const [vehicle, setVehicle] = useState<{ type: 'MINIBUS' | 'SEDAN' | 'OTHER'; brand: string; color: string; plate: string }>({ type: 'MINIBUS', brand: '', color: '', plate: '' });
  const [selfie, setSelfie] = useState<string | null>(null);
  const [frontPhoto, setFrontPhoto] = useState<string | null>(null);
  const [sidePhoto, setSidePhoto] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [session, setSession] = useState<ApiToken | null>(null);
  const selfieInput = useRef<HTMLInputElement>(null);

  const isSignIn = step === 0;

  const detailsProblem = (): string | null => {
    const age = parseInt(details.age, 10);
    if (details.name.trim().length < 2) return 'Enter your full name.';
    if (!Number.isFinite(age) || age < 13 || age > 120) return 'Enter your age (13 or older).';
    if (!details.gender) return 'Choose your gender.';
    if (!SA_PHONE.test(normalisePhone(details.phone))) return 'Enter a valid SA phone number, e.g. 071 234 5678.';
    if (details.password.length < 8) return 'Your password needs at least 8 characters.';
    return null;
  };

  const handleNext = () => {
    if (step === 2) {
      const problem = detailsProblem();
      if (problem) {
        setError(problem);
        return;
      }
    }
    if (step === 4 && (vehicle.brand.trim().length < 2 || vehicle.color.trim().length < 2)) {
      setError('Please enter your taxi brand and colour!');
      return;
    }
    setError(null);
    setStep(step + 1);
  };

  const selectRole = (r: UserRoleType) => {
    setRole(r);
    setError(null);
    setStep(2);
  };

  const takePhoto = async (file: File | undefined, set: (value: string) => void) => {
    if (!file) return;
    try {
      set(await downscaleImage(file));
      setError(null);
    } catch (err) {
      setError(messageOf(err));
    }
  };

  /** Create the account, then store the selfie (for drivers this submits them for verification). */
  const register = async (): Promise<ApiToken | null> => {
    if (!role || !selfie) return null;
    setIsProcessing(true);
    setError(null);
    try {
      let response = session;
      if (!response) {
        response = await api<ApiToken>('/api/auth/register', {
          method: 'POST',
          body: {
            name: details.name.trim(),
            phone: normalisePhone(details.phone),
            password: details.password,
            role: toApiRole(role),
            age: parseInt(details.age, 10),
            gender: details.gender,
            ...(role === UserRole.DRIVER
              ? { vehicleBrand: vehicle.brand.trim(), vehicleColor: vehicle.color.trim(), vehiclePlate: vehicle.plate.trim() || undefined }
              : {}),
          },
        });
        setToken(response.accessToken);
        setSession(response);
      }
      const user = await api<ApiToken['user']>('/api/auth/profile-image', { method: 'PUT', body: { image: selfie } });
      return { ...response, user };
    } catch (err) {
      setError(messageOf(err));
      return null;
    } finally {
      setIsProcessing(false);
    }
  };

  const finish = async () => {
    const response = await register();
    if (response) onAuthenticated(response, true);
  };

  const submitVehicle = async () => {
    if (!vehicle.brand || !vehicle.color || !frontPhoto || !sidePhoto) {
      setError("Please complete taxi brand, color and both photos!");
      return;
    }
    if (vehicle.type === 'SEDAN') {
      setError("BHUBEZI DENIED: Only official Minibus Taxis allowed.");
      return;
    }
    const response = await register();
    if (response) {
      setSession(response);
      setStep(6);
    }
  };

  const submitSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!SA_PHONE.test(normalisePhone(signIn.phone)) || !signIn.password) {
      setError('Enter your phone number and password.');
      return;
    }
    setIsProcessing(true);
    setError(null);
    try {
      const response = await api<ApiToken>('/api/auth/login', {
        method: 'POST',
        body: { phone: normalisePhone(signIn.phone), password: signIn.password },
      });
      onAuthenticated(response, false);
    } catch (err) {
      setError(messageOf(err));
      setIsProcessing(false);
    }
  };

  const errorBox = error && (
    <p className="text-red-600 font-black text-center text-xs uppercase bg-red-50 p-3 rounded-xl border-2 border-red-600" role="alert">{error}</p>
  );

  return (
    <div className="fixed inset-0 bg-yellow-400 z-[100] flex flex-col p-6 font-sans overflow-y-auto">
      <main className="flex-1 max-w-sm mx-auto w-full flex flex-col justify-center py-10 gap-8">
        {!isSignIn && (
          <div className="flex justify-center gap-2 mb-4" aria-hidden="true">
            {[1, 2, 3, 4, 5, 6].map(s => (
              <div
                key={s}
                className={`w-2 h-2 rounded-full transition-all ${step >= s ? 'bg-black w-4' : 'bg-black/20'}`}
              />
            ))}
          </div>
        )}

        {step === 1 && (
          <div className="space-y-6 animate-in slide-in-from-bottom-4">
            <div className="text-center">
              <h1 className="text-5xl font-black italic uppercase tracking-tighter text-black mb-2">BHUBEZI</h1>
              <p className="text-sm font-black text-black/60 uppercase tracking-widest">Jozi's #1 Taxi Network</p>
            </div>
            <h2 className="text-2xl font-black italic uppercase tracking-tighter text-black text-center">Sho!<br/>WHO ARE YOU?</h2>
            <div className="grid gap-3">
              {[
                { role: UserRole.PASSENGER, icon: User, label: 'PASSENGER', desc: 'Find rides & track routes' },
                { role: UserRole.DRIVER, icon: Car, label: 'DRIVER', desc: 'Manage trips & fill seats' },
                { role: UserRole.MARSHAL, icon: Briefcase, label: 'MARSHAL', desc: 'Regulate the rank flow' }
              ].map(item => (
                <button
                  key={item.role}
                  onClick={() => selectRole(item.role)}
                  className="p-6 rounded-[2rem] border-4 border-black transition-all flex items-center gap-4 text-left bg-white text-black hover:bg-black hover:text-yellow-400 active:scale-95 shadow-[8px_8px_0_0_rgba(0,0,0,1)] group"
                >
                  <item.icon size={32} />
                  <div>
                    <p className="font-black text-xl italic uppercase tracking-tighter">{item.label}</p>
                    <p className="text-[10px] font-bold uppercase opacity-60">{item.desc}</p>
                  </div>
                </button>
              ))}
            </div>
            <button
              onClick={() => { setError(null); setStep(0); }}
              className="w-full bg-black text-yellow-400 py-4 rounded-[2rem] font-black uppercase italic tracking-tighter flex items-center justify-center gap-2 border-2 border-white shadow-[4px_4px_0_0_rgba(0,0,0,1)] active:translate-y-1"
            >
              <LogIn size={18} /> ALREADY ON BHUBEZI? SIGN IN
            </button>
          </div>
        )}

        {isSignIn && (
          <form onSubmit={submitSignIn} className="space-y-6 animate-in slide-in-from-right-4">
            <div className="text-center">
              <h1 className="text-5xl font-black italic uppercase tracking-tighter text-black mb-2">BHUBEZI</h1>
              <h2 className="text-2xl font-black italic uppercase tracking-tighter text-black">SHO! WELCOME BACK</h2>
            </div>
            <div className="space-y-4">
              <label className="flex items-center gap-2 bg-white border-4 border-black rounded-2xl px-4 shadow-[4px_4px_0_0_rgba(0,0,0,1)]">
                <Phone size={18} aria-hidden="true" />
                <span className="sr-only">Phone number</span>
                <input
                  type="tel" inputMode="tel" autoComplete="tel" placeholder="PHONE (071 234 5678)"
                  value={signIn.phone} onChange={e => setSignIn({ ...signIn, phone: e.target.value })}
                  className="w-full p-4 font-black text-sm uppercase outline-none"
                />
              </label>
              <label className="flex items-center gap-2 bg-white border-4 border-black rounded-2xl px-4 shadow-[4px_4px_0_0_rgba(0,0,0,1)]">
                <Lock size={18} aria-hidden="true" />
                <span className="sr-only">Password</span>
                <input
                  type="password" autoComplete="current-password" placeholder="PASSWORD"
                  value={signIn.password} onChange={e => setSignIn({ ...signIn, password: e.target.value })}
                  className="w-full p-4 font-black text-sm outline-none"
                />
              </label>
            </div>
            {errorBox}
            <button type="submit" disabled={isProcessing} className={primaryButton}>
              {isProcessing ? <Loader2 className="animate-spin" /> : <>SIGN IN <ChevronRight size={20} /></>}
            </button>
            <button type="button" onClick={() => { setError(null); setStep(1); }} className="w-full text-xs font-black uppercase italic text-black underline">
              New here? Create an account
            </button>
          </form>
        )}

        {step === 2 && (
          <div className="space-y-6 animate-in slide-in-from-right-4">
            <h1 className="text-3xl font-black italic uppercase tracking-tighter text-black text-center leading-none">
              WOZA NABANGANE BAKHO
            </h1>
            <div className="space-y-4">
              <input
                type="text" placeholder="FULL NAME" aria-label="Full name" autoComplete="name"
                value={details.name} onChange={e => setDetails({ ...details, name: e.target.value })}
                className={inputClass}
              />
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="number" placeholder="AGE" aria-label="Age" inputMode="numeric" min={13} max={120}
                  value={details.age} onChange={e => setDetails({ ...details, age: e.target.value })}
                  className={inputClass}
                />
                <select
                  value={details.gender} onChange={e => setDetails({ ...details, gender: e.target.value })}
                  aria-label="Gender"
                  className={`${inputClass} appearance-none`}
                >
                  <option value="">GENDER</option>
                  <option value="MALE">MALE</option>
                  <option value="FEMALE">FEMALE</option>
                </select>
              </div>
              <input
                type="tel" placeholder="PHONE (071 234 5678)" aria-label="Phone number" inputMode="tel" autoComplete="tel"
                value={details.phone} onChange={e => setDetails({ ...details, phone: e.target.value })}
                className={inputClass}
              />
              <input
                type="password" placeholder="PASSWORD (8+ CHARACTERS)" aria-label="Password" autoComplete="new-password"
                value={details.password} onChange={e => setDetails({ ...details, password: e.target.value })}
                className={secretClass}
              />
            </div>
            {errorBox}
            <button onClick={handleNext} className={primaryButton}>
              NEXT <ChevronRight size={20} />
            </button>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-6 animate-in slide-in-from-right-4 text-center">
            <h1 className="text-3xl font-black italic uppercase tracking-tighter text-black">
              Sho Skhokho
            </h1>
            <div className="aspect-square bg-white rounded-[3rem] border-4 border-black flex flex-col items-center justify-center relative overflow-hidden shadow-[8px_8px_0_0_rgba(0,0,0,1)] mx-auto w-full">
              {selfie ? (
                <div className="relative w-full h-full">
                  <img src={selfie} className="w-full h-full object-cover grayscale" alt="Your selfie" />
                  <button onClick={() => setSelfie(null)} aria-label="Retake photo" className="absolute top-4 right-4 bg-black text-white p-2 rounded-full border-2 border-white"><X size={16}/></button>
                </div>
              ) : (
                <>
                  <Camera size={64} className="text-black/10 mb-4" />
                  <button onClick={() => selfieInput.current?.click()} className="bg-black text-white px-6 py-3 rounded-xl font-black text-xs uppercase italic border-2 border-white">TAKE PHOTO</button>
                  <input
                    ref={selfieInput} type="file" accept="image/*" capture="user" className="sr-only" aria-label="Take a selfie"
                    onChange={e => { void takePhoto(e.target.files?.[0], setSelfie); e.target.value = ''; }}
                  />
                </>
              )}
            </div>
            {role === UserRole.DRIVER && (
              <p className="text-[10px] font-black uppercase text-black/60">A marshal checks this selfie before you can accept passengers.</p>
            )}
            {errorBox}
            <button
              onClick={role === UserRole.DRIVER ? handleNext : finish}
              disabled={!selfie || isProcessing}
              className={primaryButton}
            >
              {isProcessing ? <Loader2 className="animate-spin" /> : role === UserRole.DRIVER ? 'NEXT: VEHICLE' : 'FINALIZE ACCOUNT'}
            </button>
          </div>
        )}

        {step === 4 && role === UserRole.DRIVER && (
          <div className="space-y-6 animate-in slide-in-from-right-4">
            <h1 className="text-4xl font-black italic uppercase tracking-tighter text-black">TRAANSIE LAMI</h1>
            <div className="space-y-3">
              <div className="flex items-center gap-2 bg-white border-4 border-black rounded-xl px-4 shadow-[4px_4px_0_0_rgba(0,0,0,1)]">
                <Car size={18} />
                <input
                  placeholder="BRAND (e.g. TOYOTA QUANTUM)" aria-label="Taxi brand"
                  value={vehicle.brand} onChange={e => setVehicle({...vehicle, brand: e.target.value.toUpperCase()})}
                  className="w-full p-4 font-black text-xs uppercase outline-none"
                />
              </div>
              <div className="flex items-center gap-2 bg-white border-4 border-black rounded-xl px-4 shadow-[4px_4px_0_0_rgba(0,0,0,1)]">
                <Type size={18} />
                <input
                  placeholder="TAXI COLOR" aria-label="Taxi colour"
                  value={vehicle.color} onChange={e => setVehicle({...vehicle, color: e.target.value.toUpperCase()})}
                  className="w-full p-4 font-black text-xs uppercase outline-none"
                />
              </div>
              <div className="flex items-center gap-2 bg-white border-4 border-black rounded-xl px-4 shadow-[4px_4px_0_0_rgba(0,0,0,1)]">
                <Type size={18} />
                <input
                  placeholder="NUMBER PLATE (OPTIONAL)" aria-label="Number plate (optional)"
                  value={vehicle.plate} onChange={e => setVehicle({...vehicle, plate: e.target.value.toUpperCase()})}
                  className="w-full p-4 font-black text-xs uppercase outline-none focus:border-black"
                />
              </div>
            </div>
            {errorBox}
            <button
              onClick={handleNext}
              className={primaryButton}
            >
              NEXT: TAXI PHOTOS
            </button>
          </div>
        )}

        {step === 5 && role === UserRole.DRIVER && (
          <div className="space-y-6 animate-in slide-in-from-right-4 text-center">
            <h1 className="text-3xl font-black italic uppercase tracking-tighter text-black">TAXI PHOTOS</h1>
            <div className="grid grid-cols-2 gap-4">
              {([
                { label: 'FRONT VIEW', photo: frontPhoto, set: setFrontPhoto },
                { label: 'SIDE VIEW', photo: sidePhoto, set: setSidePhoto },
              ] as const).map(view => (
                <div key={view.label} className="space-y-2">
                  <p className="text-[10px] font-black uppercase">{view.label}</p>
                  <label className="aspect-square bg-white rounded-2xl border-4 border-black flex items-center justify-center relative overflow-hidden shadow-[4px_4px_0_0_rgba(0,0,0,1)] cursor-pointer text-black/20 hover:text-black transition-colors">
                    {view.photo ? <img src={view.photo} alt={`Taxi ${view.label.toLowerCase()}`} className="w-full h-full object-cover" /> : <Camera size={32}/>}
                    <input
                      type="file" accept="image/*" capture="environment" className="sr-only" aria-label={`Taxi ${view.label.toLowerCase()} photo`}
                      onChange={e => { void takePhoto(e.target.files?.[0], view.set); e.target.value = ''; }}
                    />
                  </label>
                </div>
              ))}
            </div>
            {errorBox}
            <button
              onClick={submitVehicle}
              disabled={isProcessing}
              className="w-full bg-black text-white py-5 rounded-[2rem] font-black uppercase italic tracking-tighter flex items-center justify-center gap-2 border-2 border-white shadow-[4px_4px_0_0_rgba(0,0,0,1)] active:translate-y-1 disabled:opacity-50"
            >
              {isProcessing ? <Loader2 className="animate-spin" /> : 'VERIFY LE TRAANSIE LAMI'}
            </button>
          </div>
        )}

        {step === 6 && session && (
          <div className="space-y-6 animate-in zoom-in-95 text-center">
            <div className="flex flex-col items-center gap-4">
              <div className="w-24 h-24 bg-black rounded-full flex items-center justify-center border-4 border-white shadow-[8px_8px_0_0_rgba(0,0,0,1)]">
                <CheckCircle2 className="text-green-500" size={48} />
              </div>
              <h2 className="text-3xl font-black italic uppercase tracking-tighter text-black">SHO! WE LIVE.</h2>
              <p className="text-sm font-bold text-black/60">Welcome to the Jozi Network</p>
            </div>
            <button onClick={() => onAuthenticated(session, true)} className="w-full bg-black text-white py-5 rounded-[2rem] font-black uppercase italic tracking-tighter flex items-center justify-center gap-2 border-2 border-white shadow-[6px_6px_0_0_rgba(0,0,0,1)]">
              OPEN DASHBOARD <ChevronRight size={20} />
            </button>
          </div>
        )}
      </main>
    </div>
  );
};

export default OnboardingFlow;
