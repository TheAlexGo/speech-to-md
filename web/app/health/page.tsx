'use client';

import { useEffect, useState } from 'react';

export default function Health() {
    const [status, setStatus] = useState<string>('Проверка…');

    useEffect(() => {
        fetch('/api/health').then(async (r) => {
            const t = await r.text();
            setStatus(`${r.status}: ${t}`);
        }).catch(e => setStatus(`Ошибка: ${String(e)}`));
    }, []);

    return (
        <div className="rounded-2xl border bg-white p-6">
            <h2 className="mb-2 text-lg font-semibold">Проверка API</h2>
            <pre className="text-sm">{status}</pre>
        </div>
    );
}
