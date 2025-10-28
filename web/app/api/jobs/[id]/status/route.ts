import { NextRequest, NextResponse } from 'next/server';
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL!;

export async function GET(_req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
    const { id } = await ctx.params; // ← важно!
    const r = await fetch(`${API_BASE}/jobs/${id}/status`, { cache: 'no-store' });
    const j = await r.json();
    return NextResponse.json(j, { status: r.status });
}
