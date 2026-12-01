import { readFile } from "node:fs/promises";
import path from "node:path";

export type ModelRun = {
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

export async function getModelRun(): Promise<ModelRun | null> {
  const outputDir = process.env.MODEL_RESULTS_DIR || path.resolve(process.cwd(), "../services/model/results");
  try {
    const body = await readFile(path.join(outputDir, "SYNTHETIC-demo", "metrics.json"), "utf8");
    return JSON.parse(body) as ModelRun;
  } catch {
    return null;
  }
}
