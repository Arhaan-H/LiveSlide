import { readFile } from "node:fs/promises";
import path from "node:path";
import { cookies } from "next/headers";
import { NextResponse } from "next/server";

const allowed = new Set(["metrics.json", "scores.json", "model.joblib"]);

export async function GET(_request: Request, context: { params: Promise<{ name: string }> }) {
  const { name } = await context.params;
  if (!allowed.has(name)) return NextResponse.json({ error: "Output not found" }, { status: 404 });
  const token = (await cookies()).get("liveslide_token")?.value;
  if (!token) return NextResponse.json({ error: "Authentication required" }, { status: 401 });
  const api = process.env.API_INTERNAL_URL || "http://localhost:8000/api/v1";
  const session = await fetch(`${api}/auth/me`, { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!session.ok) return NextResponse.json({ error: "Authentication required" }, { status: 401 });
  const root = process.env.MODEL_RESULTS_DIR || path.resolve(process.cwd(), "../services/model/results");
  try {
    const content = await readFile(path.join(root, "SYNTHETIC-demo", name));
    const contentType = name.endsWith(".json") ? "application/json; charset=utf-8" : "application/octet-stream";
    return new NextResponse(new Uint8Array(content), {
      headers: { "Content-Type": contentType, "Content-Disposition": `attachment; filename="${name}"`, "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ error: "Run make ml-demo to generate this output" }, { status: 404 });
  }
}
