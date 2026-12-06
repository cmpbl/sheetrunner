import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFDocumentProxy } from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';

// The legacy build carries polyfills for older iPadOS Safari.
pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

export type { PDFDocumentProxy };

export function loadPdf(url: string): Promise<PDFDocumentProxy> {
  return pdfjs.getDocument({ url }).promise;
}

/**
 * Renders pages to canvases at a given CSS size and keeps a few around so
 * turning to an adjacent page is instant.
 */
export class PageRenderer {
  private cache = new Map<string, Promise<HTMLCanvasElement>>();
  private order: string[] = [];

  constructor(private doc: PDFDocumentProxy, private keep = 8) {}

  /** Page aspect ratio (height / width) of page `n` (1-based). */
  async aspect(n: number): Promise<number> {
    const page = await this.doc.getPage(n);
    const vp = page.getViewport({ scale: 1 });
    return vp.height / vp.width;
  }

  render(n: number, cssWidth: number): Promise<HTMLCanvasElement> {
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    const key = `${n}@${Math.round(cssWidth * dpr)}`;
    const hit = this.cache.get(key);
    if (hit) return hit;

    const job = (async () => {
      const page = await this.doc.getPage(n);
      const base = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: (cssWidth * dpr) / base.width });
      const canvas = document.createElement('canvas');
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      const context = canvas.getContext('2d');
      if (!context) throw new Error('Canvas 2D context unavailable');
      await page.render({ canvasContext: context, viewport }).promise;
      return canvas;
    })();
    job.catch(() => this.cache.delete(key));

    this.cache.set(key, job);
    this.order.push(key);
    while (this.order.length > this.keep) {
      const old = this.order.shift();
      if (old) this.cache.delete(old);
    }
    return job;
  }
}
