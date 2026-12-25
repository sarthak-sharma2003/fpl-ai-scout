import { useState } from 'react';
import posed from '../lib/posedPhotos.json';

/** A player cut out of the photo: UEFA's posed one where the club is in the
 * Champions League, else the Premier League's, else an outline. Linked, not
 * copied. Each kind has its own scale in the stylesheet, so that the heads come
 * out the same size. */
export function Cut({ player }: { player: { code: number; team: string | null } }) {
  const [failed, setFailed] = useState(0);
  const uefa = (posed as Record<string, Record<string, number>>)[player.team ?? '']?.[player.code];
  const photo = [
    ...(uefa ? [{ cls: 'cut', src: `https://img.uefa.com/imgml/TP/players/1/2027/cutoff/${uefa}.webp` }] : []),
    {
      cls: 'cut cut--bust',
      src: `https://resources.premierleague.com/premierleague25/photos/players/500x500/${player.code}.png`,
    },
  ][failed];
  if (!photo)
    return (
      <svg className="cut cut--none" viewBox="0 0 100 100" aria-hidden>
        <path d="M50 4c12 0 18 9 17 21-1 9-4 15-8 18v7c18 4 32 8 36 50H5c4-42 18-46 36-50v-7c-4-3-7-9-8-18C32 13 38 4 50 4Z" />
      </svg>
    );
  return <img className={photo.cls} src={photo.src} alt="" onError={() => setFailed(failed + 1)} />;
}
