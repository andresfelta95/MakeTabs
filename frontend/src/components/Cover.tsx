import { useState } from "react";
import { coverArt, Sprite } from "pixelkit";

/** The album cover, or one drawn from the title when there is none. */
export default function Cover({ title, image, size = 48 }: { title: string; image?: string | null; size?: number }) {
  const [broken, setBroken] = useState<string | null>(null);
  if (image && image !== broken) {
    return (
      <img
        className="cover"
        src={image}
        alt=""
        width={size}
        height={size}
        loading="lazy"
        onError={() => setBroken(image)}
      />
    );
  }
  return <Sprite sprite={coverArt(title)} scale={size / 32} className="cover" />;
}
