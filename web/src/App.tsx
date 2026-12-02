import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchBuilder,
  fetchLive,
  fetchMeta,
  fetchPresetsCold,
  fetchPresets,
  fetchZones,
  runPreset,
  runSpec,
  validateSpec,
  type BuilderCatalogue,
  type LiveRun,
  type PresetsCold,
  type Meta,
  type PresetInfo,
  type SpecDict,
  type SpecJobPayload,
  type ValidateResult,
  type ZoneMap,
} from "./api";
import {
  DEFAULT_DRAFT,
  type BuilderDraft,
} from "./components/BuilderPanel";
import InstrumentConsole from "./components/InstrumentConsole";
// Lazy-load below-fold Evidence to shrink the initial bundle.
const Benchmarks = lazy(() => import("./components/Benchmarks"));
import { useInView } from "./utils/motion";

const fmt = (n: number) => n.toLocaleString("en-US");

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [zones, setZones] = useState<ZoneMap>({});
  const [presetsCold, setPresetsCold] = useState<PresetsCold | null>(null);
  const [live, setLive] = useState<Record<string, Record<string, LiveRun>>>({});
  const [presets, setPresets] = useState<PresetInfo[]>([]);
  const [catalogue, setCatalogue] = useState<BuilderCatalogue | null>(null);

  const [mode, setMode] = useState<"presets" | "builder">("presets");
  const [presetId, setPresetId] = useState("congestion_verdict");
  const [range, setRange] = useState<[string, string] | null>(null);
  const [draft, setDraft] = useState<BuilderDraft>({ ...DEFAULT_DRAFT });
  const [gate, setGate] = useState<ValidateResult | null>(null);
  const [running, setRunning] = useState(false);
  const [fresh, setFresh] = useState(false);
  const [filesDone, setFilesDone] = useState(0);
  const [filesTotal, setFilesTotal] = useState(0);
  // Live rows scanned and peak RSS so far, from the progress stream.
  // Null until the first event of a run (or for runs that cannot
  // report them); the console falls back to the payload stats.
  const [liveRows, setLiveRows] = useState<number | null>(null);
  const [livePeak, setLivePeak] = useState<number | null>(null);
  const [status, setStatus] = useState("Idle. Pick a question and run it");
  const [payload, setPayload] = useState<SpecJobPayload | null>(null);
  // Surface background-load failures instead of silently swallowing them.
  const [loadError, setLoadError] = useState(false);
  const cacheRef = useRef(new Map<string, SpecJobPayload>());
  const methodRef = useRef<HTMLDivElement>(null);
  const methodInView = useInView(methodRef, 0.14);

  const refreshLive = useCallback(() => {
    fetchLive()
      .then(setLive)
      .catch(() => setLoadError(true));
  }, []);

  useEffect(() => {
    const onLoadError = () => setLoadError(true);
    fetchMeta().then(setMeta).catch(onLoadError);
    fetchZones().then(setZones).catch(onLoadError);
    fetchPresetsCold().then(setPresetsCold).catch(onLoadError);
    fetchPresets().then(setPresets).catch(onLoadError);
    fetchBuilder().then(setCatalogue).catch(onLoadError);
    refreshLive();
  }, [refreshLive]);

  const activePreset = presets.find((p) => p.id === presetId);
  const isAudit = mode === "presets" && activePreset?.kind === "audit";

  /** The recipe the current controls describe — a preset with the
   * map's range laid over it, or the builder's draft. The audit
   * has no single recipe (four small counts), so it has none. */
  const effectiveSpec: SpecDict | null = useMemo(() => {
    if (mode === "builder") {
      return {
        range: range ?? "all",
        measures: draft.measures,
        dimensions: draft.dimensions,
        filters: draft.filters,
        top_k: draft.top_k,
        sort: draft.sort,
      };
    }
    if (!activePreset || isAudit || !activePreset.spec) return null;
    return { ...activePreset.spec, range: range ?? activePreset.spec.range };
  }, [mode, draft, range, activePreset, isAudit]);

  const signature =
    mode === "builder"
      ? `spec:${JSON.stringify(effectiveSpec)}`
      : `preset:${presetId}:${range ? range.join("..") : "default"}`;

  // Price the current recipe as the controls move — the gate meter
  // in the command bar reflects this verdict live.
  useEffect(() => {
    if (!effectiveSpec) {
      setGate(null);
      return;
    }
    let alive = true;
    const t = window.setTimeout(() => {
      validateSpec(effectiveSpec)
        .then((g) => {
          if (alive) setGate(g);
        })
        // Don't keep a stale "ok" gate if pricing fails; force re-price.
        .catch(() => {
          if (alive) setGate(null);
        });
    }, 180);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [effectiveSpec]);

  // Show a remembered answer instantly when switching back.
  useEffect(() => {
    const remembered = cacheRef.current.get(signature);
    setPayload(remembered ?? null);
    setFilesDone(remembered ? (remembered.stats.files_read ?? 0) : 0);
    setFilesTotal(remembered ? remembered.stats.partitions_selected : 0);
    setLiveRows(null);
    setLivePeak(null);
    setStatus(
      remembered
        ? "Answered from memory. The engine keeps recent answers"
        : "Idle. Pick a question and run it",
    );
  }, [signature]);

  // forceFresh bypasses the server cache: the Run again button in
  // the theater always re-reads the files, even when the Fresh
  // toggle is off. NOTE: run is wired straight into onClick
  // handlers, so React passes the click event as the first
  // argument — only a real boolean counts as forceFresh, or the
  // event object lands in the POST body and JSON.stringify throws
  // on its circular DOM fiber (caught live 24 Nov: "Converting
  // circular structure to JSON ... HTMLButtonElement").
  const run = useCallback(async (forceFresh?: boolean) => {
    if (running) return;
    if (mode === "presets" && !activePreset) return;
    if (mode === "builder" && !effectiveSpec) return;
    if (!isAudit && gate && !gate.ok) return;
    const useFresh = typeof forceFresh === "boolean" ? forceFresh : fresh;
    setRunning(true);
    setPayload(null);
    setFilesDone(0);
    setFilesTotal(0);
    setLiveRows(null);
    setLivePeak(null);
    setStatus("Reading. The engine is scanning the selected files");
    const prog = (
      done: number,
      total: number,
      rows: number | null,
      peak: number | null,
    ) => {
      setFilesDone(done);
      setFilesTotal(total);
      if (rows != null) setLiveRows(rows);
      if (peak != null) setLivePeak(peak);
    };
    try {
      const result =
        mode === "builder"
          ? await runSpec(effectiveSpec as SpecDict, prog, useFresh)
          : await runPreset(presetId, isAudit ? null : range, prog, useFresh);
      cacheRef.current.set(signature, result);
      setPayload(result);
      // A real preset execution may have landed in the Evidence
      // section's Live view (the four original questions, run over
      // exactly one year, count as live runs there).
      if (!result.cached && mode === "presets") refreshLive();
      setFilesDone(result.stats.files_read ?? 0);
      setFilesTotal(result.stats.partitions_selected);
      setStatus(
        result.cached
          ? "Answered from memory. No file was re-read"
          : `Done. ${fmt(result.stats.rows_scanned)} rows scanned in ${result.stats.wall_seconds.toFixed(2)}s`,
      );
    } catch (err) {
      // Keep diagnostic detail out of the user-facing status; log it.
      console.error("TripGrid query failed:", err);
      setStatus("Failed. The query did not complete. Try again, or reload the page.");
    } finally {
      setRunning(false);
    }
  }, [running, mode, activePreset, effectiveSpec, gate, presetId, isAudit, range, fresh, signature, refreshLive]);

  // Run the same question again, fresh from disk. The theater's
  // Run again button calls this; the month map comes back for the
  // re-read and the answer lands in the right pane again.
  const runAgain = useCallback(() => {
    void run(true);
  }, [run]);

  const freshness = meta?.freshness;
  const freshnessLine = !freshness
    ? null
    : freshness.error
      ? "Freshness. The last check could not reach the city feed"
      : freshness.checked_at
        ? `${freshness.updated && freshness.updated.length > 0
          ? `${freshness.updated.length} month${freshness.updated.length > 1 ? "s" : ""} brought up to date`
          : "archive up to date"
        }`
        : null;

  return (
    <div className="frame">
      <a className="skip-link" href="#main">Skip to content</a>
      {/* ---------- top bar ---------- */}
      <header className="topbar">
        <div className="brand">
          TRIPGRID<sup>EST. 2026</sup>
        </div>
        <nav className="navlinks">
          <a href="#console">Console</a>
          <a href="#evidence">Evidence</a>
          <a href="#method">Method</a>
        </nav>
        <div className="topmeta">
          {meta
            ? `NYC TLC Yellow · ${meta.years[0]} / ${meta.years[meta.years.length - 1]}`
            : "NYC TLC Yellow"}
        </div>
      </header>

      <main id="main">
      {/* ---------- hero ---------- */}
      <div className="hero">
        <p className="label" style={{ marginBottom: 22 }}>
          Out-of-core analytics for New York City taxi trips
        </p>
        <div className="hero-grid">
          <h1 className="display">
            {meta ? (meta.total_rows / 1_000_000_000).toFixed(2) : "…"} <span className="amber">billion</span> trips.
            <br />
            <span className="serif-i">
              2 GB <span className="amber">Memory</span>,
            </span>
            <br />
            <span className="hl">zero</span> approximation.
          </h1>
          <aside className="hero-side">
            <span className="label">System contract</span>
            <div className="spec-ledger">
              <div className="spec-row">
                <span className="spec-k">Storage</span>
                <span className="spec-v">{meta ? `${fmt(meta.partitions)} ` : ""}Parquet partitions · ZSTD</span>
              </div>
              <div className="spec-row">
                <span className="spec-k">Kernels</span>
                <span className="spec-v">Numba + NumPy · Sparse bincount</span>
              </div>
              <div className="spec-row">
                <span className="spec-k">Parity gate</span>
                <span className="spec-v">{meta ? `${fmt(meta.queries.length)} / ${fmt(meta.queries.length)}` : "…"} queries verified vs DuckDB</span>
              </div>
              <div className="spec-row">
                <span className="spec-k">Honesty rule</span>
                <span className="spec-v">Where DuckDB wins, the log says so</span>
              </div>
            </div>
          </aside>
        </div>
        <div className="statstrip">
          <div className="stat">
            <span className="label">Trips indexed</span>
            <div className="v">{meta ? fmt(meta.total_rows) : "…"}</div>
          </div>
          <div className="stat">
            <span className="label">Partitions</span>
            <div className="v">{meta ? `${fmt(meta.partitions)} files` : "…"}</div>
          </div>
          <div className="stat">
            <span className="label">Memory ceiling</span>
            <div className="v">{meta ? `${fmt(meta.ceiling_mb)} MB` : "…"}</div>
          </div>
          <div className="stat">
            <span className="label">Preset questions</span>
            <div className="v">{presets.length}</div>
          </div>
          <div className="stat">
            <span className="label">Engines raced</span>
            <div className="v">03</div>
          </div>
        </div>
      </div>

      {/* ---------- console ---------- */}
      <section id="console" aria-label="The Instrument">
        <div className="section-head">
          <span className="idx">01</span>
          <h2>The Instrument</h2>
          <div className="rule" />
          <span className="tail">Ask. Watch it read. Believe the receipt.</span>
        </div>

        <InstrumentConsole
          meta={meta}
          zones={zones}
          presets={presets}
          catalogue={catalogue}
          mode={mode}
          onModeChange={setMode}
          presetId={presetId}
          onSelectPreset={setPresetId}
          range={range}
          onRangeChange={setRange}
          draft={draft}
          onDraftChange={setDraft}
          effectiveSpec={effectiveSpec}
          gate={gate}
          running={running}
          fresh={fresh}
          onToggleFresh={() => setFresh((f) => !f)}
          filesDone={filesDone}
          filesTotal={filesTotal}
          liveRows={liveRows}
          livePeak={livePeak}
          status={status}
          payload={payload}
          onRun={run}
          onRunAgain={runAgain}
        />
      </section>

      {/* ---------- benchmarks ---------- */}
      <section id="evidence" aria-label="The Evidence">
        <div className="section-head">
          <span className="idx">02</span>
          <h2>The Evidence</h2>
          <div className="rule" />
          <span className="tail">TripGrid vs DuckDB vs pandas: same files, same machine</span>
        </div>
        <Suspense fallback={<p className="inst-loading">Loading evidence…</p>}>
          <Benchmarks presetsCold={presetsCold} live={live} onShowLive={refreshLive} />
        </Suspense>
      </section>

      {/* ---------- method ---------- */}
      <section id="method" aria-label="The Method">
        <div className="section-head">
          <span className="idx">03</span>
          <h2>The Method</h2>
          <div className="rule" />
          <span className="tail">Four moves, no magic</span>
        </div>
        <div ref={methodRef} className={`steps steps-motion${methodInView ? " in" : ""}`}>
          <div className="step">
            <span className="n" aria-hidden="true">01</span>
            <h3>Partition</h3>
            <p>
              Every month of trips the city publishes is cut into files by pickup
              borough, in a slim exact format, with a small index recording each
              file's row count and fare range. Nothing is ever loaded whole.
            </p>
          </div>
          <div className="step">
            <span className="n" aria-hidden="true">02</span>
            <h3>Prune</h3>
            <p>
              Before reading a single row, the planner consults only the index and crosses
              out every file the question cannot need. Most questions never open most of
              the city.
            </p>
          </div>
          <div className="step">
            <span className="n" aria-hidden="true">03</span>
            <h3>Compute</h3>
            <p>
              Surviving files stream through counting kernels in quarter-million-row
              batches across eight threads: group-bys as single counting passes over
              packed integer keys, percentiles from sparse fare tables. Exact, always.
            </p>
          </div>
          <div className="step">
            <span className="n" aria-hidden="true">04</span>
            <h3>Prove</h3>
            <p>
              Every answer is re-derived by DuckDB from the same files and compared, digit
              by digit. A benchmark suite re-races all three engines on every change. If the
              numbers disagree, the answer does not ship.
            </p>
          </div>
        </div>
      </section>

      {loadError && (
        <p className="gate-banner load-error" role="alert">
          <span className="gate-banner-tag">LOAD ERROR</span>
          <span className="gate-banner-msg">Some data could not be loaded. The interface may be incomplete. Reload the page to try again.</span>
        </p>
      )}
      </main>

      <footer className="footer">
        {/* <span className="label">TripGrid — an engine that answers to a ceiling</span> */}
        <span className="label">Measured not claimed</span>
        <span className="label">Designed & built by <a href="https://github.com/bhavyup" target="_blank" rel="noopener noreferrer">Bhavya Upreti</a></span>
        {freshnessLine && <span className="label">{freshnessLine}</span>}
      </footer>
    </div>
  );
}
