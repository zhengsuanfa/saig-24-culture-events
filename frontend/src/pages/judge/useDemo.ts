import { useCallback, useEffect, useState } from 'react';
import { api, auth } from '../../api/client';
import type { DemoSession } from '../../api/types';
import { DEMO_KEY } from '../../lib/context';

function readDemo(): DemoSession | null {
  try {
    const raw = localStorage.getItem(DEMO_KEY);
    return raw ? (JSON.parse(raw) as DemoSession) : null;
  } catch {
    return null;
  }
}

/** Demo session kept in localStorage; its demo-scoped token becomes the bearer on the judge page. */
export function useDemoSession() {
  const [demo, setDemoState] = useState<DemoSession | null>(() => readDemo());

  useEffect(() => {
    if (demo) auth.set(demo.token);
  }, [demo]);

  const setDemo = useCallback((d: DemoSession | null) => {
    if (d) {
      localStorage.setItem(DEMO_KEY, JSON.stringify(d));
      auth.set(d.token);
    } else {
      localStorage.removeItem(DEMO_KEY);
      auth.clear();
    }
    setDemoState(d);
  }, []);

  const create = useCallback(async () => {
    const d = await api.createDemo();
    setDemo(d);
    return d;
  }, [setDemo]);

  return { demo, setDemo, create };
}

export const MANUAL_KEY = 'saig24.judge.manual';
export type ManualVerdict = { verdict: 'pass' | 'fail' | 'blocked'; note: string; at: string };

export function readManual(): Record<string, ManualVerdict> {
  try {
    return JSON.parse(localStorage.getItem(MANUAL_KEY) || '{}');
  } catch {
    return {};
  }
}
