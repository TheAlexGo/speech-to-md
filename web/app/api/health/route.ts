export async function GET() {
    // просто пробрасываем в FastAPI
    const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:5000';
    try {
        const r = await fetch(`${API_BASE}/health`, { next: { revalidate: 0 } });
        return new Response(await r.text(), { status: r.status });
    } catch (e: any) {
        return new Response(`unreachable: ${e?.message ?? e}`, { status: 502 });
    }
}
