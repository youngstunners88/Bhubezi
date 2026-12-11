/**
 * The Bhubezi API client.
 *
 * Same origin in production (Vercel serves the API under /api); during local
 * development Vite proxies /api to the FastAPI server. The bearer token lives in
 * localStorage so a passenger stays signed in between visits on a low-data phone.
 */

const TOKEN_KEY = 'bhubezi_token';
export const SIGNED_OUT_EVENT = 'bhubezi:signed-out';

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // Private mode: the session lasts until the tab closes.
  }
}

export function clearToken(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Nothing stored.
  }
}

/** Turn FastAPI's `detail` (a string, or a list of validation errors) into one readable sentence. */
export function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1] ?? '') : '';
    const message = (first.msg || 'Invalid value').replace(/^Value error, /, '');
    return field && field !== 'body' ? `${humanise(field)}: ${message}` : message;
  }
  if (status === 0) return 'No connection. Check your data or Wi-Fi and try again.';
  if (status === 401) return 'Please sign in again.';
  if (status === 403) return 'You are not allowed to do that.';
  if (status === 404) return 'That is no longer on the network.';
  if (status === 413) return 'That file is too large. Try a smaller photo.';
  if (status === 429) return 'Slow down, boss. Try again in a moment.';
  if (status >= 500) return 'Bhubezi is having trouble right now. Try again shortly.';
  return 'Something went wrong. Try again.';
}

function humanise(field: string): string {
  const spaced = field.replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  signal?: AbortSignal;
}

export async function api<T>(path: string, { method = 'GET', body, signal }: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      cache: 'no-store',
    });
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error;
    throw new ApiError(0, describeError(0, null));
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }
  if (!response.ok) {
    if (response.status === 401 && token) {
      clearToken();
      window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
    }
    throw new ApiError(response.status, describeError(response.status, parsed));
  }
  return parsed as T;
}

// ---------- API types (camelCase, as the backend serialises them) ----------

export type ApiRole = 'passenger' | 'driver' | 'marshal';
export type ApiCapacity = 'empty' | 'moving' | 'half_full' | 'full_house' | 'overflowing';
export type ApiChannel = 'drivers' | 'marshals' | 'passengers';
export type ApiAlertType = 'general' | 'police' | 'traffic' | 'alt_route';

export interface ApiPoint {
  x: number;
  y: number;
}

export interface ApiVehicle {
  brand: string;
  color: string;
  plate?: string | null;
}

export interface ApiPublicUser {
  id: string;
  name: string;
  role: ApiRole;
  points: number;
  verified: boolean;
  vehicle?: ApiVehicle | null;
  avatarUrl?: string | null;
  averageRating?: number | null;
  reviewCount: number;
  tripsCompleted: number;
}

export interface ApiPointsEntry {
  id: string;
  action: string;
  points: number;
  at: string;
}

export interface ApiMe {
  id: string;
  name: string;
  phone: string;
  role: ApiRole;
  verified: boolean;
  verificationStatus: 'not_submitted' | 'pending' | 'approved' | 'rejected';
  isAdmin: boolean;
  isLegitimate: boolean;
  vouchesReceived: number;
  vouchesRequired: number;
  vehicle?: ApiVehicle | null;
  points: number;
  pointsLog: ApiPointsEntry[];
  currentRouteId?: string | null;
  occupancy?: number | null;
  onDuty: boolean;
  avatarUrl?: string | null;
  createdAt?: string | null;
  suspension?: { reason: string; until: string } | null;
  age?: number | null;
  gender?: string | null;
  tripsCompleted: number;
  currentStreak: number;
  averageRating?: number | null;
  reviewCount: number;
  /** False for accounts made before recovery codes existed: they are asked once to create one. */
  hasRecoveryCode?: boolean;
}

export interface ApiToken {
  accessToken: string;
  tokenType: string;
  user: ApiMe;
  /** Shown once: right after sign-up and after a password reset. Never stored by the app. */
  recoveryCode?: string | null;
}

export interface ApiRank {
  id: string;
  name: string;
  location: string;
  category: string;
  coords?: ApiPoint | null;
}

export interface ApiRoute {
  id: string;
  originId: string;
  destinationId: string;
  fare: number;
  label: string;
  path: ApiPoint[];
}

export interface ApiRankStatus {
  rankId: string;
  capacity: ApiCapacity;
  loadEstimate: number;
  marshalName: string;
  lastUpdated?: string | null;
}

export interface ApiPing {
  id: string;
  passenger: ApiPublicUser;
  originRankId?: string | null;
  originPoint?: ApiPoint | null;
  destinationRankId?: string | null;
  customDestination?: string | null;
  price?: number | null;
  message: string;
  acceptedDrivers: ApiPublicUser[];
  quotes: { driver: ApiPublicUser; price?: number | null }[];
  createdAt?: string | null;
  pickedUp: boolean;
  arrived: boolean;
  status: string;
}

export interface ApiReply {
  id: string;
  authorId: string;
  authorName: string;
  content: string;
  createdAt?: string | null;
}

export interface ApiPost {
  id: string;
  authorId: string;
  authorName: string;
  isAnonymous: boolean;
  content: string;
  kind: 'general' | 'taxi_wash';
  imageUrl?: string | null;
  voiceNoteUrl?: string | null;
  washPhotoUrls?: { front: string; back: string; side: string } | null;
  likes: number;
  likedByMe: boolean;
  replies: ApiReply[];
  createdAt?: string | null;
}

export interface ApiFaq {
  id: string;
  authorId?: string | null;
  question: string;
  answer?: string | null;
  answeredBy?: string | null;
  routeId?: string | null;
  verifiedBy: string[];
  verifiedByMe: boolean;
  createdAt?: string | null;
}

export interface ApiSuggestion {
  id: string;
  userId: string;
  userName: string;
  content: string;
  kind: string;
  createdAt?: string | null;
}

export interface ApiLeaderboardEntry {
  id: string;
  name: string;
  role: ApiRole;
  points: number;
  verified: boolean;
  avatarUrl?: string | null;
  averageRating?: number | null;
  reviewCount?: number;
}

export interface ApiPendingUser {
  id: string;
  name: string;
  avatarUrl?: string | null;
  vehicle?: ApiVehicle | null;
  createdAt?: string | null;
  vouchesReceived: number;
  vouchesRequired: number;
  vouchedByMe: boolean;
  /** Private taxi photos: fetched with the viewer's token, never public URLs. */
  vehiclePhotoUrls?: { front?: string | null; side?: string | null } | null;
}

export interface ApiMessage {
  id: string;
  senderId: string;
  senderName: string;
  role: ApiRole;
  content: string;
  channel: ApiChannel;
  routeId?: string | null;
  rankTag?: string | null;
  isAlert: boolean;
  alertType: ApiAlertType;
  createdAt?: string | null;
}

export interface ApiMarshal {
  id: string;
  name: string;
  rankId?: string | null;
  averageRating?: number | null;
  reviewCount: number;
  isOnline: boolean;
  verified: boolean;
}

export interface ApiActiveDriver {
  id: string;
  name: string;
  routeId?: string | null;
  originRankId?: string | null;
  destinationRankId?: string | null;
  destinationName?: string | null;
  occupancy?: number | null;
  position?: ApiPoint | null;
  verified: boolean;
}

export interface Snapshot {
  ranks: ApiRank[];
  routes: ApiRoute[];
  rankStatuses: ApiRankStatus[];
  pings: ApiPing[];
  posts: ApiPost[];
  faqs: ApiFaq[];
  suggestions: ApiSuggestion[];
  leaderboard: ApiLeaderboardEntry[];
  me: ApiMe | null;
  pendingDrivers: ApiPendingUser[];
  pendingMarshals: ApiPendingUser[];
  messages: ApiMessage[];
  marshals: ApiMarshal[];
  activeDrivers: ApiActiveDriver[];
}

/** Fetch a private image (sent with the bearer token) and return an object URL for <img src>. */
export async function fetchPrivateImage(path: string, signal?: AbortSignal): Promise<string> {
  const token = getToken();
  const response = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {}, signal, cache: 'no-store' });
  if (!response.ok) throw new ApiError(response.status, describeError(response.status, null));
  return URL.createObjectURL(await response.blob());
}
