"use client";

import { useEffect, useMemo, useRef, useState } from "react";

type CellFeature = {
  geometry?: { type?: string; coordinates?: number[][][] };
  properties?: { cell_id?: string; risk_p?: number | null; action?: string | null; synthetic?: boolean };
};

const TILE = 256;
const CENTER: [number, number] = [26.15, 92.8];

function worldPixel(lon: number, lat: number, zoom: number): [number, number] {
  const scale = TILE * 2 ** zoom;
  const sin = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * scale, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * scale];
}

function riskColor(risk: number | null | undefined): string {
  if (risk == null) return "#28785c";
  if (risk >= 0.8) return "#c33f36";
  if (risk >= 0.6) return "#df8c32";
  if (risk >= 0.3) return "#e1bc4b";
  return "#3e9362";
}

export default function RiskMap({ cells }: { cells: CellFeature[] }) {
  const [zoom, setZoom] = useState(7);
  const [selected, setSelected] = useState<CellFeature | null>(null);
  const [tilesFailed, setTilesFailed] = useState(false);
  const container = useRef<HTMLDivElement>(null);
  const [dimensions, setDimensions] = useState({ width: 900, height: 430 });
  useEffect(() => {
    const node = container.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => {
      const width = Math.max(320, entry.contentRect.width);
      setDimensions({ width, height: width * 430 / 900 });
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  const centerPx = worldPixel(CENTER[1], CENTER[0], zoom);
  const origin: [number, number] = [centerPx[0] - dimensions.width / 2, centerPx[1] - dimensions.height / 2];

  const tiles = useMemo(() => {
    const minX = Math.floor(origin[0] / TILE);
    const maxX = Math.floor((origin[0] + dimensions.width) / TILE);
    const minY = Math.floor(origin[1] / TILE);
    const maxY = Math.floor((origin[1] + dimensions.height) / TILE);
    const count = 2 ** zoom;
    const result: { x: number; y: number; left: number; top: number }[] = [];
    for (let y = minY; y <= maxY; y += 1) {
      if (y < 0 || y >= count) continue;
      for (let x = minX; x <= maxX; x += 1) {
        result.push({ x: ((x % count) + count) % count, y, left: x * TILE - origin[0], top: y * TILE - origin[1] });
      }
    }
    return result;
  }, [zoom, origin[0], origin[1], dimensions.width, dimensions.height]);

  const overlays = cells.map((cell) => {
    const ring = cell.geometry?.coordinates?.[0] ?? [];
    const points = ring.map(([lon, lat]) => {
      const point = worldPixel(lon, lat, zoom);
      return `${point[0] - origin[0]},${point[1] - origin[1]}`;
    }).join(" ");
    const risk = cell.properties?.risk_p;
    return { cell, points, fill: riskColor(risk), risk };
  }).filter((item) => item.points.length > 0);

  return <div className="riskMapShell">
    <div ref={container} className={`riskMap ${tilesFailed ? "tilesUnavailable" : ""}`} style={{ aspectRatio: "900 / 430" }}>
      {tiles.map((tile, index) => <img key={`${zoom}-${tile.x}-${tile.y}-${index}`}
        className="mapTile" src={`https://tile.openstreetmap.org/${zoom}/${tile.x}/${tile.y}.png`}
        alt="" draggable={false} style={{ left: tile.left, top: tile.top }}
        onError={() => setTilesFailed(true)} />)}
      <svg className="riskOverlay" viewBox={`0 0 ${dimensions.width} ${dimensions.height}`} preserveAspectRatio="none" aria-label="Landslide risk cells">
        {overlays.map(({ cell, points, fill, risk }) => <polygon key={cell.properties?.cell_id} points={points}
          fill={fill} fillOpacity={risk == null ? 0.22 : 0.48} stroke={fill} strokeWidth={risk != null && risk >= 0.8 ? 1.8 : 0.8}
          onClick={() => setSelected(cell)} className="riskCellPolygon">
          <title>{`${cell.properties?.cell_id ?? "Cell"} · ${risk == null ? "No score" : `${Math.round(risk * 100)}% risk`}`}</title>
        </polygon>)}
      </svg>
      <div className="mapZoom"><button onClick={() => setZoom((value) => Math.min(12, value + 1))} aria-label="Zoom in">+</button><button onClick={() => setZoom((value) => Math.max(6, value - 1))} aria-label="Zoom out">−</button></div>
      {selected && <button className="mapSelection" onClick={() => setSelected(null)}>{selected.properties?.cell_id} · {selected.properties?.risk_p == null ? "No score" : `${Math.round(selected.properties.risk_p * 100)}% risk`} ×</button>}
      <div className="mapAttribution">{tilesFailed && <span>Map tiles unavailable · showing cell grid</span>} © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a></div>
    </div>
    <div className="mapLegend"><span><i style={{ background: "#3e9362" }} />&lt;30%</span><span><i style={{ background: "#e1bc4b" }} />30–59%</span><span><i style={{ background: "#df8c32" }} />60–79%</span><span><i style={{ background: "#c33f36" }} />≥80%</span><small>{cells.length} cells · Assam bounding region</small></div>
  </div>;
}
