import { useEffect, useMemo, useState } from "react";
import { api, type EventSummary } from "../api";
import { fmtIso } from "../util";

export default function EventsPage() {
  const [events, setEvents] = useState<EventSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sinceMinutes, setSinceMinutes] = useState<number>(240);
  const [leagueQuery, setLeagueQuery] = useState<string>("");
  const [updatedWithinMinutes, setUpdatedWithinMinutes] = useState<number>(sinceMinutes);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        setErr(null);
        setEvents(null);
        const e = await api.events(sinceMinutes);
        if (cancelled) return;
        setEvents(e);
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

  const filtered = useMemo(() => {
    if (!events) return null;
    const q = leagueQuery.trim().toLowerCase();
    const now = new Date();
    const cutoff = new Date(now.getTime() - updatedWithinMinutes * 60_000);
    return events.filter((e) => {
      const leagueOk = q ? (e.league ?? "").toLowerCase().includes(q) : true;
      const updatedOk = new Date(e.last_update_utc) >= cutoff;
      return leagueOk && updatedOk;
    });
  }, [events, leagueQuery, updatedWithinMinutes]);

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Events</h2>
        <div className="pill">Matched events (global_event_id)</div>
      </div>

      <div className="toolbar">
        <label className="pill">
          Since (minutes)
          <select
            value={sinceMinutes}
            onChange={(e) => {
              const v = Number.parseInt(e.target.value, 10);
              setSinceMinutes(v);
              setUpdatedWithinMinutes(v);
            }}
          >
            <option value={60}>60</option>
            <option value={240}>240</option>
            <option value={720}>720</option>
            <option value={1440}>1440</option>
          </select>
        </label>
        <label className="pill">
          League filter
          <input
            value={leagueQuery}
            onChange={(e) => setLeagueQuery(e.target.value)}
            placeholder="keyword…"
          />
        </label>
        <label className="pill">
          Updated within (minutes)
          <select
            value={updatedWithinMinutes}
            onChange={(e) => setUpdatedWithinMinutes(Number.parseInt(e.target.value, 10))}
          >
            <option value={60}>60</option>
            <option value={240}>240</option>
            <option value={720}>720</option>
            <option value={1440}>1440</option>
          </select>
        </label>
      </div>

      {err ? <div className="error">{err}</div> : null}

      <div className="card">
        {filtered ? (
          filtered.length ? (
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Kickoff</th>
                  <th>League</th>
                  <th>Books</th>
                  <th>Last Update</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((e) => (
                  <tr key={e.event_id}>
                    <td>
                      <a href={`/events/${e.event_id}`}>{e.home} vs {e.away}</a>
                      <div className="muted">{e.sport}</div>
                    </td>
                    <td className="muted">{fmtIso(e.kickoff_utc)}</td>
                    <td className="muted">{e.league ?? "-"}</td>
                    <td className="muted">
                      {e.books.join(", ")} <span className="pill">{e.books_count}</span>
                    </td>
                    <td className="muted">{fmtIso(e.last_update_utc)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="muted">No matched events in this window.</div>
          )
        ) : (
          <div className="muted">Loading…</div>
        )}
      </div>
    </>
  );
}

