import { useRef, useState } from "react";
import type { LiveRun } from "../api";
import { useInView } from "../utils/motion";

/* The Evidence section, reworked for the presets (27 Nov 2026).
 * No year tabs — the archive is complete (2009–2026) and the
 * evidence is about the questions, not the years. The Cold/Live
 * toggle stays: Cold is a fresh-process run per preset, Live is
 * a real console run. Eleven experiments, five shown, the sixth
 * faded and clipped, View All reveals the rest. */

const CEILING = 2048;

/** One engine's cold run for one preset, as served by
 * /api/presets/cold — measured by bench.preset_cold3, one fresh
 * process per engine per preset. */
export interface PresetEngineRun {
  wall_seconds: number;
  peak_rss_mb: number;
  rows_scanned: number;
  partitions_selected: number;
  rows_out: number;
  checksum?: string;
  status?: string;
  error?: string;
}

/** One preset's cold data: all three engines over the same files,
 * plus the correctness gate (each engine's answer vs DuckDB's). */
export interface PresetColdEntry {
  title: string;
  kind: string;
  range: [string, string] | "all";
  engines: Record<string, PresetEngineRun>;
  gate_vs_duckdb?: Record<string, boolean>;
}

export interface PresetsCold {
  generated_at: string;
  archive: { months: number; total_rows: number };
  presets: Record<string, PresetColdEntry>;
}

/* Display order + labels for the three engines in the Cold charts. */
const ENGINE_ORDER = ["tripgrid", "duckdb", "pandas"] as const;
const ENGINE_LABEL: Record<string, string> = {
  tripgrid: "TripGrid",
  duckdb: "DuckDB",
  pandas: "pandas",
};

/** The engines for one preset. Tolerates the old TripGrid-only file
 * (flat wall/peak fields, no engines key) so the section keeps
 * working while a three-engine run is still in flight. */
function enginesOf(entry: PresetColdEntry): Record<string, PresetEngineRun> {
  if (entry.engines && Object.keys(entry.engines).length > 0) return entry.engines;
  const flat = entry as unknown as Record<string, number | string>;
  if (typeof flat.wall_seconds === "number") {
    return {
      tripgrid: {
        wall_seconds: flat.wall_seconds as number,
        peak_rss_mb: flat.peak_rss_mb as number,
        rows_scanned: flat.rows_scanned as number,
        partitions_selected: flat.partitions_selected as number,
        rows_out: flat.rows_out as number,
      },
    };
  }
  return {};
}

/* The eleven presets, in catalogue order. The first five are the
 * ones shown before View All. */
const PRESET_ORDER = [
  "congestion_verdict",
  "covid_recovery",
  "city_speed",
  "demand_clock",
  "busiest_routes",
  "tip_behaviour",
  "airport_payments",
  "zone_month_trips",
  "friday_manhattan",
  "fare_percentiles",
  "junk_audit",
];

/* One-line mechanism per preset, for the Live notes. Proper
 * sentences, not fragments. */
const WHY: Record<string, string> = {
  congestion_verdict:
    "A narrow scan over three years reads only the months the question needs.",
  covid_recovery:
    "Four years of monthly counts take one counting pass over packed integer keys.",
  city_speed:
    "Average speed by hour over the whole archive runs in one pass, under the ceiling.",
  demand_clock:
    "Trips by hour and weekday take one grouped pass over the whole archive.",
  busiest_routes:
    "Pickup to drop-off pairs form the widest group-by in the set.",
  tip_behaviour:
    "Tip percentage and fare group by pickup borough over the whole archive.",
  airport_payments:
    "A small, heavily filtered scan still answers exactly, under a third of the ceiling.",
  zone_month_trips:
    "Two counting passes over packed integer keys leave a C++ engine nothing to beat.",
  friday_manhattan:
    "Most of a year's rides start in Manhattan, so pruning can only soften this scan.",
  fare_percentiles:
    "Exact percentiles come from sparse fare tables, with nothing sorted and nothing approximated.",
  junk_audit:
    "Four audit checks run over the whole archive, each a single filtered pass.",
};

/* Cold: why the winner won, one proper sentence per preset.
 * The winner and the times are computed from the cold numbers in
 * coldNote, so they can't go stale — only the mechanism is
 * written by hand. */
const COLD_WHY: Record<string, string> = {
  congestion_verdict:
    "On a 107-million-trip slice, a columnar scan beats a fresh process start.",
  covid_recovery:
    "Four years of monthly counts take a single counting pass over packed integer keys.",
  city_speed:
    "A whole-archive average plays to the vectorised engine's strength.",
  demand_clock: "A single grouped pass covers hour and weekday.",
  busiest_routes: "The widest group-by in the set favours hash aggregation.",
  tip_behaviour: "Grouped by borough, the columnar engine aggregates faster.",
  airport_payments: "A small, heavily filtered scan favours predicate pushdown.",
  zone_month_trips:
    "Two counting passes over packed integer keys need no sorting and no hash table.",
  friday_manhattan:
    "Most rides start in Manhattan, so pruning can only soften the scan, not skip it.",
  fare_percentiles:
    "Exact percentiles come from sparse fare tables with nothing sorted, while DuckDB sorts the whole archive.",
  junk_audit: "Four filtered passes, and the columnar engine is faster at each one.",
};

/** Cold: who won the race and why. One line for time, one for
 * memory, one for the mechanism — all proper sentences. The
 * winners and the numbers are computed from the cold data, so
 * they can't go stale. Time is compared against DuckDB, the
 * reference engine, unless DuckDB itself won. Memory names its
 * winner and TripGrid's peak, so the gap is visible. */
const fmt = (n: number) => n.toLocaleString("en-US");

function coldNote(id: string, engines: Record<string, PresetEngineRun>): string {
  const times = [
    { name: "TripGrid", t: engines.tripgrid?.wall_seconds },
    { name: "DuckDB", t: engines.duckdb?.wall_seconds },
    { name: "pandas", t: engines.pandas?.wall_seconds },
  ].filter((e): e is { name: string; t: number } => typeof e.t === "number");
  const mems = [
    { name: "TripGrid", m: engines.tripgrid?.peak_rss_mb },
    { name: "DuckDB", m: engines.duckdb?.peak_rss_mb },
    { name: "pandas", m: engines.pandas?.peak_rss_mb },
  ].filter((e): e is { name: string; m: number } => typeof e.m === "number");
  if (times.length === 0) return "";
  times.sort((a, b) => a.t - b.t);
  const win = times[0];
  const dd = times.find((e) => e.name === "DuckDB");
  const other = win.name === "DuckDB" ? times[1] : dd ?? times[1];
  const vs = other
    ? `: ${win.t.toFixed(2)}s against ${other.name}'s ${other.t.toFixed(2)}s`
    : `: ${win.t.toFixed(2)}s`;
  const sentences: string[] = [`__${win.name}__ wins on time${vs}.`];
  if (mems.length > 0) {
    mems.sort((a, b) => a.m - b.m);
    const memWin = mems[0];
    const tgMem = mems.find((e) => e.name === "TripGrid");
    if (memWin.name === "TripGrid") {
      sentences.push(`On memory, __TripGrid__ wins at ${fmt(Math.round(memWin.m))} MB.`);
    } else if (tgMem) {
      sentences.push(
        `On memory, __${memWin.name}__ wins at ${fmt(Math.round(memWin.m))} MB; TripGrid peaks at ${fmt(Math.round(tgMem.m))} MB.`,
      );
    } else {
      sentences.push(`On memory, __${memWin.name}__ wins at ${fmt(Math.round(memWin.m))} MB.`);
    }
  }
  const why = COLD_WHY[id];
  if (why) sentences.push(why);
  return sentences.join(" ");
}

/** One line of note text with its inline formatting applied:
 * **bold**, *serif italic*, __underlined__. */
function richLine(line: string, keyBase: string) {
  const parts = line.split(/(\*\*[^*]+\*\*|\*[^*]+\*|__[^_]+__)/g);
  return parts.map((p, i) => {
    const k = `${keyBase}-${i}`;
    if (p.length > 4 && p.startsWith("**") && p.endsWith("**")) {
      return (
        <strong className="nbold" key={k}>
          {p.slice(2, -2)}
        </strong>
      );
    }
    if (p.length > 4 && p.startsWith("__") && p.endsWith("__")) {
      return (
        <span className="nunder" key={k}>
          {p.slice(2, -2)}
        </span>
      );
    }
    if (p.length > 2 && p.startsWith("*") && p.endsWith("*")) {
      return (
        <em className="nital" key={k}>
          {p.slice(1, -1)}
        </em>
      );
    }
    return p;
  });
}

/** Renders note text with hard line breaks: every \n in the
 * string becomes the start of a new printed line. */
function NoteText({ text }: { text: string }) {
  return (
    <>
      {text.split("\n").map((line, i) => (
        <span className="nline" key={i}>
          {richLine(line, `l${i}`)}
        </span>
      ))}
    </>
  );
}

/** One engine's line in a chart. Undefined numbers render as an
 * empty bar and an em dash — a run that hasn't happened yet.
 * `coldWall` / `coldPeak` are the cold benchmark drawn on the SAME
 * bar as the live value (Live view, TripGrid only), as ADJACENT
 * segments, never overlapping: the smaller value runs from the
 * left, the larger continues from where it ends. Live smaller than
 * cold: solid live, then hatched cold beyond it. Cold smaller than
 * live: hatched cold, then solid live beyond it. When there is no
 * live run yet, only the hatched cold segment is drawn and the
 * value is cold. */
interface Row {
  id: string;
  label: string;
  wall?: number;
  peak?: number;
  coldWall?: number;
  coldPeak?: number;
}

interface Props {
  presetsCold: PresetsCold | null;
  live: Record<string, Record<string, LiveRun>>;
  onShowLive: () => void;
}

/** Collapse the live runs (keyed year -> query) to the latest run
 * per query, since the section no longer has a year picker. */
function latestLive(live: Record<string, Record<string, LiveRun>>) {
  const out: Record<string, LiveRun> = {};
  for (const year of Object.keys(live).sort()) {
    for (const [q, run] of Object.entries(live[year])) {
      out[q] = run;
    }
  }
  return out;
}

const SHOW_FIRST = 5;

export default function Benchmarks({ presetsCold, live, onShowLive }: Props) {
  const [mode, setMode] = useState<"cold" | "live">("cold");
  const [expanded, setExpanded] = useState(false);

  const pickMode = (m: "cold" | "live") => {
    setMode(m);
    if (m === "live") onShowLive();
  };

  return (
    <div>
      <div className="btabs-row">
        <p className="bnote mode-note">
          {mode === "cold" ? `Cold: every preset alone in a fresh process, started from zero, same files,
          same machine. Every answer is checked against DuckDB before it is believed.` : `Live: only genuine executions land here. DuckDB and pandas show their cold scores. Peak memory for a live run is the whole server's, and answers served from the cache don't count.`}
        </p>
        <div className="btabs">
          <button className={mode === "cold" ? "on" : ""} onClick={() => pickMode("cold")}>
            Cold
          </button>
          <button className={mode === "live" ? "on" : ""} onClick={() => pickMode("live")}>
            Live
          </button>
        </div>
      </div>

      {mode === "cold" ? (
        <ColdView presetsCold={presetsCold} expanded={expanded} onExpand={() => setExpanded(true)} onCollapse={() => setExpanded(false)} />
      ) : (
        <LiveView
          presetsCold={presetsCold}
          runs={latestLive(live)}
          expanded={expanded}
          onExpand={() => setExpanded(true)}
          onCollapse={() => setExpanded(false)}
        />
      )}
    </div>
  );
}

/** The range line under an experiment's title: what it scanned.
 * The range comes from the entry; the counts from TripGrid's run
 * (every engine scans the same files, so any engine's counts do). */
function rangeLine(entry: PresetColdEntry, run: PresetEngineRun | undefined) {
  const range =
    entry.range === "all"
      ? "whole archive, 2009–2026"
      : `${entry.range[0]} – ${entry.range[1]}`;
  if (!run) return range;
  return `${range} · ${fmt(run.rows_scanned)} trips scanned · ${fmt(run.rows_out)} rows out`;
}

function Charts({ rows }: { rows: Row[] }) {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, 0.15);
  /* The effective value for scaling and for "who wins": the live
   * number when it exists, else the cold reference. The cold
   * reference counts toward the scale too, so a hatched fill can
   * never overflow the track. */
  const effWall = (r: Row) => r.wall ?? r.coldWall;
  const effPeak = (r: Row) => r.peak ?? r.coldPeak;
  /* Two values on one bar, as adjacent segments: the smaller runs
   * from the left, the larger continues from where it ends. The
   * live segment is solid, the cold segment is hatched. `over` marks
   * a live peak over the ceiling (peak chart only). When only one
   * value exists it fills from the left on its own. */
  const segments = (
    live: number | undefined,
    cold: number | undefined,
    max: number,
    i: number,
    overLive: boolean,
  ) => {
    const solid = (left: number, w: number, delay: number, over: boolean) => (
      <div
        className={`fill anim-bar${over ? " over" : ""}`}
        style={{ left: `${left}%`, width: `${w}%`, transitionDelay: `${delay}ms` }}
      />
    );
    const hatch = (left: number, w: number, delay: number) => (
      <div
        className="fill cold-ref anim-bar"
        style={{ left: `${left}%`, width: `${w}%`, transitionDelay: `${delay}ms` }}
      />
    );
    if (live !== undefined && cold !== undefined) {
      const livePct = (live / max) * 100;
      const coldPct = (cold / max) * 100;
      if (live < cold) {
        return (
          <>
            {solid(0, livePct, i * 90, overLive)}
            {hatch(livePct, coldPct - livePct, i * 90 + 60)}
          </>
        );
      }
      if (cold < live) {
        return (
          <>
            {hatch(0, coldPct, i * 90)}
            {solid(coldPct, livePct - coldPct, i * 90 + 60, overLive)}
          </>
        );
      }
      return solid(0, livePct, i * 90, overLive);
    }
    return (
      <>
        {solid(0, live !== undefined ? (live / max) * 100 : 0, i * 90, overLive)}
        {cold !== undefined && live === undefined && hatch(0, (cold / max) * 100, i * 90 + 60)}
      </>
    );
  };
  const walls = rows.map(effWall).filter((v): v is number => v !== undefined);
  const peaks = rows.map(effPeak).filter((v): v is number => v !== undefined);
  const maxTime = walls.length ? Math.max(...walls) : 1;
  const maxMem = Math.max(CEILING, ...peaks) * 1.06;
  const minWall = walls.length ? Math.min(...walls) : Infinity;
  const minPeak = peaks.length ? Math.min(...peaks) : Infinity;
  return (
    <div ref={ref} className={`bcharts${inView ? " bars-in" : ""}`}>
      <div className="bchart">
        <span className="label">Wall time (sec), lower wins</span>
        {rows.map((r, i) => (
          <div
            className={`brow${effWall(r) !== undefined && effWall(r) === minWall ? " win" : ""}`}
            key={r.id}
          >
            <div className="eng">{r.label}</div>
            <div className="track">
              {segments(r.wall, r.coldWall, maxTime, i, false)}
            </div>
            <div className="val">
              {effWall(r) !== undefined ? (
                <>
                  {`${effWall(r)!.toFixed(2)}s`}
                  {r.wall !== undefined && r.coldWall !== undefined && (
                    <span className="cold-tag">cold {r.coldWall.toFixed(2)}s</span>
                  )}
                  {r.wall === undefined && r.coldWall !== undefined && (
                    <span className="cold-tag">cold</span>
                  )}
                </>
              ) : (
                "n/a"
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="bchart">
        <span className="label">Peak memory (MB), ceiling 2,048 MB</span>
        {rows.map((r, i) => {
          const over = effPeak(r) !== undefined && effPeak(r)! > CEILING;
          return (
            <div
              className={`brow${effPeak(r) !== undefined && effPeak(r) === minPeak ? " win" : ""}`}
              key={r.id}
            >
              <div className="eng">{r.label}</div>
              <div className="track">
                {segments(r.peak, r.coldPeak, maxMem, i, over)}
                <div
                  style={{
                    position: "absolute",
                    top: -3,
                    bottom: -3,
                    width: 1,
                    background: "var(--bone)",
                    opacity: 0.6,
                    left: `${(CEILING / maxMem) * 100}%`,
                  }}
                />
              </div>
              <div className="val">
                {effPeak(r) !== undefined ? (
                  <>
                    {Math.round(effPeak(r)!).toLocaleString("en-US")}
                    {over && r.peak !== undefined && <span className="over-tag">Over ceiling</span>}
                    {r.peak !== undefined && r.coldPeak !== undefined && (
                      <span className="cold-tag">
                        cold {Math.round(r.coldPeak).toLocaleString("en-US")}
                      </span>
                    )}
                    {r.peak === undefined && r.coldPeak !== undefined && (
                      <span className="cold-tag">cold</span>
                    )}
                  </>
                ) : (
                  "n/a"
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

interface ListProps {
  expanded: boolean;
  onExpand: () => void;
  onCollapse: () => void;
  children: (id: string, i: number) => React.ReactNode;
}

/** The experiment list: first five whole, the sixth faded and
 * clipped mid-way, the rest behind View All. */
function ExperimentList({ expanded, onExpand, onCollapse, children }: ListProps) {
  const shown = expanded ? PRESET_ORDER : PRESET_ORDER.slice(0, SHOW_FIRST);
  const clipped = !expanded ? PRESET_ORDER[SHOW_FIRST] : null;
  return (
    <div>
      {shown.map((id, i) => (
        <div key={id}>{children(id, i)}</div>
      ))}
      {clipped && (
        <div className="bexp-clip" aria-hidden="true">
          {children(clipped, SHOW_FIRST)}
        </div>
      )}
      <div className="bexp-viewall-row">
        {expanded ? (
          <button className="bexp-viewall" onClick={onCollapse}>
            Show less
          </button>
        ) : (
          <button className="bexp-viewall" onClick={onExpand}>
            View all {PRESET_ORDER.length} experiments
          </button>
        )}
      </div>
    </div>
  );
}

function ColdView({
  presetsCold,
  expanded,
  onExpand,
  onCollapse,
}: {
  presetsCold: PresetsCold | null;
} & Pick<ListProps, "expanded" | "onExpand" | "onCollapse">) {
  if (!presetsCold) {
    return (
      <p className="bnote">
        Cold runs for the presets have not been generated on this machine yet.
      </p>
    );
  }
  return (
    <div>
      {/* <p className="bnote mode-note">
        Cold — every preset alone in a fresh process, started from zero, same files,
        same machine. Every answer is checked against DuckDB before it is believed.
      </p> */}
      <ExperimentList expanded={expanded} onExpand={onExpand} onCollapse={onCollapse}>
        {(id, i) => {
          const entry = presetsCold.presets[id];
          if (!entry) return null;
          const engines = enginesOf(entry);
          const tg = engines.tripgrid;
          const rows: Row[] = ENGINE_ORDER.filter((e) => engines[e]).map((e) => ({
            id: e,
            label: ENGINE_LABEL[e],
            wall: engines[e].wall_seconds,
            peak: engines[e].peak_rss_mb,
          }));
          const gate = entry.gate_vs_duckdb;
          const gateLine =
            gate && (gate.tripgrid !== undefined || gate.pandas !== undefined)
              ? `Gate vs DuckDB: TripGrid ${gate.tripgrid ? "✓" : "✗"}${gate.pandas !== undefined ? `, pandas ${gate.pandas ? "✓" : "✗"}` : ""
              }`
              : undefined;
          return (
            <div className="bquery" key={id}>
              <div className="bquery-head">
                <span className="bq">{String(i + 1).padStart(2, "0")}</span>
                <h3>{entry.title}</h3>
                <span className="headtags">
                  <span className="livemeta">{rangeLine(entry, tg)}</span>
                </span>
              </div>
              <p className="bnote lines">
                <NoteText text={coldNote(id, engines) || entry.title} />
              </p>
              <Charts rows={rows} />
              {/* {gateLine && <p className="bnote gate-line">{gateLine}</p>} */}
            </div>
          );
        }}
      </ExperimentList>
    </div>
  );
}

/** Live: the verdict, compact and professional. Line one is who
 * won on time and how the warm server moved TripGrid's own number.
 * Line two names the memory winner and gives the reason — and the
 * reason always matches the live winner. TripGrid won: WHY, how
 * TripGrid answers the question. DuckDB won and also won cold:
 * COLD_WHY, why DuckDB wins this one. DuckDB won live but TripGrid
 * won cold: the live run fell short of its own cold time. The
 * scanned count is not repeated here — it is already in the header.
 * The comparison is TripGrid-live against DuckDB-cold: does the
 * warm server let TripGrid take a question DuckDB won cold? */
function liveNote(
  id: string,
  live: LiveRun | undefined,
  tgCold: PresetEngineRun | undefined,
  ddCold: PresetEngineRun | undefined,
  pdCold: PresetEngineRun | undefined,
): string {
  if (!live) {
    return "Not run live yet. Cold time references only. Run this question in the console first.";
  }
  if (!tgCold || !ddCold) return WHY[id] ?? "";
  const liveT = live.wall_seconds;
  const tgT = tgCold.wall_seconds;
  const ddT = ddCold.wall_seconds;
  const tgWonLive = liveT < ddT;
  const tgWonCold = tgT < ddT;
  const warm =
    liveT < tgT
      ? `TripGrid shaved ${tgT.toFixed(2)}s to ${liveT.toFixed(2)}s warm.`
      : liveT > tgT
        ? `TripGrid ran slower than its ${tgT.toFixed(2)}s cold.`
        : `TripGrid matched its ${tgT.toFixed(2)}s cold.`;
  const verdict = tgWonLive
    ? `__TripGrid__ takes it on time: ${liveT.toFixed(2)}s live vs DuckDB's ${ddT.toFixed(2)}s cold.`
    : `__DuckDB__ keeps it on time: ${ddT.toFixed(2)}s cold vs TripGrid's ${liveT.toFixed(2)}s live.`;
  const mems = [
    { name: "TripGrid", m: live.peak_rss_mb },
    { name: "DuckDB", m: ddCold.peak_rss_mb },
    { name: "pandas", m: pdCold?.peak_rss_mb },
  ].filter((e): e is { name: string; m: number } => typeof e.m === "number");
  mems.sort((a, b) => a.m - b.m);
  const memWin = mems[0];
  const mem =
    memWin && memWin.name === "TripGrid"
      ? `On memory, __TripGrid__ wins at ${fmt(Math.round(memWin.m))} MB live.`
      : memWin
        ? `On memory, __${memWin.name}__ wins at ${fmt(Math.round(memWin.m))} MB; TripGrid peaks at ${fmt(Math.round(live.peak_rss_mb))} MB live.`
        : `Memory ${fmt(Math.round(live.peak_rss_mb))} MB live vs ${fmt(Math.round(tgCold.peak_rss_mb))} MB cold.`;
  let reason = "";
  if (tgWonLive) {
    reason = WHY[id] ?? "";
  } else if (!tgWonCold) {
    reason = COLD_WHY[id] ?? "";
  } else {
    reason = "TripGrid's live run did not beat its own cold time.";
  }
  return reason ? `${verdict} ${warm}\n${mem} ${reason}` : `${verdict} ${warm}\n${mem}`;
}

function LiveView({
  presetsCold,
  runs,
  expanded,
  onExpand,
  onCollapse,
}: {
  presetsCold: PresetsCold | null;
  runs: Record<string, LiveRun>;
} & Pick<ListProps, "expanded" | "onExpand" | "onCollapse">) {
  if (!presetsCold) {
    return (
      <p className="bnote">
        Cold runs for the presets have not been generated on this machine yet.
      </p>
    );
  }
  return (
    <div>
      {/* <p className="bnote mode-note">
        Live — only genuine executions land here.  DuckDB and pandas show their cold scores. Peak memory for a live run is the
        whole server&rsquo;s, and answers served from the cache don&rsquo;t count.
      </p> */}
      <ExperimentList expanded={expanded} onExpand={onExpand} onCollapse={onCollapse}>
        {(id, i) => {
          const cold = presetsCold.presets[id];
          if (!cold) return null;
          const engines = enginesOf(cold);
          const tgCold = engines.tripgrid;
          const ddCold = engines.duckdb;
          const live = runs[id];
          const rows: Row[] = [
            {
              id: "tripgrid",
              label: "TripGrid",
              wall: live?.wall_seconds,
              peak: live?.peak_rss_mb,
              coldWall: tgCold?.wall_seconds,
              coldPeak: tgCold?.peak_rss_mb,
            },
            {
              id: "duckdb",
              label: "DuckDB",
              wall: ddCold?.wall_seconds,
              peak: ddCold?.peak_rss_mb,
            },
            {
              id: "pandas",
              label: "pandas",
              wall: engines.pandas?.wall_seconds,
              peak: engines.pandas?.peak_rss_mb,
            },
          ];
          const when =
            live &&
            new Date(live.last_run_at).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            });
          return (
            <div className="bquery" key={id}>
              <div className="bquery-head">
                <span className="bq">{String(i + 1).padStart(2, "0")}</span>
                <h3>{cold.title}</h3>
                <span className="headtags">
                  {live && (
                    <span className="livemeta">
                      {live.runs} live run{live.runs === 1 ? "" : "s"} · latest {when}
                    </span>
                  )}
                  <span className="livemeta">{rangeLine(cold, tgCold)}</span>
                </span>
              </div>
              <p className="bnote">
                <NoteText text={liveNote(id, live, tgCold, ddCold, engines.pandas)} />
              </p>
              <Charts rows={rows} />
            </div>
          );
        }}
      </ExperimentList>
    </div>
  );
}
