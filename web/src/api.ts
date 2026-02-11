export type HealthResponse = {
  ok: boolean;
  db_path?: string;
  counts?: Record<string, number>;
  latest_fetch_runs?: Record<
    string,
    {
      id: number;
      book: string;
      started_at: string;
      finished_at?: string | null;
      status: string;
      raw_count: number;
      normalized_count: number;
      duration_seconds?: number | null;
      error?: string | null;
    }
  >;
  index_warnings?: string[];
  error?: string;
};

export type BookStatus = {
  book: string;
  last_seen_at?: string | null;
  online: boolean;
  last_fetch_run?: {
    id: number;
    book: string;
    started_at: string;
    finished_at?: string | null;
    status: string;
    raw_count: number;
    normalized_count: number;
    duration_seconds?: number | null;
    error?: string | null;
  } | null;
};

export type EventSummary = {
  event_id: string;
  sport: string;
  league?: string | null;
  home: string;
  away: string;
  kickoff_utc: string;
  books_count: number;
  books: string[];
  last_update_utc: string;
};

export type OddsResponse = {
  event: EventSummary;
  market: string;
  outcomes: string[];
  per_book: Array<{
    book: string;
    fetched_at_utc?: string | null;
    selections: Record<string, number>;
    movement?: Record<string, Array<{ t: string; v: number }>> | null;
  }>;
  best: Array<{ selection: string; odds_decimal: number; book: string }>;
  metric: {
    label: string;
    implied_sum: number;
    distance_to_arb: number;
    is_arb: boolean;
  };
};

export type NearArbRow = {
  event_id: string;
  market: string;
  sport: string;
  league?: string | null;
  home: string;
  away: string;
  kickoff_utc: string;
  last_update_utc: string;
  implied_sum: number;
  distance_to_arb: number;
  is_arb: boolean;
  best: Array<{ selection: string; odds_decimal: number; book: string }>;
  note: string;
};

export type NearArbResponse = { since_minutes: number; limit: number; rows: NearArbRow[] };

async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${txt}`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => apiGet<HealthResponse>("/api/health"),
  books: () => apiGet<BookStatus[]>("/api/books"),
  events: (sinceMinutes: number) => apiGet<EventSummary[]>(`/api/events?since_minutes=${sinceMinutes}`),
  odds: (eventId: string, market: "1X2" | "OU_2.5", sparklinePoints = 0) =>
    apiGet<OddsResponse>(
      `/api/odds?event_id=${encodeURIComponent(eventId)}&market=${encodeURIComponent(
        market,
      )}&sparkline_points=${sparklinePoints}`,
    ),
  nearArbs: (sinceMinutes: number, limit: number) =>
    apiGet<NearArbResponse>(`/api/near_arbs?since_minutes=${sinceMinutes}&limit=${limit}`),
};

