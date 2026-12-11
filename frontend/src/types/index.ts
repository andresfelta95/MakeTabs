/** A way into an account (docs/accounts.md). */
export type AuthProvider = "email" | "google" | "apple" | "spotify";

/** `MeOut` from `GET /auth/me` — docs/accounts.md. */
export interface User {
  id: string;
  display_name: string | null;
  email: string | null;
  email_verified: boolean;
  providers: AuthProvider[];
  has_spotify: boolean;
  spotify_id: string | null;
  created_at: string;
}

/** `GET /auth/providers` — which sign-in doors are configured. */
export type AuthProviders = Record<AuthProvider, boolean>;

/** One row of `GET /auth/sessions`. */
export interface AuthSession {
  id: string;
  created_at: string;
  last_seen_at: string;
  user_agent: string | null;
  current: boolean;
}

/** `GET /catalog/{tabs,chiptunes}` — the public library guests can browse. */
export interface CatalogPage<T> {
  items: T[];
  total: number;
}

export interface Track {
  spotify_id: string;
  title: string;
  artist: string;
  album: string | null;
  duration_ms: number | null;
  preview_url: string | null;
  image_url: string | null;
  has_guitar: boolean | null;
}

export interface Playlist {
  id: string;
  name: string;
  track_count: number;
  image_url: string | null;
  /** False for playlists you only follow: Spotify shares their songs only with their owner. */
  shared?: boolean;
}

export interface PaginatedPlaylists {
  items: Playlist[];
  total: number;
  limit: number;
  offset: number;
}

export interface PaginatedTracks {
  items: Track[];
  total: number;
  limit?: number;
  offset?: number;
  /** Spotify would not share this playlist's songs (it isn't yours). */
  unavailable?: boolean;
}

export type TabStatus = "pending" | "processing" | "done" | "failed";

export interface TabNote {
  string: number;
  fret: number;
  beat?: number;
  duration?: number; // in beat slots (1 = eighth note, 2 = quarter, 4 = half, 8 = whole)
}

export interface TabMeasure {
  notes: TabNote[];
}

export interface TabSection {
  name: string;
  lyrics_section?: number;
  measures: TabMeasure[];
}

export interface LyricsSection {
  name: string;
  text: string;
}

export interface GuitarTab {
  name: string;
  sections: TabSection[];
}

export interface AccompanimentNote {
  t: number; // absolute time, seconds
  p: number; // MIDI pitch (or GM percussion note for drums)
  d: number; // duration, seconds
}

export interface AccompanimentTrack {
  kind: "bass" | "piano" | "drums" | "other";
  name: string;
  notes: AccompanimentNote[];
}

/** Where a chord-sheet-based tab came from (La Cuerda). */
export interface SourceInfo {
  name: string;
  url: string;
  version?: number;
  /** Semitones the sheet was moved to match the recording (capo / other key). */
  transpose?: number;
  confidence?: number;
}

export type ChordSheetItem =
  | { kind: "line"; chords: string; lyric: string }
  | { kind: "tab"; rows: string[] };

export interface ChordSheetSection {
  name: string;
  items: ChordSheetItem[];
}

export interface TabData {
  tuning: string[];
  bpm: number;
  // v1 schema
  sections?: TabSection[];
  // v2 schema
  guitars?: GuitarTab[];
  lyrics_sections?: LyricsSection[];
  // v4.4: pre-computed bass/piano/drums for the oscillator player. Not shown
  // visually — purely additional sound layered into the synth playback.
  accompaniment?: AccompanimentTrack[];
  /** The human chord sheet the tab was built from (La Cuerda). */
  chord_sheet?: ChordSheetSection[];
  source_info?: SourceInfo;
}

export interface TabJob {
  job_id: string;
  status: TabStatus;
  current_step: string | null;
  has_guitar: boolean | null;
  tab_data: TabData | null;
  /** "lacuerda" = La Cuerda chords timed to the recording; "ml" = auto-transcribed. */
  source?: "lacuerda" | "ml" | null;
  error: string | null;
  track: Track | null;
  created_at: string;
  completed_at: string | null;
}

/** The subset of a job that library cards need — TabJob and ChiptuneJob both satisfy it. */
export interface LibraryCardJob {
  job_id: string;
  status: TabStatus;
  current_step: string | null;
  track: Track | null;
}

export interface CachedTabInfo {
  status: TabStatus;
  job_id: string;
}

export type TabStatusMap = Record<string, CachedTabInfo>;

// ── Chiptune types ────────────────────────────────────────────────────────────

export interface ChiptuneNote {
  pitch: number; // MIDI note number
  beat: number;  // 0–15 (sixteenth-note slot within measure)
  dur?: number;  // duration in beat slots (e.g. 2 = two slots)
  /** Exact start in seconds, as heard in the recording (transcribed songs). Playback uses this over beat. */
  t?: number;
  /** Exact length in seconds. */
  len?: number;
  /** Loudness 0–1 measured from the recording. */
  vel?: number;
}

export interface ChiptuneMeasure {
  notes: ChiptuneNote[];
}

export interface ChiptuneSection {
  name: string;
  measures: ChiptuneMeasure[];
}

export interface DrumEvent {
  measure: number;
  beat: number;
  type: "kick" | "snare" | "hihat";
  /** Exact time in seconds from the drum track (transcribed songs). */
  t?: number;
  /** Loudness 0–1 of the hit. */
  vel?: number;
}

export interface ChiptuneTonalTrack {
  waveform: "square" | "triangle" | "pulse" | "sawtooth";
  sections: ChiptuneSection[];
}

export interface ChiptuneDrumTrack {
  waveform: "noise";
  patterns: DrumEvent[];
}

export interface ChiptuneData {
  bpm: number;
  /** "transcribed" = MakeTabs' own transcription of the full recording (current);
   *  older values only appear on retired rows, which the API never returns. */
  source?: "transcribed" | "lacuerda" | "ml";
  /** Self-check against the recording: share of note-time whose pitch is present
   *  in the audio, and share of tonal moments whose main pitch class is played. */
  accuracy?: { supported: number; coverage: number; notes: number; drum_hits?: number };
  source_info?: SourceInfo;
  tracks: {
    melody: ChiptuneTonalTrack;
    harmony?: ChiptuneTonalTrack;
    /** Dedicated solo/lead voice (lead guitar). Absent on jobs generated before
     *  the solo voice existed. */
    lead?: ChiptuneTonalTrack;
    bass: ChiptuneTonalTrack;
    drums: ChiptuneDrumTrack;
  };
}

// ── Folder types ──────────────────────────────────────────────────────────────

export type FolderItemType = "tab" | "chiptune";

export interface Folder {
  id: string;
  name: string;
  created_at: string;
  tab_count: number;
  chiptune_count: number;
}

export interface FolderItem {
  id: string;
  item_type: FolderItemType;
  added_at: string;
  track: Track;
  job_id: string | null;
  job_status: TabStatus | null;
}

export interface FolderDetail {
  id: string;
  name: string;
  created_at: string;
  items: FolderItem[];
}

/** spotify_track_id → ids of folders containing that song (for one format) */
export type FolderMembershipMap = Record<string, string[]>;

export interface ChiptuneJob {
  job_id: string;
  status: TabStatus;
  current_step: string | null;
  chiptune_data: ChiptuneData | null;
  error: string | null;
  track: Track | null;
  created_at: string;
  completed_at: string | null;
}
