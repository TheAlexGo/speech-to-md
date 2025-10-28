import { NextRequest, NextResponse } from 'next/server';
import fs from 'node:fs/promises';

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:5000';

/**
 * Прокси POST /api/process → FastAPI /process
 * Дополнительно читает готовый markdown из volume /data и возвращает его текстом.
 */
export async function POST(req: NextRequest) {
    try {
        const formData = await req.formData();
        const backendRes = await fetch(`${API_BASE}/process`, {
            method: 'POST',
            body: formData
        });
        console.log(backendRes);

        const payload = await backendRes.json();

        // попытаемся прочитать итоговый md из volume
        let markdownContent: string | undefined;
        const mdPath = payload?.data?.markdown_path as string | undefined;

        if (mdPath) {
            try {
                markdownContent = await fs.readFile(mdPath, 'utf8');
            } catch {
                // игнорируем — файл может ещё писаться или постобработка выключена
            }
        }

        return NextResponse.json(
            { ...payload, markdownContent },
            { status: backendRes.ok ? 200 : backendRes.status }
        );
    } catch (e: any) {
        return NextResponse.json(
            { ok: false, error: e?.message ?? 'Unhandled error' },
            { status: 500 }
        );
    }
}
