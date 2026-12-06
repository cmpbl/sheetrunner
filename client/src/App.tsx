import { useEffect, useState } from 'react';
import Library from './components/Library';
import Viewer from './components/Viewer';

/** Routes: #/ (library) and #/piece/<filename> (viewer). */
function readRoute(): string | null {
  const m = window.location.hash.match(/^#\/piece\/(.+)$/);
  return m ? decodeURIComponent(m[1]) : null;
}

export default function App() {
  const [piece, setPiece] = useState<string | null>(readRoute());

  useEffect(() => {
    const onHash = () => setPiece(readRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  if (piece) {
    return (
      <Viewer
        key={piece}
        name={piece}
        onBack={() => {
          window.location.hash = '#/';
        }}
      />
    );
  }
  return (
    <Library
      onOpen={(p) => {
        window.location.hash = `#/piece/${encodeURIComponent(p.name)}`;
      }}
    />
  );
}
