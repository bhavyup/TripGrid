import { useMemo, useState, type MouseEvent as ReactMouseEvent } from "react";
import type { SpecDict, ZoneMap } from "../api";
import {
  NYC_BOROUGHS,
  resolveActiveGeography,
  type NycBoroughName,
} from "../utils/instrument";
import {
  REAL_AIRPORTS,
  REAL_BOROUGH_STENCILS,
  REAL_BRIDGES,
  REAL_SCALE_BAR_UNITS,
  REAL_ZONE_BOUNDARIES,
} from "../utils/nycRealZones";

interface Props {
  phase: "ready" | "scanning" | "done";
  effectiveSpec: SpecDict | null;
  zones: ZoneMap;
  isAudit: boolean;
  /** 0..1 progress of stencil pen-tracing animation */
  tracePct: number;
  /** 0..1 progress of overall scan */
  progress: number;
  compact?: boolean;
}

/**
 * Real NYC geometry: the TLC official taxi-zone shapes, unioned per borough.
 * Same 380x340 viewBox; zone boundaries, parks, airports and bridges are all
 * projected from the same file (utils/nycRealZones.ts).
 */
const BOROUGH_STENCILS = REAL_BOROUGH_STENCILS;

// Bridges as short ticks at their real crossing points.
const BRIDGES: { name: string; d: string }[] = Object.entries(REAL_BRIDGES).map(
  ([name, { x, y }]) => ({ name, d: `M ${x - 7} ${y} L ${x + 7} ${y}` }),
);

const AIRPORTS: {
  code: "JFK" | "LGA" | "EWR";
  x: number;
  y: number;
  borough: string;
}[] = [
  { code: "LGA", ...REAL_AIRPORTS.LGA, borough: "Queens" },
  { code: "JFK", ...REAL_AIRPORTS.JFK, borough: "Queens" },
  { code: "EWR", ...REAL_AIRPORTS.EWR, borough: "Newark" },
];

export default function StencilNycMap({
  phase,
  effectiveSpec,
  zones,
  isAudit,
  tracePct,
  progress,
  compact = false,
}: Props) {
  const [hovered, setHovered] = useState<NycBoroughName | null>(null);

  // 3D parallax tilt, restored from the pre-step-1 theater: the map rests
  // FLAT and only leans while the cursor is over it (a rest lean made the
  // frame spill out of its box); reduced-motion users stay flat.
  const [tilt, setTilt] = useState({ rx: 0, ry: 0 });
  const prefersReducedMotion =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const handleMapMove = (e: ReactMouseEvent<HTMLDivElement>) => {
    if (prefersReducedMotion) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width - 0.5;
    const ny = (e.clientY - rect.top) / rect.height - 0.5;
    setTilt({ rx: -ny * 10, ry: nx * 12 });
  };
  const resetTilt = () => setTilt({ rx: 0, ry: 0 });

  const geo = useMemo(
    () => resolveActiveGeography(effectiveSpec, zones, isAudit),
    [effectiveSpec, zones, isAudit],
  );

  const activeBoroughs = useMemo(() => new Set(geo.boroughs), [geo.boroughs]);
  const activeAirports = useMemo(() => new Set(geo.airports), [geo.airports]);

  // Effective trace ratio: in ready state show full crisp stencil outline;
  // during scanning trace smoothly from 0 -> 1; in done state lock at 1.
  const drawRatio = phase === "ready" ? 1 : phase === "done" ? 1 : tracePct;
  const dashOffset = (1 - drawRatio) * 100;
  const fillOpacity =
    phase === "ready"
      ? 0.16
      : phase === "done"
        ? 0.24
        : 0.04 + Math.max(0, (drawRatio - 0.35) / 0.65) * 0.22;

  // 8T BUS collector sits in the empty Atlantic corner (bottom-right) now:
  // the zoomed map reaches the top-right where it used to sit.
  const busX = 335;
  const busY = 312;

  return (
    <div
      className={`stencil-map-wrap${compact ? " compact" : ""}`}
      onMouseMove={handleMapMove}
      onMouseLeave={resetTilt}
    >
      <div className="theater-pane-head">
        <span className="theater-kicker">NYC CARTOGRAPHIC STENCIL</span>
        <span className="theater-badge">
          {hovered
            ? `${hovered.toUpperCase()} · ${activeBoroughs.has(hovered) ? "IN SCOPE" : "PRUNED"}`
            : geo.prunedCount === 0
              ? `${NYC_BOROUGHS.length} / 5 BOROUGHS`
              : `${geo.boroughs.length} ACTIVE · ${geo.prunedCount} PRUNED`}
        </span>
      </div>

      <div
        className="stencil-frame"
        style={{
          transform: `perspective(1000px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)`,
        }}
      >
        <svg
          className="stencil-svg"
          viewBox="0 0 380 340"
          role="img"
          aria-label={`NYC Stencil Map: ${geo.boroughs.join(", ") || "airports"} active`}
        >
          <defs>
            {/* Subtle cartographic drafting grid */}
            <pattern
              id="stencilGrid"
              width="24"
              height="24"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M 24 0 L 0 0 0 24"
                fill="none"
                stroke="rgba(233, 227, 214, 0.055)"
                strokeWidth="0.65"
              />
            </pattern>

            {/* Architectural diagonal stencil hatch for active boroughs */}
            <pattern
              id="stencilHatchActive"
              width="6"
              height="6"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(42)"
            >
              <line
                x1="0"
                y1="0"
                x2="0"
                y2="6"
                stroke="#ffb224"
                strokeWidth="1.05"
                strokeOpacity="0.48"
              />
            </pattern>

            {/* Subtle muted hatch for pruned boroughs so they remain clearly legible */}
            <pattern
              id="stencilHatchPruned"
              width="7"
              height="7"
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(-38)"
            >
              <line
                x1="0"
                y1="0"
                x2="0"
                y2="7"
                stroke="#a79e8d"
                strokeWidth="0.6"
                strokeOpacity="0.16"
              />
            </pattern>
          </defs>

          <rect x="0" y="0" width="380" height="340" fill="url(#stencilGrid)" />

          <text x="186" y="88" className="stencil-water-lbl" transform="rotate(-82 186 88)">
            HUDSON R.
          </text>
          <text x="106" y="324" className="stencil-water-lbl">
            LOWER NY BAY
          </text>

          {/* Bridges */}
          {BRIDGES.map((br) => (
            <path key={br.name} d={br.d} className="stencil-bridge" />
          ))}

          {/* Five NYC Borough Stencils */}
          {BOROUGH_STENCILS.map((b, idx) => {
            const active = activeBoroughs.has(b.name);
            return (
              <g
                key={b.name}
                className={`stencil-borough${active ? " active" : " pruned"}`}
                onMouseEnter={() => setHovered(b.name)}
                onMouseLeave={() => setHovered(null)}
              >
                {/* Base architectural stencil silhouette (always visible) */}
                <path
                  d={b.path}
                  className="stencil-base"
                  fill={active ? "url(#stencilHatchActive)" : "url(#stencilHatchPruned)"}
                  style={{
                    fillOpacity: active ? fillOpacity : 0.85,
                  }}
                />

                {/* Interior stencil details (parks, arterials) */}
                {b.detailPaths?.map((dp, di) => (
                  <path key={di} d={dp} className="stencil-detail" />
                ))}

                {/* Animated Pen-Tracing Stencil Contour */}
                {active && (
                  <path
                    d={b.path}
                    pathLength={100}
                    className={`stencil-trace${phase === "scanning" ? " tracing" : ""}`}
                    style={{
                      strokeDasharray: "100",
                      strokeDashoffset: dashOffset,
                      transition:
                        phase === "ready"
                          ? "stroke-dashoffset 450ms cubic-bezier(0.16, 1, 0.3, 1)"
                          : undefined,
                    }}
                  />
                )}

                {/* Corner registration ticks when active */}
                {active && (
                  <circle
                    cx={b.busAnchorX}
                    cy={b.busAnchorY}
                    r={phase === "scanning" ? 3 : 2.2}
                    className="stencil-node"
                  />
                )}

                {/* Borough code label */}
                <text
                  x={b.labelX}
                  y={b.labelY}
                  textAnchor="middle"
                  className="stencil-blabel"
                >
                  {b.code}
                </text>

                {/* Stream arc to 8-Thread Kernel Collector */}
                {active && (phase === "scanning" || phase === "done") && (
                  <path
                    d={`M ${b.busAnchorX} ${b.busAnchorY} Q ${(b.busAnchorX + busX) / 2} ${Math.min(b.busAnchorY, busY) - 24}, ${busX} ${busY}`}
                    pathLength={100}
                    className={`stencil-stream${phase === "scanning" ? " live" : " settled"}`}
                    style={{
                      opacity: phase === "done" ? 0.35 : Math.min(0.85, progress * 1.4),
                      animationDelay: `${idx * 90}ms`,
                    }}
                  />
                )}
              </g>
            );
          })}

          {/* Real zone boundaries — all 263 TLC zones, faint background texture */}
          <path d={REAL_ZONE_BOUNDARIES} className="stencil-zones" />

          {/* Airport Runway Stencils */}
          {AIRPORTS.map((ap, apIdx) => {
            const active = activeAirports.has(ap.code);
            return (
              <g
                key={ap.code}
                className={`stencil-airport${active ? " active" : " pruned"}`}
              >
                {active && (phase === "scanning" || phase === "done") && (
                  <path
                    d={`M ${ap.x} ${ap.y} Q ${(ap.x + busX) / 2} ${Math.min(ap.y, busY) - 18}, ${busX} ${busY}`}
                    pathLength={100}
                    className={`stencil-stream${phase === "scanning" ? " live" : " settled"}`}
                    style={{
                      opacity: phase === "done" ? 0.35 : Math.min(0.82, progress * 1.4),
                      animationDelay: `${apIdx * 110}ms`,
                    }}
                  />
                )}
                {active && phase === "scanning" && (
                  <circle
                    cx={ap.x}
                    cy={ap.y}
                    r="11"
                    className="nyc-beacon-ring"
                  />
                )}
                {active && (
                  <rect
                    x={ap.x - 7}
                    y={ap.y - 7}
                    width="14"
                    height="14"
                    className="stencil-airport-box"
                  />
                )}
                {/* Crossed runway stencil */}
                <path
                  d={`M ${ap.x - 5} ${ap.y - 3} L ${ap.x + 5} ${ap.y + 3} M ${ap.x - 4} ${ap.y + 4} L ${ap.x + 4} ${ap.y - 4}`}
                  className="stencil-runway"
                />
                <circle cx={ap.x} cy={ap.y} r="2.2" className="nyc-beacon-dot" />
                <text x={ap.x + 10} y={ap.y + 3} className="stencil-airport-lbl">
                  {ap.code}
                </text>
              </g>
            );
          })}

          {/* 8-Thread Kernel Collector Reticle */}
          <g className={`stencil-bus${phase === "scanning" ? " live" : ""}`}>
            <rect
              x={busX - 20}
              y={busY - 11}
              width="40"
              height="22"
              className="nyc-bus-box"
            />
            <text
              x={busX}
              y={busY + 3.5}
              textAnchor="middle"
              className="nyc-bus-txt"
            >
              8T BUS
            </text>
          </g>

          {/* Drafting Corner Crosshairs & Scale Bar */}
          <text x="12" y="16" className="nyc-coord">
            40°42&prime;N · 74°00&prime;W · TLC ZONES
          </text>
          <g transform="translate(150, 322)">
            <line x1="0" y1="0" x2={REAL_SCALE_BAR_UNITS} y2="0" stroke="rgba(167, 158, 141, 0.45)" strokeWidth="1" />
            <line x1="0" y1="-3" x2="0" y2="3" stroke="rgba(167, 158, 141, 0.45)" strokeWidth="1" />
            <line x1={REAL_SCALE_BAR_UNITS / 2} y1="-2" x2={REAL_SCALE_BAR_UNITS / 2} y2="2" stroke="rgba(167, 158, 141, 0.45)" strokeWidth="1" />
            <line x1={REAL_SCALE_BAR_UNITS} y1="-3" x2={REAL_SCALE_BAR_UNITS} y2="3" stroke="rgba(167, 158, 141, 0.45)" strokeWidth="1" />
            <text x={REAL_SCALE_BAR_UNITS + 4} y="3" className="nyc-coord">
              10 MI
            </text>
          </g>
        </svg>
      </div>

      <div className="nyc-legend">
        <span>
          <i className="sw-b active" /> Traced &amp; scanned
        </span>
        <span>
          <i className="sw-b pruned" /> Pruned before read
        </span>
        <span className="legend-trace-pct mono">
          {phase === "scanning"
            ? `TRACE ${Math.round(drawRatio * 100)}%`
            : phase === "done"
              ? "TRACE LOCKED"
              : "STENCIL READY"}
        </span>
      </div>
    </div>
  );
}
