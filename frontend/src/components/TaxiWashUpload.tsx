import React, { useState } from 'react';
import { Camera, Sparkles, Loader2 } from 'lucide-react';
import { downscaleImage } from '../lib/media';

type Side = 'front' | 'back' | 'side';

interface Props {
  onUpload: (photos: Record<Side, string>) => Promise<boolean>;
}

const SIDES: { key: Side; label: string }[] = [
  { key: 'front', label: 'FRONT' },
  { key: 'back', label: 'BACK' },
  { key: 'side', label: 'SIDE' },
];

/** Drivers post three photos of a freshly washed taxi to the Tavern (+100 points, once a day). */
const TaxiWashUpload: React.FC<Props> = ({ onUpload }) => {
  const [photos, setPhotos] = useState<Partial<Record<Side, string>>>({});
  const [isBusy, setIsBusy] = useState(false);

  const choose = async (side: Side, file: File | undefined) => {
    if (!file) return;
    try {
      const dataUrl = await downscaleImage(file);
      setPhotos(prev => ({ ...prev, [side]: dataUrl }));
    } catch (error) {
      alert((error as Error).message);
    }
  };

  const ready = SIDES.every(s => photos[s.key]);

  const submit = async () => {
    if (!ready || isBusy) return;
    setIsBusy(true);
    const ok = await onUpload(photos as Record<Side, string>);
    setIsBusy(false);
    if (ok) {
      setPhotos({});
      alert('Sharp! Your clean traansie is in the Tavern.');
    }
  };

  return (
    <div className="bg-white p-6 rounded-[3rem] border-4 border-blue-500 shadow-[10px_10px_0px_0px_rgba(0,0,0,1)] space-y-4">
      <div className="flex items-center gap-3">
        <div className="bg-blue-600 p-2 rounded-xl border-2 border-black">
          <Sparkles className="text-white" size={20} />
        </div>
        <h3 className="text-xl font-black italic uppercase tracking-tighter">TAXI WASH +100 PTS</h3>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {SIDES.map(({ key, label }) => (
          <label key={key} className="aspect-square bg-gray-50 rounded-xl border-2 border-black flex flex-col items-center justify-center overflow-hidden cursor-pointer relative">
            {photos[key] ? (
              <img src={photos[key]} alt={`${label} of the taxi`} className="w-full h-full object-cover" />
            ) : (
              <>
                <Camera size={20} className="text-black/40" />
                <span className="text-[8px] font-black uppercase mt-1">{label}</span>
              </>
            )}
            <input
              type="file"
              accept="image/*"
              capture="environment"
              className="sr-only"
              aria-label={`${label} photo of the taxi`}
              onChange={e => { void choose(key, e.target.files?.[0]); e.target.value = ''; }}
            />
          </label>
        ))}
      </div>
      <button
        onClick={submit}
        disabled={!ready || isBusy}
        className={`w-full font-black py-4 rounded-[2rem] border-4 border-black transition-all flex items-center justify-center gap-2 uppercase italic ${ready ? 'bg-blue-600 text-white shadow-[6px_6px_0_0_rgba(0,0,0,1)]' : 'bg-gray-200 text-gray-400 opacity-50 cursor-not-allowed'}`}
      >
        {isBusy ? <Loader2 className="animate-spin" /> : 'POST MY CLEAN TRAANSIE'}
      </button>
    </div>
  );
};

export default TaxiWashUpload;
