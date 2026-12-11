import React, { Suspense, lazy, useState, useEffect, useMemo, useCallback, useRef } from 'react';
import type { ChatMessage, QueueCapacity, UserRoleType } from './types';
import { UserRole } from './types';
import { TAXI_RANKS, BIBLE_VERSES } from './constants';
import type { PingRequest } from './components/PassengerDashboard';
import OnboardingFlow from './components/Onboarding/OnboardingFlow';
import SuspensionModal from './components/SuspensionModal';
import GeoTrackingModal from './components/GeoTrackingModal';
import { RecoveryCodePrompt, RecoveryCodeShown } from './components/RecoveryCode';

// Each role only downloads its own dashboard; the Tavern, Ranks and the hub load when opened.
const DriverDashboard = lazy(() => import('./components/DriverDashboard'));
const PassengerDashboard = lazy(() => import('./components/PassengerDashboard'));
const MarshalDashboard = lazy(() => import('./components/MarshalDashboard'));
const SocialFeed = lazy(() => import('./components/SocialFeed'));
const Leaderboard = lazy(() => import('./components/Leaderboard'));
const FeedbackHub = lazy(() => import('./components/FeedbackHub'));
const AccountPrivacy = lazy(() => import('./components/AccountPrivacy'));
import { MapPin, MessageSquare, Trophy, LogOut, ShieldAlert, Sparkles, X, History, HelpCircle, ShieldCheck } from 'lucide-react';
import { useOnlineStatus } from './hooks/useOnlineStatus';
import { useGeolocation } from './hooks/useGeolocation';
import { useSnapshot } from './hooks/useSnapshot';
import { api, ApiError, clearToken, getToken, setToken, SIGNED_OUT_EVENT, type ApiPing, type ApiPost, type ApiToken } from './lib/api';
import {
  gpsToMap,
  toFaq,
  toLeaderboard,
  toMarshal,
  toMessage,
  toOtherDrivers,
  toPending,
  toPing,
  toPost,
  toRankStatuses,
  toRoute,
  toSuggestion,
  toUser,
} from './lib/mappers';
import { downscaleImage } from './lib/media';

const POSITION_INTERVAL_MS = 15000;
const RECOVERY_PROMPTED_KEY = 'bhubezi_recovery_prompted';

/** The one-time "create a recovery code" prompt is shown once per account on this phone. */
const wasPrompted = (userId: string) => {
  try {
    return (localStorage.getItem(RECOVERY_PROMPTED_KEY) || '').split(',').includes(userId);
  } catch {
    return true;
  }
};
const markPrompted = (userId: string) => {
  try {
    const seen = (localStorage.getItem(RECOVERY_PROMPTED_KEY) || '').split(',').filter(Boolean);
    localStorage.setItem(RECOVERY_PROMPTED_KEY, [...seen.filter(id => id !== userId), userId].slice(-20).join(','));
  } catch {
    // Private mode: the prompt may show again next visit.
  }
};
const rankName = (id: string) => TAXI_RANKS.find(r => r.id === id)?.name || id;

const App: React.FC = () => {
  const [token, setTokenState] = useState<string | null>(() => getToken());
  const [errorFlash, setErrorFlash] = useState(false);
  const [showStatsModal, setShowStatsModal] = useState(false);
  const [showTutorial, setShowTutorial] = useState(false);
  const [dismissedSuspension, setDismissedSuspension] = useState<number | null>(null);
  const [showGeoModal, setShowGeoModal] = useState(false);
  const [activeTab, setActiveTab] = useState<'home' | 'social' | 'leaderboard'>('home');
  const [showFeedbackHub, setShowFeedbackHub] = useState(false);
  const [showAccount, setShowAccount] = useState(false);
  const [freshRecoveryCode, setFreshRecoveryCode] = useState<string | null>(null);
  const [recoveryPromptDone, setRecoveryPromptDone] = useState(false);
  const [randomVerse] = useState(() => BIBLE_VERSES[Math.floor(Math.random() * BIBLE_VERSES.length)]);

  const isOnline = useOnlineStatus();
  const { startTracking, stopTracking, isTracking, appCoords } = useGeolocation();
  const { snapshot, error: syncError, refresh, patch } = useSnapshot(token);

  const me = snapshot?.me ?? null;
  const user = useMemo(() => (me ? toUser(me) : null), [me]);
  const viewerId = me?.id ?? '';

  const routes = useMemo(() => (snapshot?.routes ?? []).map(toRoute), [snapshot?.routes]);
  const rankStatuses = useMemo(() => toRankStatuses(snapshot?.rankStatuses ?? []), [snapshot?.rankStatuses]);
  const activePings = useMemo(() => (snapshot?.pings ?? []).map(toPing), [snapshot?.pings]);
  const posts = useMemo(() => (snapshot?.posts ?? []).map(p => toPost(p, viewerId)), [snapshot?.posts, viewerId]);
  const faqs = useMemo(() => (snapshot?.faqs ?? []).map(toFaq), [snapshot?.faqs]);
  const suggestions = useMemo(() => (snapshot?.suggestions ?? []).map(toSuggestion), [snapshot?.suggestions]);
  const chatMessages = useMemo(() => (snapshot?.messages ?? []).map(toMessage), [snapshot?.messages]);
  const marshals = useMemo(() => (snapshot?.marshals ?? []).map(m => toMarshal(m, rankName)), [snapshot?.marshals]);
  const otherDriversOnRoute = useMemo(() => toOtherDrivers(snapshot?.activeDrivers ?? [], viewerId), [snapshot?.activeDrivers, viewerId]);
  const leaderboard = useMemo(() => toLeaderboard(snapshot?.leaderboard ?? []), [snapshot?.leaderboard]);
  const pendingDrivers = useMemo(() => (snapshot?.pendingDrivers ?? []).map(toPending), [snapshot?.pendingDrivers]);
  const pendingMarshals = useMemo(() => (snapshot?.pendingMarshals ?? []).map(toPending), [snapshot?.pendingMarshals]);

  const signOut = useCallback(() => {
    clearToken();
    setTokenState(null);
    setActiveTab('home');
    setShowFeedbackHub(false);
    setShowStatsModal(false);
    setShowAccount(false);
    stopTracking();
  }, [stopTracking]);

  // Any request answered 401 (expired or revoked session) brings the user back to sign-in.
  useEffect(() => {
    window.addEventListener(SIGNED_OUT_EVENT, signOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, signOut);
  }, [signOut]);

  // Daily check-in once per sign-in: the server keeps the streak and awards the bonus.
  useEffect(() => {
    if (!token) return;
    api('/api/auth/checkin', { method: 'POST' })
      .then(() => refresh())
      .catch(() => undefined);
  }, [token, refresh]);

  const triggerError = useCallback((msg: string) => {
    setErrorFlash(true);
    alert(msg);
    setTimeout(() => setErrorFlash(false), 600);
  }, []);

  /** Run a change on the server, then refresh the snapshot. Errors are shown to the user. */
  const run = useCallback(
    async <T,>(action: () => Promise<T>): Promise<T | null> => {
      try {
        const result = await action();
        void refresh();
        return result;
      } catch (error) {
        triggerError(error instanceof ApiError ? error.message : 'Something went wrong. Try again.');
        void refresh();
        return null;
      }
    },
    [refresh, triggerError],
  );

  // Points are awarded by the server only; the UI just shows them (from me.points).
  const addPoints = useCallback(() => undefined, []);

  // ---------- Real GPS, only while the user has tracking switched on ----------
  const latestRef = useRef<{ role?: UserRoleType; onDuty?: boolean; lastSent: number }>({ lastSent: 0 });
  useEffect(() => {
    latestRef.current.role = user?.role;
    latestRef.current.onDuty = user?.onDuty;
  }, [user?.role, user?.onDuty]);

  const handlePositionUpdate = useCallback((pos: { latitude: number; longitude: number }) => {
    const latest = latestRef.current;
    if (latest.role !== UserRole.DRIVER || !latest.onDuty) return;
    const now = Date.now();
    if (now - latest.lastSent < POSITION_INTERVAL_MS) return;
    latest.lastSent = now;
    api('/api/driver/status', { method: 'PUT', body: { position: gpsToMap(pos.latitude, pos.longitude) } }).catch(() => undefined);
  }, []);

  const handleEnableGeoTracking = () => {
    if (startTracking(handlePositionUpdate)) setShowGeoModal(false);
    else triggerError('This phone cannot share its location.');
  };

  // ---------- Sign-in ----------
  const handleAuthenticated = (response: ApiToken, isNewAccount: boolean) => {
    setToken(response.accessToken);
    patch(current => ({ ...current, me: response.user }));
    setTokenState(response.accessToken);
    setActiveTab('home');
    if (isNewAccount) setShowTutorial(true);
    // Shown once, after the protected onboarding screens: never kept by the app.
    if (response.recoveryCode) {
      setFreshRecoveryCode(response.recoveryCode);
      markPrompted(response.user.id);
    }
  };

  // ---------- Passenger ----------
  const handleAddPing = async (request: PingRequest) => {
    const ping = await run(() => api<ApiPing>('/api/pings', { method: 'POST', body: request }));
    if (ping) patch(current => ({ ...current, pings: [ping, ...current.pings.filter(p => p.id !== ping.id)] }));
    return ping ? toPing(ping) : null;
  };

  const handleCancelPing = async (pingId: string) => {
    const ok = await run(() => api(`/api/pings/${pingId}/cancel`, { method: 'POST' }));
    if (ok) patch(current => ({ ...current, pings: current.pings.filter(p => p.id !== pingId) }));
    return ok !== null;
  };

  const handleConfirmPickup = async (pingId: string) => {
    const ping = await run(() => api<ApiPing>(`/api/pings/${pingId}/confirm`, { method: 'POST' }));
    if (ping) patch(current => ({ ...current, pings: current.pings.filter(p => p.id !== pingId) }));
    return ping !== null;
  };

  const handleConfirmDelivery = async (pingId: string) =>
    (await run(() => api(`/api/pings/${pingId}/arrived`, { method: 'POST' }))) !== null;

  const handleSubmitReview = async (targetId: string, rating: number, comment: string) =>
    (await run(() => api('/api/reviews', { method: 'POST', body: { targetId, rating, comment } }))) !== null;

  // ---------- Driver ----------
  const handleAcceptPing = async (pingId: string, price?: number) => {
    const ping = await run(() => api<ApiPing>(`/api/pings/${pingId}/accept`, { method: 'POST', body: price ? { price } : {} }));
    if (ping) patch(current => ({ ...current, pings: current.pings.map(p => (p.id === ping.id ? ping : p)) }));
    return ping !== null;
  };

  const handleDriverStatus = async (body: Record<string, unknown>) =>
    (await run(() => api('/api/driver/status', { method: 'PUT', body }))) !== null;

  const handleUploadWash = async (photos: { front: string; back: string; side: string }) =>
    (await run(() => api<ApiPost>('/api/posts', { method: 'POST', body: { washPhotos: photos } }))) !== null;

  const handleSelfie = async (file: File | undefined) => {
    if (!file) return;
    try {
      const image = await downscaleImage(file);
      if (await run(() => api('/api/auth/profile-image', { method: 'PUT', body: { image } }))) {
        alert('Selfie sent. A marshal will verify you soon.');
      }
    } catch (error) {
      triggerError((error as Error).message);
    }
  };

  const handleVouchMarshal = async (marshalId: string) => {
    const result = await run(() => api<{ message: string }>(`/api/verification/marshals/${marshalId}/vouch`, { method: 'POST' }));
    if (result) alert(result.message);
  };

  // ---------- Marshal ----------
  const handleUpdateRankStatus = async (rankId: string, capacity: QueueCapacity, loadEstimate: number) =>
    (await run(() => api(`/api/rank-status/${rankId}`, { method: 'PUT', body: { capacity, loadEstimate } }))) !== null;

  const handleReviewDriver = async (driverId: string, decision: 'approve' | 'reject') => {
    const result = await run(() =>
      api<{ message: string }>(`/api/verification/drivers/${driverId}/review`, { method: 'POST', body: { decision } }),
    );
    if (result) alert(result.message);
  };

  // ---------- Shared ----------
  const handleUpdateFare = async (routeId: string, fare: number) =>
    (await run(() => api(`/api/routes/${routeId}/fare`, { method: 'PUT', body: { fare } }))) !== null;

  const handleSendMessage = async (
    content: string,
    routeId?: string,
    isAlert: boolean = false,
    alertType: ChatMessage['alertType'] = 'GENERAL',
    channel: ChatMessage['channel'] = 'PASSENGERS',
    rankTag?: string,
  ) => {
    const body = {
      content,
      channel: channel.toLowerCase(),
      routeId: routeId || undefined,
      rankTag: rankTag || undefined,
      isAlert,
      alertType: (alertType || 'GENERAL').toLowerCase(),
    };
    return (await run(() => api('/api/messages', { method: 'POST', body }))) !== null;
  };

  const handleLikePost = (postId: string) => {
    void run(() => api(`/api/posts/${postId}/like`, { method: 'POST' }));
  };

  const handleReplyPost = async (postId: string, content: string) =>
    (await run(() => api(`/api/posts/${postId}/replies`, { method: 'POST', body: { content } }))) !== null;

  const handleCreatePost = async (content: string, isAnonymous: boolean, image?: string, voiceNote?: string) =>
    (await run(() => api('/api/posts', { method: 'POST', body: { content, isAnonymous, image, voiceNote } }))) !== null;

  const handleSubmitSuggestion = async (content: string, type: 'IMPROVE' | 'REMOVE') =>
    (await run(() => api('/api/suggestions', { method: 'POST', body: { content, kind: type.toLowerCase() } }))) !== null;

  const handleSubmitQuestion = async (question: string, routeInfo?: { originId: string; destinationId: string }) => {
    const routeId = routeInfo
      ? routes.find(r => r.originId === routeInfo.originId && r.destinationId === routeInfo.destinationId)?.id
      : undefined;
    return (await run(() => api('/api/faqs', { method: 'POST', body: { question, routeId } }))) !== null;
  };

  const handleAnswerFAQ = async (faqId: string, answer: string, priceUpdate?: { routeId: string; newPrice: number }) => {
    const answered = await run(() => api(`/api/faqs/${faqId}/answer`, { method: 'POST', body: { answer } }));
    if (answered && priceUpdate) await handleUpdateFare(priceUpdate.routeId, priceUpdate.newPrice);
    return answered !== null;
  };

  const handleVerifyAnswer = async (faqId: string, corrections?: string, priceUpdate?: { routeId: string; newPrice: number }) => {
    let ok: unknown;
    if (corrections && user) {
      // A correction replaces the answer, which then needs fresh verification from others.
      const current = faqs.find(f => f.id === faqId)?.answer ?? '';
      const answer = `${current}\n\n[Correction by ${user.name}]: ${corrections}`.slice(0, 500);
      ok = await run(() => api(`/api/faqs/${faqId}/answer`, { method: 'POST', body: { answer } }));
    } else {
      ok = await run(() => api(`/api/faqs/${faqId}/verify`, { method: 'POST' }));
    }
    if (ok && priceUpdate) await handleUpdateFare(priceUpdate.routeId, priceUpdate.newPrice);
    return ok !== null;
  };

  if (!token) {
    return <OnboardingFlow onAuthenticated={handleAuthenticated} />;
  }

  if (!user) {
    return (
      <div className="min-h-screen bg-yellow-400 flex flex-col items-center justify-center gap-6 p-6 font-sans">
        <div className="bg-black text-yellow-400 p-3 rounded-2xl font-black italic text-4xl shadow-[6px_6px_0_0_rgba(0,0,0,0.3)]">B</div>
        <p className="text-sm font-black uppercase italic tracking-widest text-black" role="status">
          {syncError ? syncError : 'Connecting to the Jozi network...'}
        </p>
        {syncError && (
          <button onClick={signOut} className="bg-black text-white px-6 py-3 rounded-2xl font-black uppercase italic text-xs border-2 border-white">
            Sign in again
          </button>
        )}
      </div>
    );
  }

  const role: UserRoleType = user.role;
  const askForRecoveryCode = me?.hasRecoveryCode === false && !recoveryPromptDone && !freshRecoveryCode && !wasPrompted(me.id);
  // The server only reports a suspension while it is still running.
  const suspendedUntil = user.suspensionEndDate ?? null;
  const showSuspensionModal = suspendedUntil !== null && dismissedSuspension !== suspendedUntil;
  const gpsCoords = isTracking ? appCoords : null;

  const renderContent = () => {
    switch (activeTab) {
      case 'home':
        if (role === UserRole.DRIVER) {
          return (
            <DriverDashboard
              user={user}
              pings={activePings}
              addPoints={addPoints}
              routes={routes}
              onUpdateFare={handleUpdateFare}
              onDriverStatus={handleDriverStatus}
              messages={chatMessages}
              onSendMessage={handleSendMessage}
              onUploadWash={handleUploadWash}
              pendingMarshals={pendingMarshals}
              onVouchMarshal={handleVouchMarshal}
              showTutorial={showTutorial}
              onCloseTutorial={() => setShowTutorial(false)}
              isOnline={isOnline}
              otherDriversOnRoute={otherDriversOnRoute}
              onAcceptPing={handleAcceptPing}
              gpsCoords={gpsCoords}
            />
          );
        } else if (role === UserRole.MARSHAL) {
          return (
            <MarshalDashboard
              user={user}
              routes={routes}
              onUpdateStatus={handleUpdateRankStatus}
              currentStatuses={rankStatuses}
              messages={chatMessages}
              onSendMessage={handleSendMessage}
              onUpdateFare={handleUpdateFare}
              pendingDrivers={pendingDrivers}
              onReviewDriver={handleReviewDriver}
              isOnline={isOnline}
            />
          );
        } else {
          return (
            <PassengerDashboard
              user={user}
              addPoints={addPoints}
              routes={routes}
              onPing={handleAddPing}
              onCancelPing={handleCancelPing}
              onConfirmPickup={handleConfirmPickup}
              onConfirmDelivery={handleConfirmDelivery}
              showTutorial={showTutorial}
              onCloseTutorial={() => setShowTutorial(false)}
              isOnline={isOnline}
              marshals={marshals}
              messages={chatMessages}
              onSendMessage={handleSendMessage}
              onSubmitReview={handleSubmitReview}
              activePings={activePings}
              otherDriversOnRoute={otherDriversOnRoute}
              gpsCoords={gpsCoords}
            />
          );
        }
      case 'social':
        return (
          <SocialFeed
            user={user}
            posts={posts}
            onLikePost={handleLikePost}
            onReplyPost={handleReplyPost}
            onCreatePost={handleCreatePost}
          />
        );
      case 'leaderboard':
        return <Leaderboard user={user} entries={leaderboard} />;
      default:
        return null;
    }
  };

  const streakBonus = (user.currentStreak || 0) >= 3 ? ((user.currentStreak || 0) - 2) * 10 : 0;

  return (
    <div className={`min-h-screen bg-[#f0f0f0] flex flex-col max-w-md mx-auto relative border-x-4 border-black shadow-[20px_0_60px_rgba(0,0,0,1)] overflow-hidden font-sans ${errorFlash ? 'animate-flash-red' : ''}`}>
      {showSuspensionModal && (
        <SuspensionModal
          user={user}
          onClose={() => setDismissedSuspension(suspendedUntil)}
        />
      )}

      {showGeoModal && (
        <GeoTrackingModal
          onEnable={handleEnableGeoTracking}
          onCancel={() => setShowGeoModal(false)}
        />
      )}

      <header className="bg-yellow-400 p-5 shadow-md flex justify-between items-center sticky top-0 z-50 border-b-4 border-black">
        <button onClick={() => setShowFeedbackHub(true)} aria-label="Open suggestions and community questions" className="flex items-center gap-3 active:scale-95 transition-transform group">
          <div className="bg-black text-yellow-400 p-1.5 rounded-lg font-black italic text-2xl shadow-[3px_3px_0_0_rgba(0,0,0,1)] group-hover:bg-yellow-500 group-hover:text-black transition-all">B</div>
          <h1 className="text-3xl font-black tracking-tighter text-black uppercase italic">BHUBEZI</h1>
        </button>
        <div className="flex items-center gap-2">
          <button
            onClick={() => isTracking ? stopTracking() : setShowGeoModal(true)}
            aria-label={isTracking ? 'Stop sharing GPS location' : 'Share GPS location'}
            aria-pressed={isTracking}
            className={`p-2 rounded-xl border-2 border-black shadow-[3px_3px_0_0_rgba(0,0,0,1)] active:scale-95 transition-all ${isTracking ? 'bg-green-500 text-white' : 'bg-white text-gray-600'}`}
          >
            <MapPin size={18} />
          </button>

          <button
            onClick={() => setShowTutorial(true)}
            aria-label="Show the guide"
            className="bg-white p-2 rounded-xl border-2 border-black shadow-[3px_3px_0_0_rgba(0,0,0,1)] active:scale-95 text-black hover:bg-yellow-50"
          >
            <HelpCircle size={20} />
          </button>
          <button
            onClick={() => setShowStatsModal(true)}
            aria-label={`${user.points} points. Open monthly record`}
            className="bg-black text-white px-3 py-1.5 rounded-full text-xs font-black flex items-center gap-1.5 border-2 border-white shadow-lg active:scale-90"
          >
            <Trophy size={14} className="text-yellow-400" />
            {user.points}
          </button>
          <button
            onClick={() => { if (window.confirm('Log out of Bhubezi on this phone?')) signOut(); }}
            aria-label="Log out"
            className="bg-white p-2 rounded-xl border-2 border-black shadow-[3px_3px_0_0_rgba(0,0,0,1)] active:scale-95 transition-all flex items-center gap-1"
          >
            <LogOut size={20} className="text-black" />
          </button>
        </div>
      </header>

      {!isOnline && (
        <div className="bg-orange-500 text-white px-4 py-2 text-center text-xs font-black uppercase animate-pulse" role="status">
          Offline - showing the last network update
        </div>
      )}

      {isTracking && (
        <div className="bg-green-500 text-white px-4 py-1 text-center text-[10px] font-black uppercase flex items-center justify-center gap-2">
          <span className="w-2 h-2 bg-white rounded-full animate-pulse"></span>
          GPS Tracking Active
        </div>
      )}

      {showStatsModal && (
        <div className="fixed inset-0 z-[200] bg-black/90 backdrop-blur-md flex items-center justify-center p-6 animate-in zoom-in-95" role="dialog" aria-modal="true" aria-label="Monthly record">
          <div className="bg-white w-full max-w-sm rounded-[3rem] border-4 border-black overflow-hidden flex flex-col max-h-[80vh] shadow-[15px_15px_0_0_rgba(0,0,0,1)]">
            <div className="bg-yellow-400 p-6 border-b-4 border-black flex justify-between items-center">
              <h2 className="text-2xl font-black uppercase italic tracking-tighter">MONTHLY RECORD</h2>
              <button onClick={() => setShowStatsModal(false)} aria-label="Close" className="bg-black text-white p-2 rounded-xl border-2 border-white"><X size={20}/></button>
            </div>
            <div className="flex-1 overflow-y-auto p-6 space-y-4 no-scrollbar">
              {streakBonus > 0 && (
                <div className="bg-green-100 border-2 border-green-600 p-4 rounded-2xl flex items-center gap-3">
                  <Sparkles className="text-green-600" />
                  <div>
                    <p className="text-xs font-black uppercase">STREAK ACTIVE: {user.currentStreak} DAYS</p>
                    <p className="text-[10px] font-bold text-green-700">Points are compounding! (+{streakBonus} BONUS)</p>
                  </div>
                </div>
              )}
              {user.monthlyLogs?.length ? user.monthlyLogs.map(log => (
                <div key={log.id} className="p-4 bg-gray-50 border-2 border-black/5 rounded-2xl flex justify-between items-center">
                  <div>
                    <p className="text-[10px] font-black uppercase text-gray-800">{log.action}</p>
                    <p className="text-[8px] font-bold text-gray-400 uppercase tracking-widest flex items-center gap-1"><History size={8} /> {new Date(log.timestamp).toLocaleString()}</p>
                  </div>
                  <div className="text-green-600 font-black text-sm">+{log.pointsEarned}</div>
                </div>
              )) : <p className="text-center text-xs font-bold text-gray-400 py-10 uppercase italic tracking-widest">No service record yet.</p>}
            </div>
            <div className="p-8 bg-green-50 border-t-4 border-black text-center space-y-3">
              <Sparkles className="text-yellow-500 mx-auto" size={24} />
              <p className="text-xs font-black italic tracking-tight text-green-900 leading-relaxed px-4">
                "{randomVerse}"
              </p>
              <p className="text-[9px] font-bold uppercase text-green-700/60">A message of grace for your service</p>
            </div>
            <button
              onClick={() => { setShowStatsModal(false); setShowAccount(true); }}
              className="bg-black text-yellow-400 py-4 font-black uppercase italic text-xs tracking-widest flex items-center justify-center gap-2 border-t-4 border-black"
            >
              <ShieldCheck size={16} /> ACCOUNT &amp; PRIVACY
            </button>
          </div>
        </div>
      )}

      {showAccount && (
        <Suspense fallback={null}>
          <AccountPrivacy
            onClose={() => setShowAccount(false)}
            onDeleted={message => { signOut(); alert(message); }}
          />
        </Suspense>
      )}

      {freshRecoveryCode && <RecoveryCodeShown code={freshRecoveryCode} onDone={() => setFreshRecoveryCode(null)} />}
      {askForRecoveryCode && (
        <RecoveryCodePrompt onDone={() => { markPrompted(me.id); setRecoveryPromptDone(true); void refresh(); }} />
      )}

      <main className="flex-1 overflow-y-auto pb-24 p-5 no-scrollbar">
        {user.role === UserRole.MARSHAL && !user.isLegitimate && (
          <div className="mb-4 bg-orange-600 border-4 border-black p-4 rounded-3xl flex items-center gap-4 text-white shadow-[6px_6px_0_0_rgba(0,0,0,1)]">
            <ShieldAlert size={28} className="shrink-0 animate-pulse" />
            <div className="text-xs font-black uppercase">
              <p>LEGITIMACY PENDING</p>
              <p className="opacity-70 mt-0.5 leading-tight">Need {Math.max(0, (user.vouchesRequired || 3) - (user.vouchesReceived || 0))} more driver approvals.</p>
            </div>
          </div>
        )}
        {user.role === UserRole.DRIVER && !user.isVerified && (
          <div className="mb-4 bg-orange-600 border-4 border-black p-4 rounded-3xl flex items-center gap-4 text-white shadow-[6px_6px_0_0_rgba(0,0,0,1)]">
            <ShieldAlert size={28} className="shrink-0 animate-pulse" />
            <div className="text-xs font-black uppercase">
              <p>{user.verificationStatus === 'rejected' ? 'VERIFICATION REJECTED' : 'VERIFICATION PENDING'}</p>
              <p className="opacity-70 mt-0.5 leading-tight">
                {user.verificationStatus === 'rejected'
                  ? 'Upload a clearer selfie to try again.'
                  : user.verificationStatus === 'pending'
                    ? 'A marshal will check your selfie before you can accept requests.'
                    : 'Upload your selfie so a marshal can verify you.'}
              </p>
              {user.verificationStatus !== 'pending' && (
                <label className="mt-2 inline-flex items-center gap-1 bg-black text-yellow-400 px-3 py-1.5 rounded-xl border-2 border-white cursor-pointer">
                  UPLOAD SELFIE
                  <input type="file" accept="image/*" capture="user" className="sr-only" onChange={e => { void handleSelfie(e.target.files?.[0]); e.target.value = ''; }} />
                </label>
              )}
            </div>
          </div>
        )}
        <Suspense fallback={<div className="py-20 text-center text-[10px] font-black uppercase tracking-widest text-gray-500" role="status">Loading...</div>}>
          {renderContent()}
        </Suspense>
      </main>

      {showFeedbackHub && (
      <Suspense fallback={null}>
      <FeedbackHub
        user={user}
        isOpen={showFeedbackHub}
        onClose={() => setShowFeedbackHub(false)}
        suggestions={suggestions}
        faqs={faqs}
        routes={routes}
        onSubmitSuggestion={handleSubmitSuggestion}
        onAnswerFAQ={handleAnswerFAQ}
        onSubmitQuestion={handleSubmitQuestion}
        onVerifyAnswer={handleVerifyAnswer}
      />
      </Suspense>
      )}

      <nav className="fixed bottom-0 left-0 right-0 max-w-md mx-auto bg-white border-t-4 border-black flex justify-around p-4 z-50" aria-label="Main">
        {([
          { id: 'home', icon: MapPin, label: 'MAPS' },
          { id: 'social', icon: MessageSquare, label: 'TAVERN' },
          { id: 'leaderboard', icon: Trophy, label: 'RANKS' }
        ] as const).map(tab => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            className={`flex flex-col items-center gap-1 transition-all transform ${activeTab === tab.id ? 'text-yellow-600 scale-110' : 'text-gray-400'}`}
          >
            <tab.icon size={26} strokeWidth={activeTab === tab.id ? 3 : 2} />
            <span className="text-[10px] font-black tracking-widest uppercase">{tab.label}</span>
          </button>
        ))}
      </nav>
    </div>
  );
};

export default App;
