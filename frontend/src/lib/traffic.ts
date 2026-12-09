import type { ChatMessage, TrafficLevel } from '../types';

const TRAFFIC_WINDOW_MS = 30 * 60 * 1000;

/** Traffic comes from what drivers and marshals reported in the last half hour, never a guess. */
export function trafficFromAlerts(messages: ChatMessage[], now: number): TrafficLevel {
  const recent = messages.filter(m => m.isAlert && (m.alertType === 'TRAFFIC' || m.alertType === 'POLICE') && now - m.timestamp <= TRAFFIC_WINDOW_MS);
  const clearReports = messages.filter(m => m.isAlert && m.alertType === 'ALT_ROUTE' && now - m.timestamp <= TRAFFIC_WINDOW_MS).length;
  const score = recent.length - clearReports;
  if (score >= 4) return 'GRIDLOCK';
  if (score >= 2) return 'HEAVY';
  if (score >= 1) return 'MODERATE';
  return 'CLEAR';
}
