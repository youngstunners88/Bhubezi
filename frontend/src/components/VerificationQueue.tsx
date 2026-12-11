import React, { useEffect, useState } from 'react';
import type { PendingPerson } from '../types';
import { fetchPrivateImage } from '../lib/api';
import { ThumbsUp, ThumbsDown, User, Shield } from 'lucide-react';

interface Props {
  title: string;
  people: PendingPerson[];
  /** review: a legitimate marshal or admin approves or rejects a driver's selfie. vouch: a verified driver vouches for a marshal. */
  mode: 'review' | 'vouch';
  onApprove: (id: string) => void;
  onReject?: (id: string) => void;
}

/** A driver's taxi photos are private: they load with the reviewer's token and show only when present. */
const TaxiPhotos: React.FC<{ person: PendingPerson }> = ({ person }) => {
  const [urls, setUrls] = useState<{ side: 'front' | 'side'; url: string }[]>([]);
  const sources = person.vehiclePhotoUrls;
  const front = sources?.front;
  const side = sources?.side;

  useEffect(() => {
    const controller = new AbortController();
    const made: string[] = [];
    const wanted = ([['front', front], ['side', side]] as const).filter((entry): entry is readonly ['front' | 'side', string] => !!entry[1]);
    Promise.all(
      wanted.map(async ([label, path]) => {
        try {
          const url = await fetchPrivateImage(path, controller.signal);
          made.push(url);
          return { side: label, url };
        } catch {
          return null;
        }
      }),
    ).then(loaded => {
      if (!controller.signal.aborted) setUrls(loaded.filter((item): item is { side: 'front' | 'side'; url: string } => item !== null));
    });
    return () => {
      controller.abort();
      made.forEach(url => URL.revokeObjectURL(url));
    };
  }, [front, side]);

  if (urls.length === 0) return null;
  return (
    <div className="flex gap-2">
      {urls.map(({ side: label, url }) => (
        <img key={label} src={url} alt={`Taxi ${label} photo of ${person.name}`} className="flex-1 min-w-0 h-24 object-cover rounded-xl border-2 border-black" />
      ))}
    </div>
  );
};

/**
 * The Security Queue. The server only sends people to those allowed to act on
 * them, so the queue is hidden for everyone else.
 */
const VerificationQueue: React.FC<Props> = ({ title, people, mode, onApprove, onReject }) => {
  if (people.length === 0) return null;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between px-2">
        <h3 className="font-black text-black flex items-center gap-3 text-lg uppercase tracking-tighter italic">
          <Shield className="text-orange-600" /> {title}
        </h3>
        <span className="bg-black text-white px-3 py-1 rounded-full text-[10px] font-black">{people.length} ALERTS</span>
      </div>
      <div className="space-y-4">
        {people.map(person => (
          <div key={person.id} className="p-6 rounded-[2.5rem] border-4 border-black shadow-[8px_8px_0_0_rgba(0,0,0,1)] flex flex-col gap-4 bg-white">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 bg-gray-100 rounded-xl border-2 border-black flex items-center justify-center overflow-hidden">
                  {person.avatarUrl ? (
                    <img src={person.avatarUrl} alt={`Selfie of ${person.name}`} className="w-full h-full object-cover" loading="lazy" />
                  ) : (
                    <User size={24} />
                  )}
                </div>
                <div>
                  <p className="font-black text-sm uppercase italic leading-none">{person.name}</p>
                  <p className="text-[9px] font-bold text-gray-500 uppercase mt-1">
                    {mode === 'review'
                      ? `NEW DRIVER${person.vehicle ? ` · ${person.vehicle.color} ${person.vehicle.brand}${person.vehicle.plate ? ` · ${person.vehicle.plate}` : ''}` : ''}`
                      : 'NEW MARSHAL APPLICATION'}
                  </p>
                </div>
              </div>
              {mode === 'vouch' && (
                <div className="text-right">
                  <p className="text-[8px] font-black uppercase text-orange-600 italic">VOUCHES: {person.vouchesReceived} / {person.vouchesRequired}</p>
                </div>
              )}
            </div>
            {mode === 'review' && <TaxiPhotos person={person} />}
            <div className="flex gap-2">
              <button
                onClick={() => onApprove(person.id)}
                disabled={mode === 'vouch' && person.vouchedByMe}
                className="flex-1 bg-green-500 text-white py-4 rounded-2xl border-4 border-black shadow-[4px_4px_0_0_rgba(0,0,0,1)] flex items-center justify-center gap-2 font-black uppercase italic text-xs transition-all active:translate-y-1 disabled:opacity-30"
              >
                <ThumbsUp size={16} /> {mode === 'vouch' ? (person.vouchedByMe ? 'VOUCHED' : 'LEGIT (+50 PTS)') : 'VERIFY'}
              </button>
              {mode === 'review' && onReject && (
                <button
                  onClick={() => onReject(person.id)}
                  className="flex-1 bg-red-600 text-white py-4 rounded-2xl border-4 border-black shadow-[4px_4px_0_0_rgba(0,0,0,1)] flex items-center justify-center gap-2 font-black uppercase italic text-xs transition-all active:translate-y-1 disabled:opacity-30"
                >
                  <ThumbsDown size={16} /> REJECT
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export default VerificationQueue;
