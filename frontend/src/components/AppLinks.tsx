import { useEffect, type MouseEvent, type ReactNode } from "react";
import { useLocation, useNavigate, useNavigationType } from "react-router-dom";

/**
 * Lets plain links work inside the app: pixelkit's buttons, rows and cards are
 * ordinary `<a href>`, and this sends clicks on our own pages to the router.
 * New tabs, downloads, other sites and the API keep the browser's behaviour.
 */
export default function AppLinks({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const how = useNavigationType();

  // A new page starts at the top; Back returns to where you were.
  useEffect(() => {
    if (how !== "POP") window.scrollTo(0, 0);
    // Only a change of page counts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  const onClick = (e: MouseEvent) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = (e.target as Element).closest("a");
    if (!link || link.target || link.hasAttribute("download")) return;
    if (link.origin !== window.location.origin || link.pathname.startsWith("/api/")) return;
    if (link.getAttribute("href")?.startsWith("#")) return;
    e.preventDefault();
    navigate(`${link.pathname}${link.search}${link.hash}`);
  };

  return (
    <div className="app" onClick={onClick}>
      {children}
    </div>
  );
}
