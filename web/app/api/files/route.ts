import { NextRequest, NextResponse } from 'next/server';
import fs from 'node:fs/promises';
import path from 'node:path';

const DATA_ROOT = '/data';

export async function GET(req: NextRequest) {
    const url = new URL(req.url);
    const p = url.searchParams.get('path');
    if (!p) return new NextResponse('Missing path', { status: 400 });

    // Нормализуем и не даём выбраться из /data
    const resolved = path.resolve(p);
    if (!resolved.startsWith(DATA_ROOT)) {
        return new NextResponse('Forbidden', { status: 403 });
    }

    try {
        const content = await fs.readFile(resolved);
        const ext = path.extname(resolved).toLowerCase();
        let contentType = 'application/octet-stream';
        if (ext === '.json') contentType = 'application/json; charset=utf-8';
        if (ext === '.md') contentType = 'text/markdown; charset=utf-8';
        if (ext === '.mp3') contentType = 'audio/mpeg';
        if (ext === '.wav') contentType = 'audio/wav';

        return new NextResponse(content, {
            status: 200,
            headers: {
                'Content-Type': contentType,
                'Content-Disposition': `inline; filename="${path.basename(resolved)}"`
            }
        });
    } catch (e: any) {
        return new NextResponse(`Not found: ${e?.message ?? ''}`, { status: 404 });
    }
}
