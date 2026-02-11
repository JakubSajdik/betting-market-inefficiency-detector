import { useEffect, useMemo, useState } from "react";
import { api, type BookStatus, type HealthResponse, type NearArbResponse } from "../api";
import { fmtIso } from "../util";

export default function OverviewPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [books, setBooks] = useState<BookStatus[] | null>(null);
  const [nearArbs, setNearArbs] = useState<NearArbResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sinceMinutes, setSinceMinutes] = useState<number>(240);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        setErr(null);
        const [h, b, n] = await Promise.all([
          api.health(),
          api.books(),
          api.nearArbs(sinceMinutes, 25),
        ]);
        if (cancelled) return;
        setHealth(h);
        setBooks(b);
        setNearArbs(n);
      } catch (e) {
        if (cancelled) return;
        setErr(e instanceof Error ? e.message : String(e));
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [sinceMinutes]);

  const onlineCount = useMemo(
    () => (books ? books.filter((b) => b.online).length : 0),
    [books],
  );

  return (
    <>
      {err ? <div className="error">Error loading dashboard: {err}</div> : null}

      <div className="toolbar">
        <div className="pill">
          <span className="dot good" /> Monitoring-only (educational)
        </div>
        <label className="pill">
          Window (minutes)
          <select
            value={sinceMinutes}
            onChange={(e) => setSinceMinutes(Number.parseInt(e.target.value, 10))}
          >
            <option value={60}>60</option>
            <option value={240}>240</option>
            <option value={720}>720</option>
            <option value={1440}>1440</option>
          </select>
        </label>
        {health?.db_path ? <div className="pill">DB: {health.db_path}</div> : null}
      </div>

      <div className="grid cols3">
        <div className="card">
          <h3>DB Connectivity</h3>
          <div className="metric">{health?.ok ? "OK" : "Unknown"}</div>
          <div className="muted" style={{ marginTop: 8 }}>
            odds_snapshot: {health?.counts?.odds_snapshot ?? "-"}
          </div>
        </div>
        <div className="card">
          <h3>Books Online</h3>
          <div className="metric">
            {onlineCount}/{books?.length ?? "-"}
          </div>
          <div className="muted" style={{ marginTop: 8 }}>
            Based on last-seen snapshot timestamp
          </div>
        </div>
        <div className="card">
          <h3>Near-Arb Leaderboard</h3>
          <div className="metric">{nearArbs?.rows?.length ?? "-"}</div>
          <div className="muted" style={{ marginTop: 8 }}>
            Sorted by smallest distance_to_arb
          </div>
        </div>
      </div>

      <div className="grid" style={{ marginTop: 14 }}>
        <div className="card">
          <h3>Latest Ingestion Runs</h3>
          {health?.latest_fetch_runs ? (
            <table>
              <thead>
                <tr>
                  <th>Book</th>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Finished</th>
                  <th>Counts</th>
                </tr>
              </thead>
              <tbody>
                {Object.values(health.latest_fetch_runs)
                  .sort((a, b) => a.book.localeCompare(b.book))
                  .map((r) => (
                    <tr key={r.book}>
                      <td>{r.book}</td>
                      <td>
                        <span className="pill">
                          <span
                            className={[
                              "dot",
                              r.status === "ok" ? "good" : r.status === "failed" ? "bad" : "warn",
                            ].join(" ")}
                          />
                          {r.status}
                        </span>
                      </td>
                      <td className="muted">{fmtIso(r.started_at)}</td>
                      <td className="muted">{fmtIso(r.finished_at ?? null)}</td>
                      <td className="muted">
                        raw {r.raw_count} · normalized {r.normalized_count}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          ) : (
            <div className="muted">Loading…</div>
          )}
        </div>

        <div className="card">
          <h3>Near-Arbitrage (Monitoring Metric)</h3>
          <div className="muted" style={{ marginBottom: 8 }}>
            distance_to_arb = max(0, implied_sum - 1). 0 means arbitrage (educational signal).
          </div>
          {nearArbs?.rows ? (
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Market</th>
                  <th>Implied Sum</th>
                  <th>Distance</th>
                  <th>Last Update</th>
                </tr>
              </thead>
              <tbody>
                {nearArbs.rows.map((r) => (
                  <tr key={`${r.event_id}:${r.market}`}>
                    <td>
                      <a href={`/events/${r.event_id}`}>{r.home} vs {r.away}</a>
                      <div className="muted">{fmtIso(r.kickoff_utc)}</div>
                    </td>
                    <td>{r.market}</td>
                    <td>{r.implied_sum.toFixed(4)}</td>
                    <td>
                      <span className={r.distance_to_arb === 0 ? "best" : ""}>
                        {r.distance_to_arb.toFixed(4)}
                      </span>
                    </td>
                    <td className="muted">{fmtIso(r.last_update_utc)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="muted">Loading…</div>
          )}
        </div>
      </div>
    </>
  );
}

