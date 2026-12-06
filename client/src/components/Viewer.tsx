import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from '../services/api';
import { loadPdf, PageRenderer } from '../lib/pdf';
import { player, TONES, type PlayEvent, type Tone } from '../lib/audio';
import { queueLabel, type NoteInfo, type PageAnalysis, type PageAnalysisOk, type Piece, type PieceAnalysis } from '../types';
import { Icon } from './Icon';

const TOP_BAR = 48;
const HOLD_MS = 450;
const MOVE_SLOP = 12; // px a finger may drift before a press becomes a swipe
const SWIPE_MIN = 50;
const EDGE_ZONE = 0.22; // fraction of the stage width that turns pages on tap
const HIT_RADIUS = 28; // tenths of a staff space (fingers are much bigger than note heads)
const DEFAULT_BPM = 80;

interface Props {
  name: string;
  onBack: () => void;
}

/** A point on the music, used to order selection ends. */
interface Spot {
  slot: number; // index among the pages on screen
  system: number;
  x: number;
}

interface Selection {
  a: Spot;
  b: Spot;
  /** Everything on screen: played, but not drawn as a highlight. */
  whole?: boolean;
}

interface Popover {
  slot: number;
  noteId: number;
}

type Gesture =
  | { mode: 'idle' }
  | { mode: 'pending' | 'swipe'; id: number; x: number; y: number; timer: number }
  | { mode: 'select'; id: number; anchor: Spot };

const isOk = (p: PageAnalysis | null | undefined): p is PageAnalysisOk => !!p && p.outcome === 'ok';

const before = (p: Spot, q: Spot) =>
  p.slot !== q.slot ? p.slot < q.slot : p.system !== q.system ? p.system < q.system : p.x <= q.x;

function systemAt(page: PageAnalysisOk, fy: number): number {
  let best = 0;
  let bestDist = Infinity;
  page.systems.forEach((s, i) => {
    const d = fy < s.top ? s.top - fy : fy > s.bottom ? fy - s.bottom : 0;
    if (d < bestDist) {
      bestDist = d;
      best = i;
    }
  });
  return best;
}

export default function Viewer({ name, onBack }: Props) {
  const [piece, setPiece] = useState<Piece | null>(null);
  const [renderer, setRenderer] = useState<PageRenderer | null>(null);
  const [numPages, setNumPages] = useState(0);
  const [aspect, setAspect] = useState(1.294);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<PieceAnalysis | null>(null);
  const [page, setPage] = useState(1);
  const [viewport, setViewport] = useState({ w: window.innerWidth, h: window.innerHeight });
  const [selection, setSelection] = useState<Selection | null>(null);
  const [popover, setPopover] = useState<Popover | null>(null);
  const [active, setActive] = useState<Set<string>>(new Set());
  const [playing, setPlaying] = useState(false);
  const [bpm, setBpm] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [tone, setTone] = useState<Tone>(player.tone);

  const stageRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<(HTMLDivElement | null)[]>([]);
  const gesture = useRef<Gesture>({ mode: 'idle' });

  // --- loading ----------------------------------------------------------

  useEffect(() => {
    let cancelled = false;
    loadPdf(api.pdfUrl(name))
      .then(async (doc) => {
        if (cancelled) return;
        const r = new PageRenderer(doc);
        setAspect(await r.aspect(1));
        setNumPages(doc.numPages);
        setRenderer(r);
      })
      .catch((err) => !cancelled && setLoadError(String(err)));
    return () => {
      cancelled = true;
      player.stop();
    };
  }, [name]);

  useEffect(() => {
    let timer = 0;
    let cancelled = false;
    const poll = async () => {
      try {
        const a = await api.analysis(name);
        if (cancelled) return;
        setAnalysis(a);
        if (a.state === 'queued' || a.state === 'processing' || a.state === 'pending') {
          timer = window.setTimeout(poll, 5000);
        }
      } catch (err) {
        if (!cancelled) setToast(`Could not load note data: ${err}`);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [name]);

  useEffect(() => {
    api.piece(name).then(setPiece, (err) => setToast(`Could not load details: ${err}`));
  }, [name]);

  const toggleStar = async () => {
    if (!piece) return;
    const next = !piece.starred;
    setPiece({ ...piece, starred: next });
    try {
      setPiece(await api.update(name, { starred: next }));
    } catch (err) {
      setPiece({ ...piece, starred: !next });
      setToast(`Could not update star: ${err}`);
    }
  };

  useEffect(() => {
    const onResize = () => setViewport({ w: window.innerWidth, h: window.innerHeight });
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3000);
    return () => clearTimeout(t);
  }, [toast]);

  // --- layout -----------------------------------------------------------

  const { spread, pageW, pageH } = useMemo(() => {
    const W = viewport.w;
    const H = viewport.h - TOP_BAR;
    const one = Math.min(W, H / aspect);
    const two = Math.min(W / 2, H / aspect);
    const s = W > H && two >= one * 0.85 && numPages > 1 ? 2 : 1;
    const w = Math.floor(s === 2 ? two : one);
    return { spread: s, pageW: w, pageH: Math.floor(w * aspect) };
  }, [viewport, aspect, numPages]);

  // Keep the first page of a spread aligned when the layout changes.
  const shown = useMemo(() => {
    const pages: number[] = [];
    for (let n = page; n < page + spread && n <= numPages; n++) pages.push(n);
    return pages;
  }, [page, spread, numPages]);

  const pageData = useCallback(
    (n: number): PageAnalysis | null => (analysis ? analysis.pages[n - 1] ?? null : null),
    [analysis],
  );

  // Fetch the piano samples ahead of the first note.
  useEffect(() => {
    player.load().catch((err) => setToast(`Could not load piano sounds: ${err}`));
  }, [tone]);

  /** Sound notes now; a failure to load samples was already reported by the load effect. */
  const strike = useCallback((midis: number[], duration?: number) => {
    player.strike(midis, duration).catch(() => {});
  }, []);

  // Score tempo from the first page that has one.
  const scoreTempo = useMemo(() => {
    for (const p of analysis?.pages ?? []) if (isOk(p) && p.tempo) return p.tempo;
    return null;
  }, [analysis]);
  const tempo = bpm ?? scoreTempo ?? DEFAULT_BPM;

  // --- navigation -------------------------------------------------------

  const clearOverlays = useCallback(() => {
    player.stop();
    setPlaying(false);
    setActive(new Set());
    setSelection(null);
    setPopover(null);
  }, []);

  const go = useCallback(
    (delta: number) => {
      setPage((p) => {
        const next = Math.min(Math.max(1, p + delta * spread), Math.max(1, numPages));
        if (next !== p) clearOverlays();
        return next;
      });
    },
    [spread, numPages, clearOverlays],
  );

  // Keyboard: arrows turn pages (page-turner pedals send these too);
  // Space plays the selected passage, or the pages on screen from the top.
  const keyActions = useRef({ go, clearOverlays, togglePlay: () => {} });
  keyActions.current.go = go;
  keyActions.current.clearOverlays = clearOverlays;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const k = keyActions.current;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        e.preventDefault();
        k.go(1);
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        e.preventDefault();
        k.go(-1);
      } else if (e.key === ' ') {
        e.preventDefault();
        if (!e.repeat) k.togglePlay();
      } else if (e.key === 'Escape') {
        k.clearOverlays();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Pre-render the next and previous spreads.
  useEffect(() => {
    if (!renderer) return;
    for (let n = page - spread; n < page + 2 * spread; n++) {
      if (n >= 1 && n <= numPages) void renderer.render(n, pageW);
    }
  }, [renderer, page, spread, numPages, pageW]);

  // --- hit testing ------------------------------------------------------

  /** Locate a client point on one of the pages on screen. */
  const locate = useCallback(
    (clientX: number, clientY: number) => {
      let slot = 0;
      let bestDist = Infinity;
      pageRefs.current.forEach((el, i) => {
        if (!el || i >= shown.length) return;
        const r = el.getBoundingClientRect();
        const d = clientX < r.left ? r.left - clientX : clientX > r.right ? clientX - r.right : 0;
        if (d < bestDist) {
          bestDist = d;
          slot = i;
        }
      });
      const el = pageRefs.current[slot];
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return {
        slot,
        fx: Math.min(Math.max((clientX - r.left) / r.width, 0), 1),
        fy: Math.min(Math.max((clientY - r.top) / r.height, 0), 1),
      };
    },
    [shown.length],
  );

  const spotAt = useCallback(
    (clientX: number, clientY: number): Spot | null => {
      const loc = locate(clientX, clientY);
      if (!loc) return null;
      const data = pageData(shown[loc.slot]);
      if (!isOk(data) || data.systems.length === 0) return null;
      return { slot: loc.slot, system: systemAt(data, loc.fy), x: loc.fx };
    },
    [locate, pageData, shown],
  );

  const noteAt = useCallback(
    (slot: number, fx: number, fy: number): NoteInfo | null => {
      const data = pageData(shown[slot]);
      if (!isOk(data)) return null;
      const { width_tenths: sw, height_tenths: sh } = data.sheet;
      let best: NoteInfo | null = null;
      let bestDist = HIT_RADIUS;
      for (const n of data.notes) {
        const d = Math.hypot((fx - n.x) * sw, (fy - n.y) * sh);
        if (d < bestDist) {
          bestDist = d;
          best = n;
        }
      }
      return best;
    },
    [pageData, shown],
  );

  const pageProblem = useCallback(
    (n: number): string | null => {
      if (!analysis) return 'Note data is still loading';
      if (analysis.state === 'disabled') return 'Note recognition is not set up on the server';
      const data = analysis.pages[n - 1];
      if (!data) return analysis.state === 'failed' ? `Note recognition failed: ${analysis.error}` : 'Still reading the notes on this page…';
      if (data.outcome === 'no_music') return 'No music was found on this page';
      if (data.outcome === 'error') return `The notes on this page could not be read (${data.error})`;
      return null;
    },
    [analysis],
  );

  // --- playback ---------------------------------------------------------

  const selectedNotes = useCallback(
    (sel: Selection) => {
      const [a, b] = before(sel.a, sel.b) ? [sel.a, sel.b] : [sel.b, sel.a];
      const out: { slot: number; note: NoteInfo }[] = [];
      shown.forEach((n, slot) => {
        const data = pageData(n);
        if (!isOk(data)) return;
        for (const note of data.notes) {
          const s = { slot, system: note.system, x: note.x };
          if (before(a, s) && before(s, b)) out.push({ slot, note });
        }
      });
      return out;
    },
    [shown, pageData],
  );

  const playSelection = useCallback(
    (sel: Selection) => {
      // Quarter-note offset of each page on screen from the first one.
      const offsets: number[] = [];
      let acc = 0;
      shown.forEach((n) => {
        offsets.push(acc);
        const data = pageData(n);
        acc += isOk(data) ? data.beats : 0;
      });
      const notes = selectedNotes(sel).filter(({ note }) => !note.grace && note.tied_from === null);
      if (notes.length === 0) {
        setToast('No notes in that passage');
        return;
      }
      const at = (slot: number, n: NoteInfo) => offsets[slot] + n.onset;
      const first = Math.min(...notes.map(({ slot, note }) => at(slot, note)));
      const spq = 60 / tempo;
      const events: PlayEvent[] = notes.map(({ slot, note }) => ({
        id: `${slot}:${note.id}`,
        midi: note.midi,
        start: (at(slot, note) - first) * spq,
        duration: note.duration * spq,
      }));
      setPlaying(true);
      player
        .play(events, setActive, () => {
          setPlaying(false);
          setActive(new Set());
        })
        .catch((err) => setToast(`Could not load piano sounds: ${err}`));
    },
    [shown, pageData, selectedNotes, tempo],
  );

  const stopPlayback = useCallback(() => {
    player.stop();
    setPlaying(false);
    setActive(new Set());
  }, []);

  keyActions.current.togglePlay = () => {
    if (playing) return stopPlayback();
    player.unlock();
    const sel: Selection = selection ?? {
      a: { slot: 0, system: 0, x: 0 },
      b: { slot: shown.length - 1, system: Number.MAX_SAFE_INTEGER, x: 1 },
      whole: true,
    };
    setPopover(null);
    setSelection(sel);
    playSelection(sel);
  };

  // --- gestures ---------------------------------------------------------

  const onPointerDown = (e: React.PointerEvent) => {
    if (!e.isPrimary || (e.target as HTMLElement).closest('[data-ui]')) return;
    player.unlock();
    stageRef.current?.setPointerCapture(e.pointerId);
    const { clientX, clientY, pointerId } = e;
    const timer = window.setTimeout(() => {
      const g = gesture.current;
      if (g.mode === 'pending' && g.id === pointerId) startSelection(pointerId, clientX, clientY);
    }, HOLD_MS);
    gesture.current = { mode: 'pending', id: pointerId, x: clientX, y: clientY, timer };
  };

  /** Begin selecting a passage at a point (after a hold, or a mouse drag). */
  const startSelection = (pointerId: number, clientX: number, clientY: number): boolean => {
    const anchor = spotAt(clientX, clientY);
    if (!anchor) {
      const loc = locate(clientX, clientY);
      setToast((loc && pageProblem(shown[loc.slot])) || 'No music here to select');
      gesture.current = { mode: 'idle' };
      return false;
    }
    player.stop();
    setPlaying(false);
    setPopover(null);
    setSelection({ a: anchor, b: anchor });
    navigator.vibrate?.(10);
    gesture.current = { mode: 'select', id: pointerId, anchor };
    return true;
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const g = gesture.current;
    if (g.mode === 'idle' || g.id !== e.pointerId) return;
    if (g.mode === 'pending' && Math.hypot(e.clientX - g.x, e.clientY - g.y) > MOVE_SLOP) {
      clearTimeout(g.timer);
      if (e.pointerType === 'mouse') {
        // A mouse never swipes: dragging selects a passage straight away.
        if (startSelection(g.id, g.x, g.y)) {
          const spot = spotAt(e.clientX, e.clientY);
          const anchor = (gesture.current as { anchor: Spot }).anchor;
          if (spot) setSelection({ a: anchor, b: spot });
        }
      } else {
        gesture.current = { ...g, mode: 'swipe' };
      }
    } else if (g.mode === 'select') {
      const spot = spotAt(e.clientX, e.clientY);
      if (spot) setSelection({ a: g.anchor, b: spot });
    }
  };

  const onPointerUp = (e: React.PointerEvent) => {
    const g = gesture.current;
    if (g.mode === 'idle' || g.id !== e.pointerId) return;
    gesture.current = { mode: 'idle' };

    if (g.mode === 'select') {
      const spot = spotAt(e.clientX, e.clientY);
      const sel = { a: g.anchor, b: spot ?? g.anchor };
      setSelection(sel);
      playSelection(sel);
      return;
    }

    clearTimeout(g.timer);
    const dx = e.clientX - g.x;
    const dy = e.clientY - g.y;
    if (g.mode === 'swipe') {
      if (Math.abs(dx) > SWIPE_MIN && Math.abs(dx) > Math.abs(dy)) go(dx < 0 ? 1 : -1);
      return;
    }

    // A tap.
    const loc = locate(e.clientX, e.clientY);
    const note = loc && noteAt(loc.slot, loc.fx, loc.fy);
    if (loc && note) {
      setPopover({ slot: loc.slot, noteId: note.id });
      strike([note.midi]);
      return;
    }
    if (popover || selection) {
      if (!playing) setSelection(null);
      setPopover(null);
      return;
    }
    const stage = stageRef.current?.getBoundingClientRect();
    if (stage) {
      const rel = (e.clientX - stage.left) / stage.width;
      if (rel < EDGE_ZONE) return go(-1);
      if (rel > 1 - EDGE_ZONE) return go(1);
    }
    if (loc) {
      const problem = pageProblem(shown[loc.slot]);
      if (problem) setToast(problem);
    }
  };

  const onPointerCancel = () => {
    const g = gesture.current;
    if (g.mode === 'pending' || g.mode === 'swipe') clearTimeout(g.timer);
    gesture.current = { mode: 'idle' };
  };

  // --- render -----------------------------------------------------------

  const statusLabel = (() => {
    if (!analysis) return null;
    switch (analysis.state) {
      case 'disabled':
        return 'Note recognition off';
      case 'pending':
      case 'queued':
        return `Notes: ${queueLabel(analysis)}`;
      case 'processing':
        return `Reading notes ${analysis.pages_done}/${analysis.pages_total}`;
      case 'failed':
        return 'Note reading failed';
      case 'done':
        return null;
    }
  })();

  const popoverNote = popover ? (() => {
    const data = pageData(shown[popover.slot]);
    if (!isOk(data)) return null;
    const note = data.notes.find((n) => n.id === popover.noteId);
    if (!note) return null;
    return { data, note, chord: note.chord === null ? null : data.chords[note.chord] };
  })() : null;

  const pageLabel = shown.length > 1 ? `${shown[0]}–${shown[shown.length - 1]}` : `${page}`;

  return (
    <div className="viewer">
      <header className="topbar" data-ui>
        <button className="topbar-back" onClick={onBack} aria-label="Back to library">
          <Icon name="chevron-left" size={20} />
          <span>Library</span>
        </button>
        <div className="topbar-title">
          <div className="topbar-name">{piece ? piece.title : ''}</div>
          {piece && (piece.composer || piece.arranger) && (
            <div className="topbar-composer">
              {piece.composer}
              {piece.arranger && ` · arr. ${piece.arranger}`}
            </div>
          )}
        </div>
        {statusLabel && <span className="badge badge-orange">{statusLabel}</span>}
        <div className="topbar-page">{numPages ? `${pageLabel} / ${numPages}` : ''}</div>
        <button
          className={`star-btn ${piece?.starred ? 'on' : ''}`}
          onClick={toggleStar}
          disabled={!piece}
          aria-label={piece?.starred ? 'Unstar' : 'Star'}
          aria-pressed={!!piece?.starred}
        >
          <Icon name={piece?.starred ? 'star-filled' : 'star'} size={20} />
        </button>
      </header>

      <div
        ref={stageRef}
        className="stage"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        onContextMenu={(e) => e.preventDefault()}
      >
        {loadError && <div className="viewer-message">Could not open this PDF: {loadError}</div>}
        {!loadError && !renderer && <div className="viewer-message">Opening…</div>}
        {renderer &&
          shown.map((n, slot) => (
            <div
              key={n}
              ref={(el) => {
                pageRefs.current[slot] = el;
              }}
              className="page"
              style={{ width: pageW, height: pageH }}
            >
              <PageCanvas renderer={renderer} page={n} width={pageW} />
              <Overlay
                data={pageData(n)}
                slot={slot}
                width={pageW}
                height={pageH}
                selection={selection}
                active={active}
                popover={popover?.slot === slot ? popoverNote : null}
              />
            </div>
          ))}

        {popoverNote && popover && (
          <NotePopover
            anchor={pageRefs.current[popover.slot]}
            stage={stageRef.current}
            info={popoverNote}
            onPick={(id) => {
              const n = popoverNote.data.notes.find((x) => x.id === id);
              if (n) {
                setPopover({ slot: popover.slot, noteId: id });
                strike([n.midi]);
              }
            }}
            onPlayChord={(midis) => strike(midis, 1.4)}
            onClose={() => setPopover(null)}
          />
        )}
      </div>

      {selection && (
        <div className="playbar" data-ui>
          <button className="btn btn-primary playbar-main" onClick={(e) => {
              e.currentTarget.blur(); // keep Space for the keyboard shortcut
              if (playing) stopPlayback();
              else playSelection(selection);
            }}>
            <Icon name={playing ? 'stop' : 'play'} size={14} /> {playing ? 'Stop' : 'Play'}
          </button>
          <div className="tempo">
            <button className="btn-icon" onClick={() => setBpm(Math.max(20, tempo - 5))} aria-label="Slower">
              <Icon name="minus" size={16} />
            </button>
            <span>♩ = {tempo}</span>
            <button className="btn-icon" onClick={() => setBpm(Math.min(240, tempo + 5))} aria-label="Faster">
              <Icon name="plus" size={16} />
            </button>
          </div>
          <select
            className="tone-select"
            value={tone}
            aria-label="Sound"
            onChange={(e) => {
              const t = e.target.value as Tone;
              player.setTone(t);
              setTone(t);
              e.currentTarget.blur(); // keep Space for the keyboard shortcut
            }}
          >
            {TONES.map((t) => (
              <option key={t.id} value={t.id}>{t.label}</option>
            ))}
          </select>
          <button className="btn-icon" onClick={clearOverlays} aria-label="Clear selection">
            <Icon name="x" size={18} />
          </button>
        </div>
      )}

      {toast && <div className="toast" data-ui>{toast}</div>}
    </div>
  );
}

// --- page canvas ----------------------------------------------------------

function PageCanvas({ renderer, page, width }: { renderer: PageRenderer; page: number; width: number }) {
  const holder = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    let cancelled = false;
    renderer.render(page, width).then((canvas) => {
      if (cancelled || !holder.current) return;
      canvas.className = 'page-canvas';
      holder.current.replaceChildren(canvas);
    });
    return () => {
      cancelled = true;
    };
  }, [renderer, page, width]);
  return <div ref={holder} className="page-canvas-holder" />;
}

// --- overlay --------------------------------------------------------------

interface OverlayProps {
  data: PageAnalysis | null;
  slot: number;
  width: number;
  height: number;
  selection: Selection | null;
  active: Set<string>;
  popover: { note: NoteInfo; chord: { note_ids: number[] } | null } | null;
}

function Overlay({ data, slot, width, height, selection, active, popover }: OverlayProps) {
  if (!isOk(data)) return null;
  const space = (10 / data.sheet.width_tenths) * width; // one staff space in px
  const X = (f: number) => f * width;
  const Y = (f: number) => f * height;

  const bands: { x: number; y: number; w: number; h: number }[] = [];
  if (selection && !selection.whole) {
    const [a, b] = before(selection.a, selection.b) ? [selection.a, selection.b] : [selection.b, selection.a];
    data.systems.forEach((s, i) => {
      const afterStart = a.slot < slot || (a.slot === slot && a.system <= i);
      const beforeEnd = b.slot > slot || (b.slot === slot && b.system >= i);
      if (!afterStart || !beforeEnd) return;
      const x0 = a.slot === slot && a.system === i ? a.x : s.left;
      const x1 = b.slot === slot && b.system === i ? b.x : s.right;
      bands.push({ x: X(x0), y: Y(s.top) - space * 2, w: Math.max(X(x1) - X(x0), 2), h: Y(s.bottom) - Y(s.top) + space * 4 });
    });
  }

  const chordIds = new Set(popover?.chord?.note_ids ?? []);
  return (
    <svg className="overlay" width={width} height={height}>
      {bands.map((b, i) => (
        <rect key={i} x={b.x} y={b.y} width={b.w} height={b.h} rx={space} className="sel-band" />
      ))}
      {data.notes.map((n) => {
        const isActive = active.has(`${slot}:${n.id}`);
        const isPicked = popover?.note.id === n.id;
        const inChord = !isPicked && chordIds.has(n.id);
        if (!isActive && !isPicked && !inChord) return null;
        return (
          <circle
            key={n.id}
            cx={X(n.x)}
            cy={Y(n.y)}
            r={space * (isPicked ? 1.1 : 0.85)}
            className={isActive ? 'note-active' : isPicked ? 'note-picked' : 'note-chord'}
          />
        );
      })}
    </svg>
  );
}

// --- note popover ---------------------------------------------------------

interface PopoverInfo {
  data: PageAnalysisOk;
  note: NoteInfo;
  chord: { symbol: string; name: string; kind: string; note_ids: number[] } | null;
}

function NotePopover({
  anchor,
  stage,
  info,
  onPick,
  onPlayChord,
  onClose,
}: {
  anchor: HTMLDivElement | null;
  stage: HTMLDivElement | null;
  info: PopoverInfo;
  onPick: (id: number) => void;
  onPlayChord: (midis: number[]) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const { note, chord, data } = info;

  useLayoutEffect(() => {
    if (!anchor || !stage || !ref.current) return;
    const a = anchor.getBoundingClientRect();
    const s = stage.getBoundingClientRect();
    const box = ref.current.getBoundingClientRect();
    const nx = a.left - s.left + note.x * a.width;
    const ny = a.top - s.top + note.y * a.height;
    const gap = 36;
    let top = ny - box.height - gap;
    if (top < 8) top = ny + gap;
    const left = Math.min(Math.max(nx - box.width / 2, 8), s.width - box.width - 8);
    setPos({ left, top: Math.min(top, s.height - box.height - 8) });
  }, [anchor, stage, note, chord]);

  // Chord members, one button per distinct pitch, lowest first.
  const members = chord
    ? Array.from(
        new Map(
          chord.note_ids
            .map((id) => data.notes.find((n) => n.id === id))
            .filter((n): n is NoteInfo => !!n)
            .sort((p, q) => p.midi - q.midi)
            .map((n) => [n.midi, n] as const),
        ).values(),
      )
    : [];

  return (
    <div
      ref={ref}
      className="popover"
      data-ui
      style={pos ? { left: pos.left, top: pos.top } : { visibility: 'hidden', left: 0, top: 0 }}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <button className="btn-icon popover-close" onClick={onClose} aria-label="Close">
        <Icon name="x" size={16} />
      </button>
      <div className="popover-note">{note.name}</div>
      <div className="popover-meta">
        Measure {note.measure}
        {note.tied_from !== null && ' · tied'}
        {note.grace && ' · grace note'}
      </div>
      {chord && (
        <div className="popover-chord">
          <div className="popover-chord-symbol">{chord.symbol}</div>
          <div className="popover-chord-name">{chord.name}</div>
          <div className="popover-members">
            {members.map((m) => (
              <button
                key={m.midi}
                className={m.midi === note.midi ? 'member current' : 'member'}
                onClick={() => onPick(m.id)}
              >
                {m.name}
              </button>
            ))}
          </div>
          <button className="btn btn-secondary popover-play" onClick={() => onPlayChord(members.map((m) => m.midi))}>
            <Icon name="play" size={12} /> Play {chord.kind === 'interval' ? 'interval' : 'chord'}
          </button>
        </div>
      )}
    </div>
  );
}
