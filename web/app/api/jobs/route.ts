import { NextRequest, NextResponse } from 'next/server';
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL!;

export async function POST(req: NextRequest) {
    const formData = await req.formData(); // file, audio_name, make_markdown
    const r = await fetch(`${API_BASE}/jobs`, { method: 'POST', body: formData });
    const j = await r.json();
    return NextResponse.json(j, { status: r.status });
}
