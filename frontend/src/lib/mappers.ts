/**
 * Map API data onto the UI types the original components already use, so their
 * JSX and classes (the design) stay unchanged.
 */
import type {
  ActivePing,
  ChatMessage,
  FAQ,
  LeaderboardEntry,
  MarshalInfo,
  PendingPerson,
  QueueCapacity,
  RankStatus,
  RoutePath,
  SocialPost,
  Suggestion,
  UserProfile,
  UserRoleType,
} from '../types';
import { OnboardingStatus, UserRole } from '../types';
import type {
  ApiActiveDriver,
  ApiFaq,
  ApiLeaderboardEntry,
  ApiMarshal,
  ApiMe,
  ApiMessage,
  ApiPendingUser,
  ApiPing,
  ApiPost,
  ApiRankStatus,
  ApiRole,
  ApiRoute,
  ApiSuggestion,
} from './api';

export const time = (iso?: string | null): number => (iso ? Date.parse(iso) || Date.now() : Date.now());

export const toRole = (role: ApiRole): UserRoleType =>
  role === 'driver' ? UserRole.DRIVER : role === 'marshal' ? UserRole.MARSHAL : UserRole.PASSENGER;

export const toApiRole = (role: UserRoleType): ApiRole =>
  role === UserRole.DRIVER ? 'driver' : role === UserRole.MARSHAL ? 'marshal' : 'passenger';

/** Status names earned through points (shown on the Hall of Fame card). */
export function rankTitle(points: number): string {
  if (points >= 5000) return 'King of Jozi';
  if (points >= 2500) return 'Rank Legend';
  if (points >= 1000) return 'Route Master';
  if (points >= 300) return 'Street Scout';
  return 'New Scout';
}

export function toUser(me: ApiMe): UserProfile {
  const pending = me.role === 'driver' ? me.verificationStatus === 'pending' : me.role === 'marshal' && !me.isLegitimate;
  const suspendedUntil = me.suspension ? time(me.suspension.until) : undefined;
  return {
    id: me.id,
    name: me.name,
    phone: me.phone,
    age: me.age ?? undefined,
    gender: me.gender ?? undefined,
    role: toRole(me.role),
    points: me.points,
    rankTitle: rankTitle(me.points),
    isVerified: me.verified,
    licensePlate: me.vehicle?.plate ?? undefined,
    profileImage: me.avatarUrl ?? undefined,
    warningCount: 0,
    isBanned: Boolean(me.suspension),
    suspensionEndDate: suspendedUntil,
    suspensionReason: me.suspension?.reason,
    onboardingStatus: pending ? OnboardingStatus.PENDING_VERIFICATION : OnboardingStatus.APPROVED,
    vehicle: me.vehicle
      ? { type: 'MINIBUS', brand: me.vehicle.brand, color: me.vehicle.color, plate: me.vehicle.plate ?? undefined }
      : undefined,
    onboardingDate: me.createdAt ? time(me.createdAt) : undefined,
    tripsCompleted: me.tripsCompleted,
    averageRating: me.averageRating ?? undefined,
    monthlyLogs: [...me.pointsLog]
      .reverse()
      .map(entry => ({ id: entry.id, action: entry.action, timestamp: time(entry.at), pointsEarned: entry.points })),
    currentStreak: me.currentStreak,
    isAdmin: me.isAdmin,
    isLegitimate: me.isLegitimate,
    vouchesReceived: me.vouchesReceived,
    vouchesRequired: me.vouchesRequired,
    verificationStatus: me.verificationStatus,
    onDuty: me.onDuty,
  };
}

export function toRoute(route: ApiRoute): RoutePath {
  return { id: route.id, originId: route.originId, destinationId: route.destinationId, path: route.path, price: route.fare };
}

export function toRankStatuses(statuses: ApiRankStatus[]): Record<string, RankStatus> {
  const byRank: Record<string, RankStatus> = {};
  for (const status of statuses) {
    byRank[status.rankId] = {
      rankId: status.rankId,
      capacity: status.capacity.toUpperCase() as QueueCapacity,
      lastUpdated: time(status.lastUpdated),
      marshalName: status.marshalName,
      loadEstimate: status.loadEstimate,
    };
  }
  return byRank;
}

export function toPing(ping: ApiPing): ActivePing {
  return {
    id: ping.id,
    passengerId: ping.passenger.id,
    passengerName: ping.passenger.name,
    rankId: ping.originRankId ?? undefined,
    customCoords: ping.originPoint ?? undefined,
    isCustom: !ping.originRankId,
    timestamp: time(ping.createdAt),
    message: ping.message || undefined,
    destinationId: ping.destinationRankId ?? undefined,
    customDestination: ping.customDestination ?? undefined,
    price: ping.price ?? undefined,
    acceptedBy: ping.acceptedDrivers.map(d => d.id),
    acceptedDriverNames: ping.acceptedDrivers.map(d => d.name),
    quotes: ping.quotes.map(q => ({ driverId: q.driver.id, driverName: q.driver.name, price: q.price ?? undefined })),
  };
}

export function toPost(post: ApiPost, viewerId: string): SocialPost {
  return {
    id: post.id,
    author: post.authorName,
    authorId: post.authorId,
    content: post.content,
    isAnonymous: post.isAnonymous,
    timestamp: time(post.createdAt),
    likes: post.likes,
    likedBy: post.likedByMe ? [viewerId] : [],
    replies: post.replies.map(r => ({
      id: r.id,
      author: r.authorName,
      authorId: r.authorId,
      content: r.content,
      timestamp: time(r.createdAt),
    })),
    image: post.imageUrl ?? undefined,
    type: post.kind === 'taxi_wash' ? 'TAXI_WASH' : undefined,
    washPhotos: post.washPhotoUrls ?? undefined,
    voiceNoteUrl: post.voiceNoteUrl ?? undefined,
  };
}

export function toFaq(faq: ApiFaq): FAQ {
  return {
    id: faq.id,
    question: faq.question,
    answer: faq.answer ?? undefined,
    answeredBy: faq.answeredBy ?? undefined,
    timestamp: time(faq.createdAt),
    verifiedBy: faq.verifiedBy,
    verificationCount: faq.verifiedBy.length,
    questionType: faq.routeId ? 'TEMPLATE' : 'CUSTOM',
  };
}

export function toSuggestion(s: ApiSuggestion): Suggestion {
  return {
    id: s.id,
    userId: s.userId,
    userName: s.userName,
    content: s.content,
    type: s.kind === 'remove' ? 'REMOVE' : 'IMPROVE',
    timestamp: time(s.createdAt),
  };
}

export function toMessage(m: ApiMessage): ChatMessage {
  return {
    id: m.id,
    senderId: m.senderId,
    senderName: m.senderName,
    role: toRole(m.role),
    content: m.content,
    timestamp: time(m.createdAt),
    channel: m.channel.toUpperCase() as ChatMessage['channel'],
    rankTag: m.rankTag ?? undefined,
    routeId: m.routeId ?? undefined,
    isAlert: m.isAlert,
    alertType: m.alertType.toUpperCase() as ChatMessage['alertType'],
  };
}

export function toMarshal(m: ApiMarshal, rankName: (id: string) => string): MarshalInfo {
  return {
    id: m.id,
    name: m.name,
    rankId: m.rankId ?? '',
    rankName: m.rankId ? rankName(m.rankId) : '',
    rating: m.averageRating ?? null,
    isOnline: m.isOnline,
  };
}

/** Taxis on the road that are sharing a position (never the viewer's own taxi). */
export function toOtherDrivers(drivers: ApiActiveDriver[], viewerId: string) {
  return drivers
    .filter(d => d.position && d.id !== viewerId)
    .map(d => ({ id: d.id, name: d.name, coords: d.position as { x: number; y: number } }));
}

export function toLeaderboard(rows: ApiLeaderboardEntry[]): LeaderboardEntry[] {
  return rows.map(r => ({
    id: r.id,
    name: r.name,
    role: toRole(r.role),
    points: r.points,
    verified: r.verified,
    avatarUrl: r.avatarUrl ?? undefined,
    averageRating: r.averageRating ?? undefined,
    reviewCount: r.reviewCount ?? 0,
  }));
}

export function toPending(p: ApiPendingUser): PendingPerson {
  return {
    id: p.id,
    name: p.name,
    avatarUrl: p.avatarUrl ?? undefined,
    vehicle: p.vehicle ? { brand: p.vehicle.brand, color: p.vehicle.color, plate: p.vehicle.plate ?? undefined } : undefined,
    vouchesReceived: p.vouchesReceived,
    vouchesRequired: p.vouchesRequired,
    vouchedByMe: p.vouchedByMe,
    vehiclePhotoUrls: p.vehiclePhotoUrls ? { front: p.vehiclePhotoUrls.front ?? undefined, side: p.vehiclePhotoUrls.side ?? undefined } : undefined,
  };
}

/** Johannesburg GPS to the schematic 0-100 network map (the original app's projection). */
export function gpsToMap(latitude: number, longitude: number): { x: number; y: number } {
  const x = ((longitude - 27.9) / 0.3) * 100;
  const y = (1 - (latitude + 26.3) / 0.2) * 100;
  return { x: Math.max(0, Math.min(100, x)), y: Math.max(0, Math.min(100, y)) };
}
