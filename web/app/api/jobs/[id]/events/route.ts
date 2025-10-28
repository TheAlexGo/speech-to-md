import { NextRequest } from 'next/server';
export const runtime = 'nodejs';
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL!;

export async function GET(_req: NextRequest, ctx: { params: Promise<{ id: string }> }) {
    const { id } = await ctx.params; // ← важно!
    const upstream = await fetch(`${API_BASE}/jobs/${id}/events`, { cache: 'no-store' });
    if (!upstream.ok || !upstream.body) return new Response('upstream error', { status: 502 });

    const headers = new Headers(upstream.headers);
    headers.set('Cache-Control', 'no-cache');
    headers.set('Content-Type', 'text/event-stream');
    headers.set('Connection', 'keep-alive');
    return new Response(upstream.body, { headers });
}
