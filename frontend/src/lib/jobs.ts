import { ApiError, download, waitJob } from '../api/client';
import type { Job, Material } from '../api/types';

export type DownloadInfo = { filename: string; sha256: string; size: number };

/** Wait for an export job, then download the produced material with the bearer token. */
export async function exportAndDownload(
  start: () => Promise<Job>,
  onProgress?: (j: Job) => void,
  signal?: AbortSignal,
  timeoutMs = 90000,
): Promise<{ material: Material; info: DownloadInfo; job: Job }> {
  const job0 = await start();
  onProgress?.(job0);
  const job = job0.status === 'succeeded' ? job0 : await waitJob(job0.id, onProgress, signal, timeoutMs);
  const material: Material | undefined = job.result?.material ?? (job.result?.download_url ? job.result : undefined);
  if (!material?.download_url) throw new ApiError(500, 'NO_ARTIFACT', '任务完成但没有返回可下载文件', '');
  const info = await download(material.download_url, material.filename);
  return { material, info, job };
}

/** a summary PDF may first ask the model for the review text (fallback to the labelled template on failure) */
export const MODEL_JOB_TIMEOUT_MS = 300000;

export const JOB_LABEL: Record<string, string> = { queued: '排队中', running: '进行中', succeeded: '已完成', failed: '失败', cancelled: '已取消' };

/** Job progress is 0–1 (tolerates 0–100). */
export const jobPct = (j: Job) => {
  const p = j.progress || 0;
  return Math.max(0, Math.min(100, p <= 1 ? p * 100 : p));
};
