import { useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import clsx from 'clsx';
import type { Page, Study } from '../data/types';
import { PAGE_LABEL, useI18n } from '../i18n';
import { mmss } from '../lib/format';
import EEGCanvas, { type Band } from './EEGCanvas';
import Num from './Num';

type LType = 'seizure' | 'spikewave' | 'artifact' | 'postictal' | 'other';
type Status = 'pending' | 'accepted' | 'edited' | 'rejected' | 'added';

interface Item {
  id: string;
  source: 'model' | 'manual';
  start: number;
  end: number;
  type: LType;
  status: Status;
  modelType: LType | null;
  modelStart: number;
  modelEnd: number;
  conf: number;
  z: number;
  channels: string[];
  preview?: { t0: number; fs: number; data: number[][] };
}

interface ApiEvent { start: number; end: number; type: string; conf: number; channels: string[]; preview?: Item['preview'] }
const API_DEFAULT = (import.meta.env.VITE_EEG_API as string | undefined) ?? 'http://localhost:8000';
const toType = (t: string): LType => (t === 'seizure' ? 'seizure' : t === 'spikewave' || t === 'spike' ? 'spikewave' : t === 'artifact' ? 'artifact' : t === 'postictal' ? 'postictal' : 'other');

const TYPES: LType[] = ['seizure', 'spikewave', 'artifact', 'postictal', 'other'];
const TL = {
  ru: { seizure: 'Приступ', spikewave: 'Пик-волна', artifact: 'Артефакт', postictal: 'Постиктальное', other: 'Другое' },
  en: { seizure: 'Seizure', spikewave: 'Spike-wave', artifact: 'Artifact', postictal: 'Post-ictal', other: 'Other' },
};
const L = {
  ru: {
    title: 'Разметка', sub: 'Модель предлагает — врач проверяет. Каждое решение пополняет набор данных.',
    queue: 'Очередь', byTime: 'По времени', byUnc: 'Сначала неуверенные', blind: 'Слепой режим',
    blindHint: 'Подсказки модели скрыты: врач размечает сам, затем можно сравнить.',
    reviewed: 'Проверено', agree: 'Согласие с моделью', dataset: 'Правок в датасет',
    accept: 'Принять', reject: 'Отклонить', reset: 'Сбросить', add: 'Добавить пропущенное',
    typeL: 'Тип', startL: 'Начало', endL: 'Конец', conf: 'уверенность', model: 'Модель',
    pending: 'Ждёт', accepted: 'Принято', edited: 'Исправлено', rejected: 'Отклонено', added: 'Добавлено',
    export: 'Экспорт JSON', send: 'В набор для обучения', sent: (n: number) => `В набор добавлено фрагментов: ${n} (демо, данные не покидают браузер)`,
    none: 'Нет событий. Добавьте пропущенное вручную.', simNote: 'Уверенность — имитация правил детектора, не ML.',
    prevPg: 'Пред. страница', nextPg: 'След. страница', keys: 'Клавиши: A принять · R отклонить · J/K следующий/предыдущий',
    shiftS: (d: number) => `${d > 0 ? '+' : '−'}1 с`, s: 'с', manual: 'вручную', unrev: 'не проверено', empty: 'Выберите событие',
    hidden: 'скрыто', srcRules: 'Правила (демо)', srcModel: 'Модель (сервер)', api: 'Адрес сервера', edf: 'Файл EDF', analyze: 'Анализировать', busy: 'Анализ…', apiErr: (m: string) => `Сервер не ответил: ${m}. Запущен ли он и разрешён ли CORS для этой страницы?`, apiOk: (n: number, m: string) => `Модель ${m}: событий ${n}`, needFile: 'Выберите файл EDF', srcL: 'Источник подсказок', noRaw: 'В демо-архиве нет сырого сигнала для этого фрагмента — показана ближайшая сохранённая страница.', saved: 'Принято', rej: 'Отклонено', exportOk: 'JSON скопирован и скачан', copiedOnly: 'JSON скопирован в буфер обмена',
  },
  en: {
    title: 'Labelling', sub: 'The model proposes, the clinician reviews. Every decision grows the dataset.',
    queue: 'Queue', byTime: 'By time', byUnc: 'Least certain first', blind: 'Blind mode',
    blindHint: 'Model hints hidden: the clinician labels alone, then compare.',
    reviewed: 'Reviewed', agree: 'Agreement with model', dataset: 'Labels in dataset',
    accept: 'Accept', reject: 'Reject', reset: 'Reset', add: 'Add missed event',
    typeL: 'Type', startL: 'Start', endL: 'End', conf: 'confidence', model: 'Model',
    pending: 'Pending', accepted: 'Accepted', edited: 'Corrected', rejected: 'Rejected', added: 'Added',
    export: 'Export JSON', send: 'Add to training set', sent: (n: number) => `${n} segments added to the set (demo, data stays in the browser)`,
    none: 'No events. Add a missed one manually.', simNote: 'Confidence is simulated from detector rules, not ML.',
    prevPg: 'Prev. page', nextPg: 'Next page', keys: 'Keys: A accept · R reject · J/K next/previous',
    shiftS: (d: number) => `${d > 0 ? '+' : '−'}1 s`, s: 's', manual: 'manual', unrev: 'not reviewed', empty: 'Select an event',
    hidden: 'hidden', srcRules: 'Rules (demo)', srcModel: 'Model (server)', api: 'Server URL', edf: 'EDF file', analyze: 'Analyze', busy: 'Analyzing…', apiErr: (m: string) => `Server did not respond: ${m}. Is it running and does CORS allow this page?`, apiOk: (n: number, m: string) => `Model ${m}: ${n} events`, needFile: 'Choose an EDF file', srcL: 'Hint source', noRaw: 'The demo archive has no raw signal for this segment — the nearest stored page is shown.', saved: 'Accepted', rej: 'Rejected', exportOk: 'JSON copied and downloaded', copiedOnly: 'JSON copied to the clipboard',
  },
};

function build(s: Study): Item[] {
  return s.events.map((e, i) => {
    const mt: LType = e.match ? (s.profile === 'absence' ? 'spikewave' : 'seizure') : e.doubtful ? 'postictal' : 'artifact';
    const conf = Math.min(0.97, Math.max(0.3, 0.3 + 0.62 * (1 - Math.exp(-e.peak / 14)) - (e.match || e.doubtful ? 0 : 0.18) - (e.doubtful ? 0.2 : 0)));
    return { id: 'm' + i, source: 'model', start: e.start, end: e.end, type: mt, status: 'pending', modelType: mt, modelStart: e.start, modelEnd: e.end, conf, z: e.peak, channels: e.channels };
  });
}

export default function Annotate({ study: s, onJump }: { study: Study; onJump?: () => void }) {
  const { lang } = useI18n();
  const l = L[lang], tl = TL[lang];
  const [items, setItems] = useState<Item[]>(() => build(s));
  const [sel, setSel] = useState<string | null>(() => build(s).sort((a, b) => a.conf - b.conf)[0]?.id ?? null);
  const [blind, setBlind] = useState(false);
  const [sort, setSort] = useState<'time' | 'unc'>('unc');
  const [pg, setPg] = useState<number | null>(null);
  const [gain] = useState(150);
  const [src, setSrc] = useState<'rules' | 'model'>('rules');
  const [api, setApi] = useState(API_DEFAULT);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [modelName, setModelName] = useState('rules-v0 (no ML)');
  const root = useRef<HTMLDivElement>(null);

  const list = useMemo(() => [...items].sort((a, b) => (sort === 'unc' && a.source === 'model' && b.source === 'model' ? a.conf - b.conf : a.start - b.start)), [items, sort]);
  const cur = items.find((i) => i.id === sel) ?? null;
  const pageIdx = (t: number) => {
    const k = s.pages.findIndex((p) => t >= p.t0 && t < p.t0 + 10);
    if (k >= 0) return k;
    let best = 0, d = Infinity;
    s.pages.forEach((p, i) => { const dd = Math.abs(p.t0 + 5 - t); if (dd < d) { d = dd; best = i; } });
    return best;
  };
  const vp = pg ?? (cur ? pageIdx(cur.start) : 0);
  const pv = src === 'model' ? (cur?.preview ?? items.find((i) => i.preview)?.preview) : undefined;
  const page: Page = pv ? { t0: pv.t0, kind: 'near', data: pv.data } : s.pages[vp];
  const pageFs = pv ? pv.fs : s.displayFs;

  const useRules = () => { const b = build(s); setSrc('rules'); setItems(b); setSel([...b].sort((a, c) => a.conf - c.conf)[0]?.id ?? null); setPg(null); setModelName('rules-v0 (no ML)'); };
  const runModel = async () => {
    if (!file) { toast.error(l.needFile); return; }
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const r = await fetch(api.replace(/\/$/, '') + '/analyze', { method: 'POST', body: fd });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail ?? `HTTP ${r.status}`);
      const ev: ApiEvent[] = j.events ?? [];
      const it: Item[] = ev.map((e, i) => ({ id: 'a' + i, source: 'model', start: e.start, end: e.end, type: toType(e.type), status: 'pending', modelType: toType(e.type), modelStart: e.start, modelEnd: e.end, conf: e.conf, z: 0, channels: e.channels, preview: e.preview }));
      const name = `${j.model?.name ?? 'model'} ${j.model?.version ?? ''}`.trim();
      setItems(it); setSel([...it].sort((a, c) => a.conf - c.conf)[0]?.id ?? null); setPg(null); setModelName(name);
      toast.success(l.apiOk(it.length, name));
    } catch (e) {
      toast.error(l.apiErr(e instanceof Error ? e.message : String(e)));
    } finally { setBusy(false); }
  };

  const patch = (id: string, f: Partial<Item>) => setItems((a) => a.map((i) => (i.id === id ? { ...i, ...f } : i)));
  const changed = (i: Item) => i.type !== i.modelType || i.start !== i.modelStart || i.end !== i.modelEnd;
  const next = (from: string) => {
    const pend = list.filter((i) => i.status === 'pending' && i.id !== from);
    const after = pend.find((i) => list.indexOf(i) > list.findIndex((x) => x.id === from)) ?? pend[0];
    if (after) { setSel(after.id); setPg(null); }
  };
  const decide = (kind: 'accept' | 'reject') => {
    if (!cur) return;
    if (kind === 'reject') patch(cur.id, { status: cur.source === 'manual' ? 'rejected' : 'rejected' });
    else patch(cur.id, { status: cur.source === 'manual' ? 'added' : changed(cur) ? 'edited' : 'accepted' });
    next(cur.id);
  };
  const reset = () => cur && patch(cur.id, { status: 'pending', type: cur.modelType ?? cur.type, start: cur.modelStart, end: cur.modelEnd });
  const edit = (f: Partial<Item>) => cur && patch(cur.id, { ...f, status: cur.status === 'pending' ? 'pending' : cur.source === 'manual' ? 'added' : 'edited' });
  const shift = (k: 'start' | 'end', d: number) => {
    if (!cur) return;
    const v = Math.max(0, Math.min(s.durationS, cur[k] + d));
    if (k === 'start' && v >= cur.end) return;
    if (k === 'end' && v <= cur.start) return;
    edit({ [k]: v } as Partial<Item>);
  };
  const addManual = () => {
    const t0 = page.t0;
    const id = 'x' + Date.now();
    setItems((a) => [...a, { id, source: 'manual', start: t0 + 2, end: t0 + 7, type: 'seizure', status: 'pending', modelType: null, modelStart: t0 + 2, modelEnd: t0 + 7, conf: 0, z: 0, channels: [], preview: pv }]);
    setSel(id);
  };

  const done = items.filter((i) => i.status !== 'pending');
  const cnt = (st: Status) => items.filter((i) => i.status === st).length;
  const modelDone = done.filter((i) => i.source === 'model');
  const agree = modelDone.length ? Math.round((100 * modelDone.filter((i) => i.status === 'accepted').length) / modelDone.length) : null;
  const dataset = done.length;

  const doExport = async () => {
    const payload = {
      study: s.id, patient: s.patient.code, file: src === 'model' ? file?.name : s.file, model: modelName, blind, exportedAt: new Date().toISOString(),
      labels: items.filter((i) => i.status !== 'pending').map((i) => ({
        source: i.source, status: i.status, start: i.start, end: i.end, type: i.status === 'rejected' ? 'none' : i.type,
        model: i.source === 'model' ? { type: i.modelType, start: i.modelStart, end: i.modelEnd, confidence: +i.conf.toFixed(2) } : null,
      })),
    };
    const txt = JSON.stringify(payload, null, 2);
    const filename = `labels-${s.id}.json`;
    // Inside claude.ai the page may only save files through the `downloads` capability.
    const cl = (window as unknown as { claude?: { use: (n: string) => Promise<{ save: (r: { filename: string; data: string }) => Promise<unknown> } | null> } }).claude;
    const dl = cl ? await cl.use('downloads').catch(() => null) : null;
    try { await navigator.clipboard.writeText(txt); } catch { /* ignore */ }
    if (dl) {
      try { await dl.save({ filename, data: txt }); toast.success(l.exportOk); }
      catch (e) { if ((e as { code?: string }).code !== 'declined') toast.success(l.copiedOnly); }
      return;
    }
    try {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([txt], { type: 'application/json' }));
      a.download = filename; a.click();
    } catch { /* ignore */ }
    toast.success(l.exportOk);
  };

  const onKey = (e: React.KeyboardEvent) => {
    if ((e.target as HTMLElement).closest('input,textarea,[role="combobox"]') || e.metaKey || e.ctrlKey) return;
    const k = e.key.toLowerCase();
    const idx = list.findIndex((i) => i.id === sel);
    if (k === 'a') decide('accept');
    else if (k === 'r') decide('reject');
    else if (k === 'j' && list[idx + 1]) { setSel(list[idx + 1].id); setPg(null); }
    else if (k === 'k' && list[idx - 1]) { setSel(list[idx - 1].id); setPg(null); }
  };

  const bands: Band[] = cur ? [{ start: cur.start, end: cur.end, kind: 'expert', label: `${mmss(cur.start)}–${mmss(cur.end)}` }] : [];
  const stLabel = (st: Status) => l[st];

  return (
    <section className="panel lab" id="label" aria-label={l.title} onKeyDown={onKey} ref={root}>
      <div className="panel-h">
        <h2>{l.title}</h2>
        <button type="button" className="btn sm ghost" aria-pressed={blind} onClick={() => setBlind((v) => !v)}>{l.blind}{blind ? ' ✓' : ''}</button>
      </div>
      <p className="muted small" style={{ margin: 0 }}>{blind ? l.blindHint : l.sub}</p>

      <div className="lab-src">
        <div className="seg" role="group" aria-label={l.srcL}>
          <button type="button" aria-pressed={src === 'rules'} onClick={useRules}>{l.srcRules}</button>
          <button type="button" aria-pressed={src === 'model'} onClick={() => setSrc('model')}>{l.srcModel}</button>
        </div>
        {src === 'model' && (
          <form className="lab-api" onSubmit={(e) => { e.preventDefault(); runModel(); }}>
            <label><span className="k">{l.api}</span><input className="txt" value={api} onChange={(e) => setApi(e.target.value)} inputMode="url" spellCheck={false} /></label>
            <label><span className="k">{l.edf}</span><input className="txt" type="file" accept=".edf,.bdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
            <button type="submit" className="btn primary" disabled={busy}>{busy ? l.busy : l.analyze}</button>
          </form>
        )}
      </div>

      <div className="lab-stats">
        <div><span className="k">{l.reviewed}</span><span className="v"><Num value={done.length} />/{items.length}</span>
          <i className="bar"><b style={{ width: `${items.length ? (100 * done.length) / items.length : 0}%` }} /></i></div>
        <div><span className="k">{l.agree}</span><span className="v">{agree === null ? '—' : <Num value={agree} suffix="%" />}</span></div>
        <div><span className="k">{l.dataset}</span><span className="v"><Num value={dataset} /></span></div>
        <div className="muted small tally">{(['accepted', 'edited', 'rejected', 'added'] as Status[]).map((k) => <span key={k}>{stLabel(k)} {cnt(k)}</span>)}</div>
      </div>

      <div className="lab-main">
        <div className="lab-view">
          {cur ? (
            <>
              <div className="lab-meta">
                <span className="mono">{mmss(cur.start)}–{mmss(cur.end)}</span>
                {!pv && <span className="muted small">{PAGE_LABEL[lang][page.kind]}</span>}
                {cur.channels.length > 0 && <span className="muted small">{cur.channels.join(', ')}</span>}
                {!blind && cur.source === 'model' && <span className="pill info">{l.model}: {tl[cur.modelType!]} · {l.conf} {Math.round(cur.conf * 100)}%</span>}
                {cur.source === 'manual' && <span className="pill neutral">{l.manual}</span>}
              </div>
              {!pv && (cur.end <= page.t0 || cur.start >= page.t0 + 10) && <p className="mnote" role="status">{l.noRaw}</p>}
              <EEGCanvas page={page} channels={s.channels} fs={pageFs} gain={gain} bands={bands} rowH={22} minWidth={560} />
              <div className="lab-pgnav">
                {!pv && <>
                  <button type="button" className="btn sm" disabled={vp === 0} onClick={() => setPg(vp - 1)}>‹ {l.prevPg}</button>
                  <button type="button" className="btn sm" disabled={vp === s.pages.length - 1} onClick={() => setPg(vp + 1)}>{l.nextPg} ›</button>
                </>}
                <button type="button" className="btn sm ghost" onClick={addManual}>＋ {l.add}</button>
              </div>
              <div className="lab-edit">
                <div className="field"><span className="k">{l.typeL}</span>
                  <div className="seg" role="group" aria-label={l.typeL}>
                    {TYPES.map((x) => (
                      <button key={x} type="button" aria-pressed={cur.type === x && !(blind && cur.status === 'pending' && cur.source === 'model' && !changed(cur))} onClick={() => edit({ type: x })}>{tl[x]}</button>
                    ))}
                  </div>
                </div>
                <div className="field"><span className="k">{l.startL}</span>
                  <span className="stepper"><button type="button" className="btn sm" aria-label={`${l.startL} ${l.shiftS(-1)}`} onClick={() => shift('start', -1)}>−</button><b className="mono">{mmss(cur.start)}</b><button type="button" className="btn sm" aria-label={`${l.startL} ${l.shiftS(1)}`} onClick={() => shift('start', 1)}>+</button></span></div>
                <div className="field"><span className="k">{l.endL}</span>
                  <span className="stepper"><button type="button" className="btn sm" aria-label={`${l.endL} ${l.shiftS(-1)}`} onClick={() => shift('end', -1)}>−</button><b className="mono">{mmss(cur.end)}</b><button type="button" className="btn sm" aria-label={`${l.endL} ${l.shiftS(1)}`} onClick={() => shift('end', 1)}>+</button></span></div>
              </div>
              <div className="lab-act">
                <button type="button" className="btn primary" onClick={() => decide('accept')}>{l.accept} <kbd>A</kbd></button>
                <button type="button" className="btn" onClick={() => decide('reject')}>{l.reject} <kbd>R</kbd></button>
                <button type="button" className="btn ghost" onClick={reset}>{l.reset}</button>
                <span className="muted small status" aria-live="polite">{stLabel(cur.status)}</span>
              </div>
            </>
          ) : <p className="muted">{items.length ? l.empty : l.none}</p>}
        </div>

        <div className="lab-q">
          <div className="panel-h">
            <h3>{l.queue}</h3>
            <div className="seg" role="group" aria-label={l.queue}>
              <button type="button" aria-pressed={sort === 'unc'} onClick={() => setSort('unc')}>{l.byUnc}</button>
              <button type="button" aria-pressed={sort === 'time'} onClick={() => setSort('time')}>{l.byTime}</button>
            </div>
          </div>
          <ul className="lab-list">
            {list.map((i) => (
              <li key={i.id}>
                <button type="button" aria-current={sel === i.id ? 'true' : undefined} onClick={() => { setSel(i.id); setPg(null); onJump?.(); }}>
                  <span className="mono">{mmss(i.start)}</span>
                  <span className="muted small grow">{blind && i.status === 'pending' ? l.hidden : tl[i.type]}{!blind && i.source === 'model' && ` · ${Math.round(i.conf * 100)}%`}</span>
                  <span className={clsx('pill', i.status === 'pending' ? 'neutral' : i.status === 'rejected' ? 'warn' : 'info')}>{i.status === 'pending' ? l.unrev : stLabel(i.status)}</span>
                </button>
              </li>
            ))}
          </ul>
          {src === 'rules' && <p className="muted small" style={{ margin: 0 }}>{l.simNote}</p>}
        </div>
      </div>

      <div className="lab-foot">
        <span className="muted small">{l.keys}</span>
        <span className="lab-foot-btns">
          <button type="button" className="btn sm" disabled={!dataset} onClick={doExport}>{l.export}</button>
          <button type="button" className="btn sm primary" disabled={!dataset} onClick={() => toast.success(l.sent(dataset))}>{l.send}</button>
        </span>
      </div>
    </section>
  );
}
