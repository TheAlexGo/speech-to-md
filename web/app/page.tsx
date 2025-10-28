'use client';

import dynamic from 'next/dynamic';
import remarkGfm from 'remark-gfm';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useDropzone } from 'react-dropzone';

const MDEditor = dynamic(() => import('@uiw/react-md-editor'), { ssr: false });

type ApiCreateJobResp = { ok: boolean; job_id?: string; error?: string };
type JobStatus =
    | 'idle'
    | 'queued'
    | 'uploading'
    | 'asr'
    | 'llm'
    | 'fallback'
    | 'done'
    | 'error';

export default function Page() {
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus>('idle');
  const [stage, setStage] = useState<'idle' | 'asr' | 'llm' | 'fallback'>('idle');
  const [progress, setProgress] = useState<number>(0);
  const [eta, setEta] = useState<string>('—');

  const [userPrompt, setUserPrompt] = useState<string>('');
  const [md, setMd] = useState<string>('');
  const [asrPath, setAsrPath] = useState<string | null>(null);
  const [mdPath, setMdPath] = useState<string | null>(null);

  const esRef = useRef<EventSource | null>(null);

  const attachToJob = async (id: string) => {
    if (!id) return;
    setJobId(id);
    localStorage.setItem('jobId', id);

    // Pull current status right away
    try {
      const r = await fetch(`/api/jobs/${id}/status`, { cache: 'no-store' });
      const j = await r.json();
      if (j.ok) {
        setStatus(j.status ?? 'idle');
        setProgress(j.progress ?? 0);
        setUserPrompt(typeof j.user_prompt === 'string' ? j.user_prompt : '');
        if (j.result?.asr_json_path) setAsrPath(j.result.asr_json_path);
        if (j.result?.markdown_path) {
          setMdPath(j.result.markdown_path);
          if (j.status === 'done') {
            const txt = await fetch(`/api/files?path=${encodeURIComponent(j.result.markdown_path)}`).then(res => res.text());
            setMd(txt);
          }
        }
      }
    } catch {
      // ignore
    }

    // Subscribe to SSE (proxied by /api/jobs/[id]/events)
    if (esRef.current) esRef.current.close();
    const es = new EventSource(`/api/jobs/${id}/events`);

    es.onmessage = async (ev) => {
      const data = JSON.parse(ev.data);

      if (typeof data.user_prompt === 'string') {
        setUserPrompt(data.user_prompt);
      }
      if (typeof data.progress === 'number') setProgress(data.progress);
      if (data.status) {
        setStatus(data.status);
        if (data.status === 'asr') setStage('asr');
        if (data.status === 'llm') setStage('llm');
        if (data.status === 'fallback') setStage('fallback');
      }

      // === NEW: asr-prep
      if (data.event === 'asr-prep' || data.event === 'asr-prep-progress') {
        setStage('asr');
        if (typeof data.eta_human === 'string') setEta(data.eta_human);
      }
      if (data.event === 'asr-prep-done') {
        setStage('asr');
        setEta('оцениваем…'); // дальше подхватит asr-warmup/asr-progress
      }

      // уже были:
      if (data.event === 'asr-warmup' || data.event === 'asr-start' || data.event === 'asr-progress') {
        setStage('asr');
        if (typeof data.eta_human === 'string') setEta(data.eta_human);
      }
      if (data.event === 'llm-start' || data.event === 'llm-progress') {
        setStage('llm');
        if (typeof data.eta_human === 'string') setEta(data.eta_human);
      }
      if (data.event === 'fallback-done') {
        setStage('fallback');
        setEta('—');
      }

      if (data.asr_json) setAsrPath(data.asr_json);
      if (data.markdown) setMdPath(data.markdown);
    };;
    es.addEventListener('end', async () => {
      es.close();
      esRef.current = null;
      try {
        const r = await fetch(`/api/jobs/${id}/status`, { cache: 'no-store' });
        const j = await r.json();
        if (j.ok && j.result?.markdown_path) {
          const txt = await fetch(`/api/files?path=${encodeURIComponent(j.result.markdown_path)}`).then(res => res.text());
          setMd(txt);
        }
        if (j.ok) {
          setUserPrompt(typeof j.user_prompt === 'string' ? j.user_prompt : '');
        }
        if (j.ok && j.status === 'done') {
          localStorage.removeItem('jobId');
        }
      } catch {
        // ignore
      }
    });
    es.onerror = () => {
      // silently keep; server will send 'end' at finish/error
    };
    esRef.current = es;
  };

  const onDrop = useCallback(async (accepted: File[]) => {
    if (!accepted.length) return;
    const file = accepted[0];

    // Reset UI
    setMd('');
    setMdPath(null);
    setAsrPath(null);
    setStatus('queued');
    setStage('idle');
    setProgress(1);
    setEta('—');

    // Create job
    const form = new FormData();
    form.append('file', file);
    form.append('audio_name', file.name);
    form.append('make_markdown', 'true'); // flip to 'false' to skip LLM
    const prompt = userPrompt.trim();
    if (prompt) {
      form.append('user_prompt', prompt);
      if (prompt !== userPrompt) {
        setUserPrompt(prompt);
      }
    }

    const r = await fetch('/api/jobs', { method: 'POST', body: form });
    const j: ApiCreateJobResp = await r.json();
    if (!j.ok || !j.job_id) {
      alert(j.error || 'Не удалось создать задачу');
      setStatus('error');
      return;
    }
    attachToJob(j.job_id);
  }, [userPrompt]);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'audio/*': ['.mp3', '.m4a', '.wav', '.aac', '.ogg'] },
    multiple: false
  });

  // Attach to existing job on load (recover after refresh)
  useEffect(() => {
    const saved = localStorage.getItem('jobId');
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved) attachToJob(saved);
  }, []);

  const downloadMd = () => {
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'lecture.md';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const statusText: Record<JobStatus, string> = {
    idle: 'Готов к загрузке',
    queued: 'В очереди',
    uploading: 'Загрузка файла…',
    asr: 'Распознавание речи…',
    llm: 'Постобработка…',
    fallback: 'Постобработка (fallback)…',
    done: 'Готово ✅',
    error: 'Ошибка ❌'
  };

  const stageLabel =
      stage === 'asr' ? 'Распознавание речи'
          : stage === 'llm' ? 'Постобработка'
              : stage === 'fallback' ? 'Постобработка (fallback)'
                  : '—';

  return (
      <div className="space-y-6" data-color-mode="light">
        {/* User prompt */}
        <section className="rounded-2xl border bg-white p-4">
          <label className="block text-sm font-medium text-neutral-700" htmlFor="userPrompt">
            Контекст для распознавания (необязательно)
          </label>
          <textarea
              id="userPrompt"
              className="mt-2 w-full rounded-lg border border-neutral-300 px-3 py-2 text-sm text-neutral-800 shadow-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-200"
              rows={3}
              value={userPrompt}
              onChange={(event) => setUserPrompt(event.target.value)}
              placeholder="Например: «Лекция по японскому языку, учебный стиль, преподаватель Мария»"
          />
          <p className="mt-2 text-xs text-neutral-500">
            Подсказка поможет LLM корректнее структурировать Markdown.
          </p>
        </section>

        {/* Upload */}
        <section
            {...getRootProps()}
            className={`cursor-pointer rounded-2xl border border-dashed p-8 transition ${
                isDragActive ? 'border-blue-500 bg-blue-50' : 'border-neutral-300 bg-white'
            }`}
        >
          <input {...getInputProps()} />
          <div className="text-center">
            <p className="text-lg font-medium">Перетащите аудио сюда или нажмите для выбора</p>
            <p className="mt-1 text-sm text-neutral-500">Поддерживаются .mp3, .wav, .m4a…</p>
          </div>
        </section>

        {/* Status + Controls */}
        <section className="rounded-2xl border bg-white p-4">
          <div className="flex items-center justify-between gap-3">
            <div className="text-sm text-neutral-700">
              <div className="font-medium">{statusText[status]}</div>
              {(status === 'asr' || status === 'llm' || status === 'fallback') && (
                  <div className="text-neutral-500">
                    Этап: <span className="font-medium">{stageLabel}</span>
                    {stage !== 'fallback' && <span> · Осталось ~ {eta}</span>}
                  </div>
              )}
              {jobId && <div className="text-xs text-neutral-400 mt-1">Job ID: {jobId}</div>}
            </div>
            <div className="flex items-center gap-2">
              {asrPath && (
                  <a
                      className="rounded-lg border px-3 py-1.5 text-sm hover:bg-neutral-50"
                      href={`/api/files?path=${encodeURIComponent(asrPath)}`}
                      target="_blank"
                  >
                    Скачать ASR JSON
                  </a>
              )}
              {md && (
                  <button
                      onClick={downloadMd}
                      className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
                  >
                    Скачать Markdown
                  </button>
              )}
            </div>
          </div>

          {/* Progress bar */}
          <div className="mt-3 h-2 w-full rounded-full bg-neutral-200 overflow-hidden">
            <div
                className="h-2 rounded-full transition-all"
                style={{
                  width: `${Math.min(100, Math.max(0, progress))}%`,
                  background: 'linear-gradient(to right, #60a5fa, #2563eb)'
                }}
            />
          </div>
        </section>

        {/* Editor */}
        <section className="rounded-2xl border bg-white p-0">
          <MDEditor
              value={md}
              onChange={(v) => setMd(v || '')}
              height={600}
              previewOptions={{ remarkPlugins: [remarkGfm] }}
          />
        </section>
      </div>
  );
}
