/**
 * Playback through Web Audio, in one of several tones.
 *
 * The piano tones play recorded samples of a Yamaha C5 grand (the
 * Salamander Grand Piano, CC-BY 3.0, served from /samples/salamander),
 * one every minor third, repitched to the notes in between. "Synth" is a
 * small additive synth that needs nothing downloaded.
 *
 * iOS only lets audio start inside a user gesture, so call `unlock()` from
 * a touch/pointer handler before the first `play()`.
 */

export interface PlayEvent {
  id: string;
  midi: number;
  /** Seconds from the start of playback. */
  start: number;
  /** Seconds. */
  duration: number;
}

export type Tone = 'grand' | 'felt' | 'upright' | 'synth';

export const TONES: { id: Tone; label: string }[] = [
  { id: 'grand', label: 'Grand piano' },
  { id: 'felt', label: 'Felt piano' },
  { id: 'upright', label: 'Honky-tonk' },
  { id: 'synth', label: 'Synth' },
];

const DEFAULT_TONE: Tone = 'grand';
const TONE_KEY = 'sheetrunner_tone';

/** The tone this browser last chose (a per-device convenience). */
export function savedTone(): Tone {
  try {
    const stored = localStorage.getItem(TONE_KEY);
    const known = TONES.find((t) => t.id === stored);
    return known ? known.id : DEFAULT_TONE;
  } catch {
    return DEFAULT_TONE;
  }
}

function saveTone(tone: Tone) {
  try {
    localStorage.setItem(TONE_KEY, tone);
  } catch {
    // storage blocked (private browsing): the choice lasts for this visit
  }
}

interface ToneSettings {
  gain: number;
  /** Lowpass cutoff in Hz, or null for none. */
  lowpass: number | null;
  /** Detune in cents for a second, out-of-tune string (honky-tonk), or 0. */
  detune: number;
  /** Seconds for the damper to stop a note once it is released. */
  release: number;
  /** Reverb send, 0–1. */
  room: number;
}

const SETTINGS: Record<Exclude<Tone, 'synth'>, ToneSettings> = {
  grand: { gain: 0.7, lowpass: null, detune: 0, release: 0.12, room: 0.22 },
  felt: { gain: 0.95, lowpass: 1100, detune: 0, release: 0.3, room: 0.32 },
  upright: { gain: 0.45, lowpass: 5000, detune: 14, release: 0.08, room: 0.1 },
};

const SAMPLE_STEPS: [string, number][] = [['C', 0], ['Ds', 3], ['Fs', 6], ['A', 9]];
const SAMPLES: { name: string; midi: number }[] = [
  { name: 'A0', midi: 21 },
  ...[1, 2, 3, 4, 5, 6, 7].flatMap((octave) =>
    SAMPLE_STEPS.map(([step, semis]) => ({ name: `${step}${octave}`, midi: (octave + 1) * 12 + semis })),
  ),
  { name: 'C8', midi: 108 },
];

const frequency = (midi: number) => 440 * Math.pow(2, (midi - 69) / 12);

class Player {
  private ctx: AudioContext | null = null;
  private bus: GainNode | null = null;
  private sources: AudioScheduledSourceNode[] = [];
  private raf = 0;
  private reverb: AudioBuffer | null = null;
  private samples: Map<number, AudioBuffer> | null = null;
  private loading: Promise<void> | null = null;
  tone: Tone = savedTone();

  unlock(): AudioContext {
    if (!this.ctx) {
      const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new Ctor();
    }
    if (this.ctx.state !== 'running') void this.ctx.resume();
    return this.ctx;
  }

  setTone(tone: Tone) {
    this.tone = tone;
    saveTone(tone);
    // Reroute through a bus with this tone's room on the next note.
    if (this.bus) this.stop();
  }

  /** Download the piano samples once. Resolves at once for the synth. */
  load(): Promise<void> {
    if (this.tone === 'synth' || this.samples) return Promise.resolve();
    if (!this.loading) {
      // An offline context can decode before the user has tapped anything.
      const decoder = new OfflineAudioContext(1, 1, 44100);
      this.loading = Promise.all(
        SAMPLES.map(async ({ name, midi }) => {
          const res = await fetch(`/samples/salamander/${name}.mp3`);
          if (!res.ok) throw new Error(`Piano sample ${name}: HTTP ${res.status}`);
          return [midi, await decoder.decodeAudioData(await res.arrayBuffer())] as const;
        }),
      ).then(
        (decoded) => {
          this.samples = new Map(decoded);
        },
        (err) => {
          this.loading = null; // let the next attempt retry
          throw err;
        },
      );
    }
    return this.loading;
  }

  private roomImpulse(ctx: AudioContext): AudioBuffer {
    if (!this.reverb || this.reverb.sampleRate !== ctx.sampleRate) {
      // Decaying stereo noise: a plain, warm room about two seconds long.
      const seconds = 2.2;
      const length = Math.floor(ctx.sampleRate * seconds);
      const buffer = ctx.createBuffer(2, length, ctx.sampleRate);
      for (let ch = 0; ch < 2; ch++) {
        const data = buffer.getChannelData(ch);
        for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / length, 4);
      }
      this.reverb = buffer;
    }
    return this.reverb;
  }

  private freshBus(ctx: AudioContext): GainNode {
    const compressor = ctx.createDynamicsCompressor();
    compressor.threshold.value = -18;
    compressor.ratio.value = 4;
    compressor.connect(ctx.destination);
    const bus = ctx.createGain();
    bus.gain.value = 0.9;
    bus.connect(compressor);
    if (this.tone !== 'synth') {
      const convolver = ctx.createConvolver();
      convolver.buffer = this.roomImpulse(ctx);
      const wet = ctx.createGain();
      wet.gain.value = SETTINGS[this.tone].room;
      bus.connect(convolver);
      convolver.connect(wet);
      wet.connect(compressor);
    }
    return bus;
  }

  private voice(ctx: AudioContext, bus: GainNode, midi: number, at: number, duration: number) {
    if (this.tone === 'synth') this.synthVoice(ctx, bus, midi, at, duration);
    else this.sampleVoice(ctx, bus, SETTINGS[this.tone], midi, at, duration);
  }

  private sampleVoice(ctx: AudioContext, bus: GainNode, s: ToneSettings, midi: number, at: number, duration: number) {
    const samples = this.samples;
    if (!samples) throw new Error('Piano samples are not loaded');
    let nearest = SAMPLES[0].midi;
    for (const { midi: m } of SAMPLES) if (Math.abs(m - midi) < Math.abs(nearest - midi)) nearest = m;
    const buffer = samples.get(nearest)!;

    const amp = ctx.createGain();
    const end = at + Math.max(duration, 0.08);
    amp.gain.setValueAtTime(s.gain, at);
    amp.gain.setTargetAtTime(0, end, s.release);
    let input: AudioNode = amp;
    if (s.lowpass !== null) {
      const filter = ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = s.lowpass;
      filter.Q.value = 0.5;
      filter.connect(amp);
      input = filter;
    }
    amp.connect(bus);

    const strings = s.detune ? [-s.detune / 2, s.detune / 2] : [0];
    for (const cents of strings) {
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      src.playbackRate.value = Math.pow(2, (midi - nearest) / 12 + cents / 1200);
      src.connect(input);
      src.start(at);
      src.stop(end + s.release * 6);
      this.sources.push(src);
    }
  }

  private synthVoice(ctx: AudioContext, bus: GainNode, midi: number, at: number, duration: number) {
    const f = frequency(midi);
    const amp = ctx.createGain();
    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(Math.min(f * 8, 12000), at);
    filter.frequency.setTargetAtTime(Math.min(f * 3, 8000), at, 0.3);
    filter.connect(amp);
    amp.connect(bus);

    // Low notes ring longer, as on a piano.
    const decay = 0.4 + 1.2 * Math.max(0, (84 - midi) / 48);
    const peak = 0.22;
    const end = at + Math.max(duration, 0.08);
    amp.gain.setValueAtTime(0, at);
    amp.gain.linearRampToValueAtTime(peak, at + 0.005);
    amp.gain.setTargetAtTime(peak * 0.25, at + 0.005, decay);
    amp.gain.setTargetAtTime(0, end, 0.06);

    const partials: [OscillatorType, number, number][] = [
      ['triangle', 1, 1],
      ['sine', 2, 0.35],
      ['sine', 3, 0.12],
    ];
    for (const [type, mult, gain] of partials) {
      const osc = ctx.createOscillator();
      osc.type = type;
      osc.frequency.value = f * mult;
      const g = ctx.createGain();
      g.gain.value = gain;
      osc.connect(g);
      g.connect(filter);
      osc.start(at);
      osc.stop(end + 0.5);
      this.sources.push(osc);
    }
  }

  /**
   * Play events. `onTick` gets the ids sounding now on every animation frame;
   * `onEnd` fires once playback finishes or is stopped. Rejects if the piano
   * samples could not be loaded (after calling `onEnd`).
   */
  async play(events: PlayEvent[], onTick: (active: Set<string>) => void, onEnd: () => void): Promise<void> {
    this.stop();
    const ctx = this.unlock();
    const bus = this.freshBus(ctx);
    this.bus = bus;
    try {
      await this.load();
    } catch (err) {
      if (this.bus === bus) this.bus = null;
      onEnd();
      throw err;
    }
    if (this.bus !== bus) {
      onEnd(); // stopped while the samples were loading
      return;
    }
    const t0 = ctx.currentTime + 0.08;
    for (const e of events) this.voice(ctx, bus, e.midi, t0 + e.start, e.duration);
    const total = events.reduce((m, e) => Math.max(m, e.start + e.duration), 0);

    const tick = () => {
      if (this.bus !== bus) {
        onEnd();
        return;
      }
      const now = ctx.currentTime - t0;
      if (now > total + 0.1) {
        this.bus = null;
        onTick(new Set());
        onEnd();
        return;
      }
      const active = new Set<string>();
      for (const e of events) if (now >= e.start && now < e.start + e.duration) active.add(e.id);
      onTick(active);
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  }

  /** Strike a few notes together, e.g. the tapped note or its chord. */
  async strike(midis: number[], duration = 0.9): Promise<void> {
    const ctx = this.unlock();
    await this.load();
    if (!this.bus) this.bus = this.freshBus(ctx);
    const at = ctx.currentTime + 0.02;
    for (const m of midis) this.voice(ctx, this.bus, m, at, duration);
  }

  stop() {
    cancelAnimationFrame(this.raf);
    if (this.bus && this.ctx) {
      const bus = this.bus;
      bus.gain.setTargetAtTime(0, this.ctx.currentTime, 0.02);
      setTimeout(() => bus.disconnect(), 200);
    }
    this.bus = null;
    const now = this.ctx?.currentTime ?? 0;
    for (const s of this.sources) {
      try {
        s.stop(now + 0.15);
      } catch {
        // already stopped
      }
    }
    this.sources = [];
  }
}

export const player = new Player();
