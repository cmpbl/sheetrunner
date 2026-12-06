import type { Piece, PieceAnalysis } from '../types';

async function request<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      // body was not JSON; keep the status line
    }
    throw new Error(detail);
  }
  return res.json();
}

const piecePath = (name: string) => `/api/pieces/${encodeURIComponent(name)}`;

export const api = {
  status: () => request<{ note_recognition: boolean }>('/api/status'),
  pieces: () => request<Piece[]>('/api/pieces'),
  analysis: (name: string) => request<PieceAnalysis>(`${piecePath(name)}/analysis`),
  update: (name: string, changes: Partial<Pick<Piece, 'title' | 'composer' | 'arranger' | 'starred'>> & { filename?: string }) =>
    request<Piece>(piecePath(name), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(changes),
    }),
  piece: (name: string) => request<Piece[]>('/api/pieces').then((all) => all.find((p) => p.name === name) ?? null),
  remove: (name: string) => request<{ deleted: string }>(piecePath(name), { method: 'DELETE' }),
  reanalyze: (name: string) => request<Piece>(`${piecePath(name)}/reanalyze`, { method: 'POST' }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<Piece>('/api/pieces', { method: 'POST', body: fd });
  },
  pdfUrl: (name: string) => `${piecePath(name)}/pdf`,
};
