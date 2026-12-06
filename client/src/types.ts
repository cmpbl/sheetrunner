export type AnalysisState = 'disabled' | 'pending' | 'queued' | 'processing' | 'done' | 'failed';

export interface AnalysisStatus {
  state: AnalysisState;
  pages_done: number;
  pages_total: number;
  error: string | null;
  /** Pieces ahead of this one in the queue (0 = next); null unless queued. */
  ahead: number | null;
}

export interface Piece {
  name: string;
  title: string;
  composer: string;
  arranger: string;
  starred: boolean;
  size: number;
  pages: number;
  modified: number;
  analysis: AnalysisStatus;
}

/** Positions are fractions of the page (0..1, origin top-left). */
export interface NoteInfo {
  id: number;
  x: number;
  y: number;
  w: number;
  name: string;
  midi: number;
  part: number;
  staff: number;
  system: number;
  measure: string;
  /** Quarter notes from the start of the page. */
  onset: number;
  /** Quarter notes, extended through ties. */
  duration: number;
  grace: boolean;
  /** Set on the second half of a tie: drawn, but not struck again. */
  tied_from: number | null;
  chord: number | null;
}

export interface ChordInfo {
  kind: 'interval' | 'chord' | 'cluster';
  symbol: string;
  name: string;
  notes: string[];
  note_ids: number[];
}

export interface SystemInfo {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

export interface PageAnalysisOk {
  page: number;
  outcome: 'ok';
  sheet: { width_tenths: number; height_tenths: number };
  tempo: number | null;
  beats: number;
  systems: SystemInfo[];
  notes: NoteInfo[];
  chords: ChordInfo[];
}

export interface PageAnalysisOther {
  page: number;
  outcome: 'no_music' | 'error';
  error?: string;
}

export type PageAnalysis = PageAnalysisOk | PageAnalysisOther;

export interface PieceAnalysis extends AnalysisStatus {
  pages: (PageAnalysis | null)[];
}

/** Short queue label: "Up next", "3 ahead", or just "Queued" before the server knows. */
export function queueLabel(a: AnalysisStatus): string {
  if (a.ahead === null) return 'Queued';
  return a.ahead === 0 ? 'Up next' : `Queued · ${a.ahead} ahead`;
}
