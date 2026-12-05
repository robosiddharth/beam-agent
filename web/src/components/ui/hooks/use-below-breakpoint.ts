import { useEffect, useState } from "react";

export function useBelowBreakpoint(breakpointPx = 768): boolean {
  const [below, setBelow] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.innerWidth < breakpointPx : false,
  );

  useEffect(() => {
    const update = () => setBelow(window.innerWidth < breakpointPx);
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [breakpointPx]);

  return below;
}
