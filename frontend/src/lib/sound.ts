import type { IconName } from '../components/Icon';

/** Icon for a sound-archive category (presentation only). */
export const SOUND_ICON: Record<string, IconName> = { 脚步声: 'footprints', 门铃声: 'bell', 风声: 'wind' };
export const soundIcon = (c: string): IconName => SOUND_ICON[c] || 'mic';
