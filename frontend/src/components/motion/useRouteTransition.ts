import { useLayoutEffect, useRef } from 'react';
import type { RefObject } from 'react';
import { prefersReducedMotion, useReducedMotion } from './motionPrefs';
import '../../styles/motion.css';

const ENTER: Keyframe[] = [
  { opacity: 0, transform: 'translateY(6px)' },
  { opacity: 1, transform: 'none' },
];

/**
 * Short enter transition for the operator content area when the route changes
 * (plan / materials / registrations / checkin / report). Web Animations API on opacity +
 * transform only, no fill (nothing lingers after 220 ms), no remount of the page, skipped on
 * first mount and entirely under prefers-reduced-motion. Returns the attribute value used as
 * `data-route-motion` so tests and CSS can see whether transitions are enabled.
 */
export function useRouteTransition(ref: RefObject<HTMLElement | null>, routeKey: string): 'on' | 'off' {
  const reduced = useReducedMotion();
  const prev = useRef(routeKey);

  useLayoutEffect(() => {
    if (prev.current === routeKey) return;
    prev.current = routeKey;
    const el = ref.current;
    if (!el || typeof el.animate !== 'function' || prefersReducedMotion()) return;
    const anim = el.animate(ENTER, { duration: 220, easing: 'cubic-bezier(0.22, 0.61, 0.36, 1)' });
    return () => anim.cancel();
  }, [ref, routeKey]);

  return reduced ? 'off' : 'on';
}
