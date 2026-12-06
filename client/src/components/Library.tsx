import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../services/api';
import { queueLabel, type Piece } from '../types';
import { Icon } from './Icon';

interface Props {
  onOpen: (piece: Piece) => void;
}

/** 'all', 'starred', or a composer name ('' = no composer). */
type Filter = { kind: 'all' } | { kind: 'starred' } | { kind: 'composer'; name: string };

const NO_COMPOSER = 'No composer';

function analysisBadge(p: Piece): { text: string; cls: string } | null {
  const a = p.analysis;
  switch (a.state) {
    case 'done':
      return null;
    case 'processing':
      return { text: `Reading ${a.pages_done}/${a.pages_total}`, cls: 'badge-orange' };
    case 'queued':
    case 'pending':
      return { text: queueLabel(a), cls: 'badge-gray' };
    case 'failed':
      return { text: 'Notes failed', cls: 'badge-red' };
    case 'disabled':
      return { text: 'Notes off', cls: 'badge-gray' };
  }
}

const byTitle = (a: Piece, b: Piece) => a.title.localeCompare(b.title, undefined, { numeric: true });

export default function Library({ onOpen }: Props) {
  const [pieces, setPieces] = useState<Piece[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState<string[]>([]);
  const [filter, setFilter] = useState<Filter>({ kind: 'all' });
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState<Piece | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      setPieces(await api.pieces());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll while any piece is still being read.
  const busy = pieces?.some((p) => ['pending', 'queued', 'processing'].includes(p.analysis.state));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, [busy, refresh]);

  const upload = async (files: FileList | File[]) => {
    const list = Array.from(files).filter((f) => f.name.toLowerCase().endsWith('.pdf'));
    if (list.length === 0) {
      setError('Choose PDF files to upload');
      return;
    }
    const failures: string[] = [];
    for (const f of list) {
      setUploading((u) => [...u, f.name]);
      try {
        await api.upload(f);
      } catch (err) {
        failures.push(`${f.name}: ${err instanceof Error ? err.message : err}`);
      } finally {
        setUploading((u) => u.filter((n) => n !== f.name));
      }
    }
    await refresh();
    if (failures.length) setError(failures.join('\n'));
  };

  const toggleStar = async (p: Piece) => {
    setPieces((all) => all?.map((x) => (x.name === p.name ? { ...x, starred: !p.starred } : x)) ?? null);
    try {
      await api.update(p.name, { starred: !p.starred });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      await refresh();
    }
  };

  const composers = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of pieces ?? []) counts.set(p.composer, (counts.get(p.composer) ?? 0) + 1);
    return [...counts.entries()].sort(([a], [b]) => (a === '' ? 1 : b === '' ? -1 : a.localeCompare(b)));
  }, [pieces]);

  const starredCount = pieces?.filter((p) => p.starred).length ?? 0;

  // Visible pieces, grouped by composer.
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const visible = (pieces ?? []).filter((p) => {
      if (filter.kind === 'starred' && !p.starred) return false;
      if (filter.kind === 'composer' && p.composer !== filter.name) return false;
      if (!q) return true;
      return [p.title, p.composer, p.arranger, p.name].some((s) => s.toLowerCase().includes(q));
    });
    const map = new Map<string, Piece[]>();
    for (const p of visible) map.set(p.composer, [...(map.get(p.composer) ?? []), p]);
    return [...map.entries()]
      .sort(([a], [b]) => (a === '' ? 1 : b === '' ? -1 : a.localeCompare(b)))
      .map(([composer, list]) => ({ composer, list: list.sort(byTitle) }));
  }, [pieces, filter, query]);

  const isActive = (f: Filter) =>
    f.kind === filter.kind && (f.kind !== 'composer' || (filter.kind === 'composer' && f.name === filter.name));

  const navItems: { filter: Filter; label: string; count: number; icon?: 'library' | 'star' }[] = [
    { filter: { kind: 'all' }, label: 'All scores', count: pieces?.length ?? 0, icon: 'library' },
    { filter: { kind: 'starred' }, label: 'Starred', count: starredCount, icon: 'star' },
  ];

  const heading =
    filter.kind === 'all' ? 'Library' : filter.kind === 'starred' ? 'Starred' : filter.name || NO_COMPOSER;

  return (
    <div
      className={`app-layout${dragging ? ' dragging' : ''}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        void upload(e.dataTransfer.files);
      }}
    >
      <aside className="sidebar">
        <nav className="sidebar-nav">
          {navItems.map((n) => (
            <button key={n.label} className={`nav-item ${isActive(n.filter) ? 'active' : ''}`} onClick={() => setFilter(n.filter)}>
              {n.icon && <Icon name={n.icon} size={14} />}
              <span className="nav-label">{n.label}</span>
              <span className="nav-count">{n.count}</span>
            </button>
          ))}
          <div className="nav-group-header">Composers</div>
          {composers.map(([name, count]) => {
            const f: Filter = { kind: 'composer', name };
            return (
              <button key={name || '-'} className={`nav-item nav-item-child ${isActive(f) ? 'active' : ''}`} onClick={() => setFilter(f)}>
                <span className="nav-label">{name || NO_COMPOSER}</span>
                <span className="nav-count">{count}</span>
              </button>
            );
          })}
        </nav>
      </aside>

      <main className="main-content">
        <div className="page-header">
          <h1>{heading}</h1>
          <div className="actions">
            <button className="btn btn-primary" onClick={() => fileInput.current?.click()}>
              <Icon name="upload" size={14} /> Upload
            </button>
            <input
              ref={fileInput}
              type="file"
              accept="application/pdf,.pdf"
              multiple
              hidden
              onChange={(e) => {
                if (e.target.files) void upload(e.target.files);
                e.target.value = '';
              }}
            />
          </div>
        </div>

        {/* Narrow screens: the sidebar's filters as chips. */}
        <div className="chip-bar">
          {navItems.map((n) => (
            <button key={n.label} className={`chip ${isActive(n.filter) ? 'active' : ''}`} onClick={() => setFilter(n.filter)}>
              {n.label} <span className="nav-count">{n.count}</span>
            </button>
          ))}
          {composers.map(([name, count]) => {
            const f: Filter = { kind: 'composer', name };
            return (
              <button key={name || '-'} className={`chip ${isActive(f) ? 'active' : ''}`} onClick={() => setFilter(f)}>
                {name || NO_COMPOSER} <span className="nav-count">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="filter-bar">
          <div className="search">
            <Icon name="search" size={14} />
            <input type="search" placeholder="Search title, composer, filename" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
        </div>

        {error && (
          <div className="error" onClick={() => setError(null)}>
            {error}
          </div>
        )}

        {uploading.map((n) => (
          <div key={n} className="piece-row uploading">
            <div className="piece-main">
              <div className="piece-title">{n}</div>
              <div className="piece-sub">Uploading…</div>
            </div>
          </div>
        ))}

        {pieces === null && !error && <div className="loading">Loading…</div>}
        {pieces?.length === 0 && uploading.length === 0 && (
          <div className="empty-state">No sheet music yet. Upload a PDF, or drop files here.</div>
        )}
        {pieces && pieces.length > 0 && groups.length === 0 && (
          <div className="empty-state">{filter.kind === 'starred' && !query ? 'Tap ☆ on a score to star it.' : 'Nothing matches.'}</div>
        )}

        {groups.map(({ composer, list }) => (
          <section key={composer || '-'} className="piece-group">
            {filter.kind !== 'composer' && <h3 className="group-header">{composer || NO_COMPOSER}</h3>}
            <ul className="piece-list">
              {list.map((p) => {
                const badge = analysisBadge(p);
                return (
                  <li key={p.name} className="piece-row">
                    <button
                      className={`star-btn ${p.starred ? 'on' : ''}`}
                      onClick={() => toggleStar(p)}
                      aria-label={p.starred ? 'Unstar' : 'Star'}
                      aria-pressed={p.starred}
                    >
                      <Icon name={p.starred ? 'star-filled' : 'star'} size={20} />
                    </button>
                    <button className="piece-main" onClick={() => onOpen(p)}>
                      <div className="piece-title">{p.title}</div>
                      <div className="piece-sub">
                        {p.composer || NO_COMPOSER}
                        {p.arranger && <> · arr. {p.arranger}</>}
                      </div>
                      <div className="piece-file">{p.name}</div>
                    </button>
                    <div className="piece-meta">
                      {badge && <span className={`badge ${badge.cls}`}>{badge.text}</span>}
                      <span className="piece-pages">{p.pages} pp</span>
                    </div>
                    <button className="btn-icon" onClick={() => setEditing(p)} aria-label="Edit details">
                      <Icon name="edit" size={18} />
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </main>

      {editing && (
        <EditPiece
          piece={editing}
          composers={composers.map(([c]) => c).filter(Boolean)}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            await refresh();
          }}
        />
      )}
    </div>
  );
}

// --- edit sheet -------------------------------------------------------------

function EditPiece({
  piece,
  composers,
  onClose,
  onSaved,
}: {
  piece: Piece;
  composers: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [composer, setComposer] = useState(piece.composer);
  const [arranger, setArranger] = useState(piece.arranger);
  const [title, setTitle] = useState(piece.title);
  const [filename, setFilename] = useState(piece.name);
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<unknown>) => {
    setSaving(true);
    setError(null);
    try {
      await action();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setSaving(false);
    }
  };

  const save = () =>
    run(() =>
      api.update(piece.name, {
        composer,
        arranger,
        title,
        ...(filename !== piece.name ? { filename } : {}),
      }),
    );

  return (
    <div className="modal-overlay" onClick={onClose}>
      <form
        className="modal"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div className="modal-head">
          <h2>Edit score</h2>
          <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
            <Icon name="x" size={18} />
          </button>
        </div>
        <div className="form-group">
          <label htmlFor="f-composer">Composer</label>
          <input id="f-composer" list="composer-list" value={composer} onChange={(e) => setComposer(e.target.value)} autoComplete="off" />
          <datalist id="composer-list">
            {composers.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </div>
        <div className="form-group">
          <label htmlFor="f-arranger">Arranger</label>
          <input id="f-arranger" value={arranger} onChange={(e) => setArranger(e.target.value)} placeholder="Optional" autoComplete="off" />
        </div>
        <div className="form-group">
          <label htmlFor="f-title">Title</label>
          <input id="f-title" value={title} onChange={(e) => setTitle(e.target.value)} required autoComplete="off" />
        </div>
        <div className="form-group">
          <label htmlFor="f-filename">Filename</label>
          <input id="f-filename" value={filename} onChange={(e) => setFilename(e.target.value)} required autoComplete="off" spellCheck={false} />
        </div>
        <div className="field-note">
          {piece.pages} pages · {(piece.size / 1024).toFixed(0)} KB · notes{' '}
          {piece.analysis.state === 'done' ? 'ready' : piece.analysis.state}
          {piece.analysis.error && ` (${piece.analysis.error})`}
        </div>

        {error && <div className="error">{error}</div>}

        <div className="form-actions spread">
          <div className="actions-left">
            <button
              type="button"
              className={`btn ${confirmDelete ? 'btn-danger' : 'btn-secondary'}`}
              disabled={saving}
              onClick={() => (confirmDelete ? run(() => api.remove(piece.name)) : setConfirmDelete(true))}
            >
              <Icon name="trash" size={14} /> {confirmDelete ? 'Tap again to delete' : 'Delete'}
            </button>
            {(piece.analysis.state === 'done' || piece.analysis.state === 'failed') && (
              <button type="button" className="btn btn-secondary" disabled={saving} onClick={() => run(() => api.reanalyze(piece.name))}>
                <Icon name="refresh" size={14} /> Re-read notes
              </button>
            )}
          </div>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            Save
          </button>
        </div>
      </form>
    </div>
  );
}
