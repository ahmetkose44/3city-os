// Açık kaynak medya takibi: yerel haber ve sosyal medyada belediyelerle ilgili güncel paylaşımlar.
import { useState } from 'react'
import { type Any } from '../api'
import { Bars, LineChart } from '../charts'
import { dt, n0 } from '../format'
import { usePoll } from '../hooks'
import { Kpi, Mock, Pill, Section } from '../ui'

const TOPIC_TR: Record<string, string> = { su: 'Su', trafik: 'Trafik', ulasim: 'Toplu ulaşım', temizlik: 'Temizlik', yol: 'Yol', afet: 'Deprem ve afet', cevre: 'Çevre', sosyal: 'Sosyal hizmet', kultur: 'Kültür', diger: 'Diğer' }
const TEN_TR: Record<string, string> = { 'malatya-bb': 'Büyükşehir', battalgazi: 'Battalgazi', yesilyurt: 'Yeşilyurt' }
const sentLevel = (s: number) => (s > 0.2 ? 'ok' : s < -0.2 ? 'crit' : 'warn')
const sentTr = (s: number) => (s > 0.2 ? 'Olumlu' : s < -0.2 ? 'Olumsuz' : 'Nötr')

export default function Media({ tenant }: { tenant: string }) {
  const [topic, setTopic] = useState<string | null>(null)
  const [mayor, setMayor] = useState(false)
  const { data } = usePoll<Any>(`/api/v1/media?hours=48${topic ? `&topic=${topic}` : ''}${mayor ? '&mayor=true' : ''}`, tenant + topic + mayor, 60000)
  if (!data) return <div className="empty">Yükleniyor…</div>
  const s = data.stats
  const anyMock = data.posts.some((p: Any) => p.is_mock)
  return (
    <>
      <div className="kpis">
        <Kpi label="Paylaşım (48 sa)" value={n0(s.total)} sub={anyMock ? <Mock /> : 'açık kaynak'} />
        <Kpi label="Olumsuz" value={n0(s.negative)} level={s.negative > s.positive ? 'crit' : 'warn'} sub={`olumlu ${n0(s.positive)}`} />
        <Kpi label="Başkan anılan" value={n0(s.mayor)} sub="başkan geçen içerik" onClick={() => setMayor(!mayor)} />
        <Kpi label="Ortalama duygu" value={s.avg_sentiment == null ? '—' : (s.avg_sentiment > 0 ? '+' : '') + Number(s.avg_sentiment).toLocaleString('tr-TR')} level={s.avg_sentiment == null ? undefined : sentLevel(s.avg_sentiment) as 'ok'} sub="-1 olumsuz, +1 olumlu" />
      </div>
      <Section title="Gündem akışı, 3 saatlik" right={anyMock ? <Mock /> : undefined}>
        <LineChart series={[{ name: 'Tüm paylaşımlar', points: data.timeline.map((p: Any) => ({ t: p.t, v: p.n })) },
          { name: 'Olumsuz', color: 'var(--critical)', points: data.timeline.map((p: Any) => ({ t: p.t, v: p.neg })) }]} unit="paylaşım" height={140} />
      </Section>
      <Section title="Konular" note="Çubuğa tıklayın: akış o konuya süzülür. Renk ortalama duyguyu gösterir.">
        <div className="chips">
          <button className={!topic ? 'on' : ''} onClick={() => setTopic(null)}>Tümü</button>
          {data.topics.map((t: Any) => <button key={t.topic} className={topic === t.topic ? 'on' : ''} onClick={() => setTopic(t.topic === 'diger' ? null : t.topic)}>{TOPIC_TR[t.topic] ?? t.topic} {t.n}</button>)}
          <button className={mayor ? 'on' : ''} onClick={() => setMayor(!mayor)}>Yalnızca başkan</button>
        </div>
        <Bars rows={data.topics.map((t: Any) => ({ label: TOPIC_TR[t.topic] ?? t.topic, value: t.n, color: `var(--${sentLevel(t.sentiment ?? 0) === 'ok' ? 'good' : sentLevel(t.sentiment ?? 0) === 'crit' ? 'critical' : 'warning'})`, note: sentTr(t.sentiment ?? 0), status: sentLevel(t.sentiment ?? 0) }))} format={n0} />
      </Section>
      <Section title="Güncel paylaşımlar">
        <ul className="feed">{data.posts.map((p: Any) => (
          <li key={p.id}>
            <div className="row"><b>{p.outlet}</b>{p.author && <small>{p.author}</small>}<small className="ml">{dt(p.published_at)}</small></div>
            {p.title && p.title !== p.body && <div className="ftitle">{p.title}</div>}
            <p>{p.body}</p>
            <div className="row">
              <Pill level={sentLevel(p.sentiment ?? 0)}>{sentTr(p.sentiment ?? 0)}</Pill>
              {p.topic && <span className="tag">{TOPIC_TR[p.topic]}</span>}
              {p.tenants.map((t: string) => <span key={t} className="tag">{TEN_TR[t]}</span>)}
              {p.mentions_mayor && <span className="tag">başkan</span>}
              {p.is_mock && <Mock />}
              {p.url && <a className="link ml" href={p.url} target="_blank" rel="noreferrer">Kaynağa git ↗</a>}
            </div>
          </li>
        ))}{!data.posts.length && <li className="empty">Bu süzgeçte paylaşım yok.</li>}</ul>
      </Section>
      <p className="note">{data.sources} {data.method}. Yalnızca herkese açık içerik izlenir (KVKK).</p>
    </>
  )
}
