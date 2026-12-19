import { createContext, useContext } from 'react';
import type { EventT, Me } from '../api/types';

export const MeContext = createContext<{ me: Me; refresh: () => void } | null>(null);
export function useMe() {
  const c = useContext(MeContext);
  if (!c) throw new Error('MeContext missing');
  return c;
}

export type EventCtx = {
  event: EventT;
  reload: () => Promise<EventT | null>;
  setEvent: (e: EventT) => void;
  alerts: { failed: number; refresh: () => void };
};
export const EventContext = createContext<EventCtx | null>(null);
export function useEventCtx(): EventCtx {
  const c = useContext(EventContext);
  if (!c) throw new Error('EventContext missing');
  return c;
}

export const LAST_EVENT_KEY = 'saig24.lastEvent';
export const DEMO_KEY = 'saig24.demo';
