type ModelRun = {
  synthetic: boolean;
  warning?: string;
  source_metadata?: { cells?: number; days?: number; landslide_events?: number };
  train_rows?: number;
  holdout_rows?: number;
  holdout_start?: string;
  scored_cells?: number;
  features?: string[];
  tuning?: { best_params?: Record<string, number>; best_grouped_cv_score?: number };
  metrics?: { pod?: number; far?: number; csi?: number; hss?: number; pr_auc?: number; brier?: number; ece?: number };
};

function percent(value?: number) { return value == null ? "—" : `${(value * 100).toFixed(1)}%`; }
function score(value?: number) { return value == null ? "—" : value.toFixed(3); }

export default function ModelRunCard({ run }: { run: ModelRun | null }) {
  return <section className="panel modelRunPanel">
    <div className="panelHead"><div><span className="eyebrow">MODEL RUN</span><h2>Spark + LightGBM training results</h2></div>
      <span className="status synthetic">{run ? "completed · synthetic" : "no run found"}</span></div>
    {run ? <>
      <p className="modelRunWarning">{run.warning || "Generated demo data. Metrics are for software validation, not real world forecasting."}</p>
      <div className="modelRunStats">
        <div><small>Training rows</small><b>{run.train_rows?.toLocaleString() ?? "—"}</b></div>
        <div><small>Holdout rows</small><b>{run.holdout_rows?.toLocaleString() ?? "—"}</b></div>
        <div><small>Cells scored</small><b>{run.scored_cells?.toLocaleString() ?? "—"}</b></div>
        <div><small>Features used</small><b>{run.features?.length ?? "—"}</b></div>
      </div>
      <div className="modelMetricGrid">
        <div><small>PR-AUC</small><b>{score(run.metrics?.pr_auc)}</b></div>
        <div><small>Brier score</small><b>{score(run.metrics?.brier)}</b></div>
        <div><small>CSI</small><b>{score(run.metrics?.csi)}</b></div>
        <div><small>POD / FAR</small><b>{percent(run.metrics?.pod)} / {percent(run.metrics?.far)}</b></div>
      </div>
      <div className="modelRunFooter"><span>Grouped CV: {score(run.tuning?.best_grouped_cv_score)} · Holdout from {run.holdout_start ? new Date(run.holdout_start).toLocaleDateString() : "—"}</span>
        <span className="modelLinks"><a href="/api/model-output/metrics.json">Metrics JSON</a><a href="/api/model-output/scores.json">Cell scores</a><a href="/api/model-output/model.joblib">Model file</a></span></div>
      <details className="modelFeatureDetails"><summary>View model features and training settings</summary><p>{(run.features || []).join(" · ")}</p><p>Best parameters: {JSON.stringify(run.tuning?.best_params ?? {})}. Synthetic source: {run.source_metadata?.cells ?? 0} cells × {run.source_metadata?.days ?? 0} days; {run.source_metadata?.landslide_events ?? 0} generated events.</p></details>
    </> : <p className="empty">Run <code>make ml-demo</code> to generate training metrics and scores.</p>}
  </section>;
}
