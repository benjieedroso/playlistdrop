export type JobStatus =
  | "queued"
  | "processing"
  | "completed"
  | "partial"
  | "failed"
  | "cancelled";

export type TrackStatus =
  | "queued"
  | "searching"
  | "downloading"
  | "converting"
  | "completed"
  | "failed"
  | "cancelled";

export interface PlaylistPreviewTrack {
  position: number;
  spotify_id: string;
  title: string;
  artists: string[];
  album: string;
  duration_ms: number;
  is_explicit: boolean;
  cover_url: string;
}

export interface PlaylistPreview {
  id: string;
  url: string;
  name: string;
  owner: string;
  description: string;
  cover_url: string;
  track_count: number;
  total_duration_ms: number;
  source: "embed" | "spotify_api" | string;
  possibly_truncated: boolean;
  tracks: PlaylistPreviewTrack[];
}

export interface Track {
  id: string;
  position: number;
  spotify_id: string;
  spotify_url: string | null;
  title: string;
  artists: string[];
  artist_line: string;
  album: string;
  duration_ms: number;
  is_explicit: boolean;
  status: TrackStatus;
  status_label: string;
  stage: string;
  progress: number;
  error: string;
  youtube_id: string;
  youtube_title: string;
  youtube_url: string;
  filename: string;
  file_size: number;
  download_url: string | null;
  attempts: number;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface JobSummary {
  id: string;
  playlist_url: string;
  playlist_id: string;
  playlist_name: string;
  playlist_owner: string;
  cover_url: string;
  source: string;
  mp3_bitrate: string;
  status: JobStatus;
  status_label: string;
  error: string;
  cancel_requested: boolean;
  total_tracks: number;
  completed_tracks: number;
  failed_tracks: number;
  total_duration_ms: number;
  progress_percent: number;
  zip_url: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobDetail {
  id: string;
  playlist_url: string;
  playlist_id: string;
  playlist_name: string;
  playlist_owner: string;
  cover_url: string;
  source: string;
  mp3_bitrate: string;
  status: JobStatus;
  status_label: string;
  error: string;
  cancel_requested: boolean;
  total_tracks: number;
  completed_tracks: number;
  failed_tracks: number;
  processed_tracks: number;
  total_duration_ms: number;
  progress_percent: number;
  status_counts: Record<TrackStatus, number>;
  zip_url: string | null;
  can_cancel: boolean;
  can_retry: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  tracks: Track[];
}

export interface Health {
  status: "ok" | "degraded" | string;
  app: string;
  ffmpeg: boolean;
  spotify_web_api: boolean;
  mp3_bitrate: string;
  max_playlist_tracks: number;
}
