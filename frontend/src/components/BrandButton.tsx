import type { AnchorHTMLAttributes } from "react";
import { AppleLogo, GoogleG, SpotifyIcon } from "./BrandIcons";
import "./brand.css";

const BRANDS = {
  google: { name: "Google", icon: <GoogleG /> },
  apple: { name: "Apple", icon: <AppleLogo /> },
  spotify: { name: "Spotify", icon: <SpotifyIcon /> },
};

interface BrandButtonProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  brand: keyof typeof BRANDS;
}

/**
 * "Continue with …" as each company asks for it: its own mark, colours and
 * shape. The only controls in the app that do not come from pixelkit.
 */
export default function BrandButton({ brand, ...rest }: BrandButtonProps) {
  const { name, icon } = BRANDS[brand];
  return (
    <a {...rest} className={`brand-button brand-${brand}`}>
      {icon}
      Continue with {name}
    </a>
  );
}
