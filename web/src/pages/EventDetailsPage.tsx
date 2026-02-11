import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { api, type OddsResponse } from "../api";
import { fmtIso, sparklinePath } from "../util";

function MarketTable({ odds }: { odds: OddsResponse }) {
  const bestBySelection = useMemo(() => {
    const map = new Map<string, { book: string; odds: number }>();
    odds.best.forEach((b) => map.set(b.selection, { book: b.book, odds: b.odds_decimal }));
    return map;
  }, [odds.best]);

  return (
    <div className="card" style={{ marginBottom: 12 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>{odds.market} comparison</h3>
        <div className="pill">
          implied_sum {odds.metric.implied_sum.toFixed(4)} · distance {odds.metric.distance_to_arb.toFixed(4)}
        </div>
      </div>
      <div className="muted" style={{ margin: "8px 0 12px 0" }}>
        {odds.metric.label}
      </div>

      <table>
        <thead>
          <tr>
            <th>Book</th>
            {odds.outcomes.map((o) => (
              <th key={o}>{o}</th>
            ))}
            <th>Fetched</th>
          </tr>
        </thead>
        <tbody>
          {odds.per_book.map((row) => (
            <tr key={row.book}>
              <td>{row.book}</td>
              {odds.outcomes.map((o) => {
                const v = row.selections[o];
                const best = bestBySelection.get(o);
                const isBest = !!best && best.book === row.book && Math.abs(best.odds - v) < 1e-9;
                return (
                  <td key={o}>
                    {v ? <span className={isBest ? "best" : ""}>{v.toFixed(2)}</span> : <span className="muted">-</span>}
                    {row.movement?.[o]?.length ? (
                      <div style={{ marginTop: 5 }}>
                        <svg width="90" height="24" viewBox="0 0 90 24" aria-label={`${o} movement`}>
                          <path
                            d={sparklinePath(
                              row.movement[o].map((p) => p.v),
                              90,
                              24,
                            )}
                            fill="none"
                            stroke="currentColor"
                            strokeOpacity="0.7"
                            strokeWidth="1.5"
                          />
                        </svg>
                      </div>
                    ) : null}
                  </td>
                );
              })}
              <td className="muted">{fmtIso(row.fetched_at_utc ?? null)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function EventDetailsPage() {
  const { eventId } = useParams<{ eventId: string }>();
  const [marketA, setMarketA] = useState<OddsResponse | null>(null);
  const [marketB, setMarketB] = useState<OddsResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [showMovement, setShowMovement] = useState<boolean>(false);

  useEffect(() => {
    const id = eventId;
    if (!id) return;
    let cancelled = false;
    async function load(eid: string) {
      try {
        setErr(null);
        const points = showMovement ? 12 : 0;
        const [a, b] = await Promise.all([
          api.odds(eid, "1X2", points),
          api.odds(eid, "OU_2.5", points),
        ]);
        if (cancelled) return;
        setMarketA(a);
        setMarketB(b);
      } catch (e) {
        if (cancelled) return;
        setErr(e instanceof Error ? e.message : String(e));
      }
    }
    void load(id);
    return () => {
      cancelled = true;
    };
  }, [eventId, showMovement]);

  const title = marketA?.event
    ? `${marketA.event.home} vs ${marketA.event.away}`
    : marketB?.event
      ? `${marketB.event.home} vs ${marketB.event.away}`
      : "Event details";

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <h2 style={{ margin: 0 }}>{title}</h2>
          <div className="muted">
            {marketA?.event.league ?? marketB?.event.league ?? "-"} ·{" "}
            {fmtIso(marketA?.event.kickoff_utc ?? marketB?.event.kickoff_utc)}
          </div>
        </div>
        <div className="toolbar" style={{ margin: 0 }}>
          <label className="pill">
            <input
              type="checkbox"
              checked={showMovement}
              onChange={(e) => setShowMovement(e.target.checked)}
            />
            Show movement sparkline
          </label>
        </div>
      </div>

      {err ? <div className="error">{err}</div> : null}

      {marketA ? <MarketTable odds={marketA} /> : <div className="card muted">Loading 1X2…</div>}
      {marketB ? <MarketTable odds={marketB} /> : <div className="card muted">Loading OU_2.5…</div>}
    </>
  );
}

