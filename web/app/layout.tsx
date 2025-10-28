import './globals.css';
import type { Metadata } from 'next';

export const metadata: Metadata = {
    title: 'Lecture → Markdown',
    description: 'Преобразование аудио лекций в структурированный Markdown'
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        <html lang="ru">
            <body className="min-h-dvh">
                <div className="mx-auto max-w-4xl px-4 py-8">
                    <header className="mb-6">
                        <h1 className="text-2xl font-semibold">Lecture → Markdown</h1>
                        <p className="text-sm text-neutral-500">
                            Загрузите аудио — получите готовый md-документ с оглавлением и таймкодами
                        </p>
                    </header>
                    {children}
                </div>
            </body>
        </html>
    );
}
