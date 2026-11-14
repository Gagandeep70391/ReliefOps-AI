import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity, AlertTriangle, AudioLines, Check, ChevronDown, ClipboardList,
  FileAudio, FileImage, FileText, HeartPulse, LogOut, MapPin, Menu,
  Radio, RefreshCw, Send, ShieldCheck, Truck, Upload, Users, Waves, X,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import opsFieldMap from './ops-field-map.svg'

const API = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1').replace(/\/$/, '')
type User = { id: number; email: string; full_name: string; role: 'admin' | 'coordinator' | 'viewer'; is_active: boolean; last_login_at?: string | null; created_at?: string }
type Row = Record<string, any>
type Page = 'overview' | 'reports' | 'duplicates' | 'resources' | 'dispatch' | 'briefings' | 'team'

class ApiError extends Error { status: number; constructor(status: number, message: string) { super(message); this.status = status } }

async function api<T = Row>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API}${path}`, { ...init, headers })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    try { const body = await response.json(); message = body.detail || message } catch { /* non-JSON API error */ }
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

const priorityClass = (value?: string) => `priority priority-${(value || 'unknown').toLowerCase()}`
const nice = (value?: string | null) => (value || 'Unknown').replaceAll('_', ' ')
const fmt = (value?: string) => value ? new Date(value).toLocaleString() : '—'

export default function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('reliefops_token') || '')
  const [user, setUser] = useState<User | null>(null)
  const [page, setPage] = useState<Page>('overview')
  const [reports, setReports] = useState<Row[]>([])
  const [resources, setResources] = useState<Row[]>([])
  const [reviews, setReviews] = useState<Row[]>([])
  const [recommendations, setRecommendations] = useState<Row[]>([])
  const [assignments, setAssignments] = useState<Row[]>([])
  const [summaries, setSummaries] = useState<Row[]>([])
  const [handovers, setHandovers] = useState<Row[]>([])
  const [capabilities, setCapabilities] = useState<Row | null>(null)
  const [mapData, setMapData] = useState<Row | null>(null)
  const [team, setTeam] = useState<User[]>([])
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [mobileNav, setMobileNav] = useState(false)

  const canWrite = user?.role === 'admin' || user?.role === 'coordinator'
  const canAdmin = user?.role === 'admin'
  const nav: { id: Page; label: string; icon: LucideIcon }[] = [
    { id: 'overview', label: 'Situation overview', icon: Activity },
    { id: 'reports', label: 'Incoming reports', icon: ClipboardList },
    { id: 'duplicates', label: 'Duplicate review', icon: ClipboardList },
    { id: 'resources', label: 'Resource board', icon: Truck },
    { id: 'dispatch', label: 'Dispatch approvals', icon: Send },
    { id: 'briefings', label: 'Briefings & handover', icon: AudioLines },
    ...(canAdmin ? [{ id: 'team' as Page, label: 'Team access', icon: Users }] : []),
  ]

  const signOut = useCallback(() => {
    sessionStorage.removeItem('reliefops_token'); setToken(''); setUser(null)
    setReports([]); setResources([]); setReviews([]); setRecommendations([]); setAssignments([]); setSummaries([]); setHandovers([]); setTeam([])
  }, [])

  const refresh = useCallback(async (activeToken = token) => {
    if (!activeToken) return
    setLoading(true); setError('')
    try {
      const me = await api<User>('/auth/me', activeToken)
      setUser(me)
      const tasks: [string, (value: any) => void][] = [
        ['/reports?limit=100', setReports], ['/resources', setResources], ['/duplicate-reviews?status=pending&limit=100', setReviews],
        ['/dispatch-recommendations?limit=100', setRecommendations], ['/dispatch-assignments?status=open&limit=200', setAssignments],
        ['/situation-summaries?limit=100', setSummaries], ['/shift-handovers?limit=100', setHandovers], ['/ai/capabilities', setCapabilities], ['/situation/map-data', setMapData],
      ]
      const settled = await Promise.allSettled(tasks.map(([path]) => api(path, activeToken)))
      settled.forEach((result, index) => { if (result.status === 'fulfilled') tasks[index][1](result.value) })
      const failures = settled.flatMap((result, index) => result.status === 'rejected'
        ? [`${tasks[index][0]}: ${String(result.reason?.message || result.reason)}`]
        : [])
      if (failures.length) setError(`Some panels could not refresh: ${failures.join(' | ')}`)
      if (me.role === 'admin') {
        try { setTeam(await api<User[]>('/auth/users?limit=200', activeToken)) }
        catch (e) { setError(`Account list could not refresh: ${(e as Error).message}`) }
      } else setTeam([])
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) signOut()
      else setError((e as Error).message || 'Could not load operations data')
    } finally { setLoading(false) }
  }, [token, signOut])

  useEffect(() => { if (token) void refresh(token) }, [token, refresh])
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 5000)
    return () => window.clearTimeout(timer)
  }, [notice])

  const action = async (label: string, work: () => Promise<unknown>, success: string) => {
    setBusy(label); setError(''); setNotice('')
    try { await work(); setNotice(success); await refresh() }
    catch (e) { setError(`${label} action failed: ${(e as Error).message || 'Action failed'}`) }
    finally { setBusy('') }
  }

  const login = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy('login'); setError('')
    const form = new FormData(event.currentTarget)
    const body = new URLSearchParams({ username: String(form.get('email') || '').trim(), password: String(form.get('password') || '') })
    try {
      const response = await fetch(`${API}/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body })
      if (!response.ok) { const result = await response.json().catch(() => ({})); throw new Error(result.detail || 'Sign in failed') }
      const result = await response.json(); sessionStorage.setItem('reliefops_token', result.access_token); setToken(result.access_token)
    } catch (e) { setError((e as Error).message || 'Sign in failed') }
    finally { setBusy('') }
  }

  const stats = useMemo(() => {
    const counts = reports.reduce((acc, report) => { const p = report.normalized_data?.priority_assessment?.priority; if (p) acc[p] = (acc[p] || 0) + 1; return acc }, {} as Record<string, number>)
    return { urgent: counts.P0 || 0, review: reports.filter(r => ['received', 'needs_review', 'failed'].includes(r.status)).length, pending: reviews.length, open: assignments.length }
  }, [reports, reviews, assignments])

  if (!token || !user) return <Login onSubmit={login} busy={busy === 'login'} error={error} />

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Waves size={23} /></div><div><strong>ReliefOps<span> AI</span></strong><small>FIELD COORDINATION</small></div><button className="mobile-close icon-button" onClick={() => setMobileNav(false)} aria-label="Close menu"><X size={18} /></button></div>
      <div className="live-pill"><i /> LOCAL CONSOLE <span>•</span> DEMO
      </div>
      <nav aria-label="Main navigation">{nav.map(item => { const Icon = item.icon; const count = item.id === 'duplicates' ? reviews.length : item.id === 'dispatch' ? recommendations.filter(r => r.status === 'pending' || r.status === 'resource_shortage').length : 0; return <button key={item.id} className={`nav-item ${page === item.id ? 'active' : ''}`} onClick={() => { setPage(item.id); setMobileNav(false) }}><Icon size={18} /><span>{item.label}</span>{count > 0 && <b>{count}</b>}</button> })}</nav>
      <div className="sidebar-bottom"><div className="safety-note"><ShieldCheck size={17} /><div><b>Human-led response</b><small>AI drafts support decisions. Coordinators approve all dispatches.</small></div></div><div className="user-card"><div className="avatar">{user.full_name.slice(0, 1).toUpperCase()}</div><div className="user-meta"><b>{user.full_name}</b><small>{nice(user.role)}</small></div><button className="icon-button" onClick={signOut} title="Sign out" aria-label="Sign out"><LogOut size={16} /></button></div></div>
    </aside>
    {mobileNav && <button className="scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
    <main className="main-area">
      <header className="topbar"><div className="top-left"><button className="icon-button menu-button" onClick={() => setMobileNav(true)} aria-label="Open menu"><Menu size={20} /></button><div className="breadcrumb">RELIEFGRID <span>/</span> <b>{nav.find(item => item.id === page)?.label.toUpperCase()}</b></div></div><div className="top-actions"><span className="local-time">{new Date().toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}</span><span className="role-tag">{nice(user.role)}</span><button className="button button-quiet button-small" disabled={loading} onClick={() => void refresh()}><RefreshCw size={15} className={loading ? 'spin' : ''} /> Refresh</button></div></header>
      <div className="content-wrap">
        {error && <div className="alert alert-error" role="alert"><AlertTriangle size={17} /><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {notice && <div className="alert alert-success" role="status"><Check size={17} /><span>{notice}</span><button onClick={() => setNotice('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {page === 'overview' && <Overview reports={reports} resources={resources} reviews={reviews} assignments={assignments} capabilities={capabilities} mapData={mapData} stats={stats} go={setPage} />}
        {page === 'reports' && <Reports token={token} reports={reports} canWrite={!!canWrite} busy={busy} action={action} />}
        {page === 'duplicates' && <Duplicates reviews={reviews} canWrite={!!canWrite} busy={busy} action={action} token={token} />}
        {page === 'resources' && <Resources token={token} resources={resources} assignments={assignments} canWrite={!!canWrite} canAdmin={!!canAdmin} busy={busy} action={action} />}
        {page === 'dispatch' && <Dispatch token={token} reports={reports} recommendations={recommendations} assignments={assignments} canWrite={!!canWrite} busy={busy} action={action} />}
        {page === 'briefings' && <Briefings token={token} summaries={summaries} handovers={handovers} canWrite={!!canWrite} busy={busy} action={action} />}
        {page === 'team' && canAdmin && <Team token={token} team={team} currentUser={user} busy={busy} action={action} onPasswordChanged={signOut} />}
        <footer className="page-foot"><span>RELIEFOPS AI <b>•</b> COORDINATOR CONSOLE</span><span>AI content is advisory. Verify field conditions before action.</span></footer>
      </div>
    </main>
  </div>
}

function Login({ onSubmit, busy, error }: { onSubmit: (event: FormEvent<HTMLFormElement>) => void; busy: boolean; error: string }) {
  return <div className="login-screen"><section className="login-brand"><div className="brand-mark brand-mark-large"><Waves size={30} /></div><span className="eyebrow">DISASTER RESPONSE OPERATIONS</span><h1>Coordinate relief<br />with clarity.</h1><p>One shared picture of incoming needs, field risk and available resources.</p><div className="login-points"><span><ShieldCheck size={16} /> Human-confirmed dispatch</span><span><Radio size={16} /> Multichannel incident intake</span><span><HeartPulse size={16} /> Life-threat priority protection</span></div><small className="login-footnote">AI supports coordinator decisions. It never dispatches resources.</small></section><section className="login-panel"><div className="login-card"><div className="login-card-top"><div className="brand-mark"><Waves size={22} /></div><span className="eyebrow">SECURE COORDINATOR ACCESS</span></div><h2>Welcome back</h2><p>Sign in to your ReliefOps workspace.</p>{error && <div className="alert alert-error"><AlertTriangle size={16} />{error}</div>}<form onSubmit={onSubmit} className="stack-form"><label>Email address<input autoComplete="username" type="email" name="email" placeholder="coordinator@relief.org" required /></label><label>Password<input autoComplete="current-password" type="password" name="password" placeholder="Enter your password" required /></label><button className="button button-primary button-wide" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<span>→</span></button></form><small className="muted">Accounts are provisioned by a ReliefOps administrator.</small></div><small className="login-copy">RELIEFOPS AI <span>•</span> OPERATIONS CONSOLE</small></section></div>
}

function Overview({ reports, resources, reviews, assignments, capabilities, mapData, stats, go }: { reports: Row[]; resources: Row[]; reviews: Row[]; assignments: Row[]; capabilities: Row | null; mapData: Row | null; stats: Row; go: (page: Page) => void }) {
  const available = resources.filter(r => r.status === 'available').length
  const latest = [...reports].sort((a, b) => Date.parse(b.received_at) - Date.parse(a.received_at)).slice(0, 5)
  const priorities = ['P0', 'P1', 'P2', 'P3'].map(priority => ({ priority, count: reports.filter(r => r.normalized_data?.priority_assessment?.priority === priority).length }))
  return <>
    <div className="page-heading"><div><span className="eyebrow">CONTROL ROOM / CURRENT SHIFT</span><h1>Situation overview</h1><p>Report intake, active threats and resource readiness in one view.</p></div><span className="status-chip"><i /> AUTHENTICATED</span></div>
    <section className="overview-hero"><div className="overview-hero-copy"><span className="hero-kicker"><i /> FIELD COORDINATION</span><h2>See the situation.<br />Coordinate the response.</h2><p>One clear workspace for incoming reports, field risks and resource readiness.</p><div className="hero-tags"><span><ShieldCheck size={14} /> Human-approved dispatch</span><span><Waves size={14} /> Text, image & audio intake</span></div></div><div className="overview-hero-art"><img src={opsFieldMap} alt="Illustration of a flood response area with a rescue boat and coordination markers; this is decorative and not live map data." /><span className="hero-art-label"><i /> RESPONSE NETWORK · ILLUSTRATION</span></div></section>
    <div className="stats-grid"><Stat icon={ClipboardList} label="Reports received" value={reports.length} hint={`${stats.review} awaiting review`} tone="blue" /><Stat icon={AlertTriangle} label="Life threat · P0" value={stats.urgent} hint="Priority set by rules" tone="red" /><Stat icon={Truck} label="Resources ready" value={`${available} / ${resources.length}`} hint="Available for assignment" tone="green" /><Stat icon={Radio} label="Open assignments" value={stats.open} hint={`${reviews.length} duplicate reviews pending`} tone="amber" /></div>
    <div className="overview-grid"><section className="panel"><PanelTitle title="Recent incoming reports" subtitle="Newest source records" action={<button className="text-button" onClick={() => go('reports')}>View all →</button>} />{latest.length ? <div className="report-list">{latest.map(r => <ReportRow key={r.id} report={r} compact />)}</div> : <Empty title="No reports yet" text="Incoming text, image and audio reports will appear here." />}</section><section className="panel"><PanelTitle title="Priority distribution" subtitle="Code-calculated across normalised reports" />{priorities.map(item => <div className="priority-meter" key={item.priority}><span className={priorityClass(item.priority)}>{item.priority}</span><div className="meter-track"><i className={`meter-${item.priority.toLowerCase()}`} style={{ width: `${reports.length ? Math.max(4, item.count / reports.length * 100) : 0}%` }} /></div><b>{item.count}</b></div>)}<div className="rule-callout"><ShieldCheck size={17} /><span>Priority rules are deterministic. AI extraction cannot downgrade a life-threat signal.</span></div></section></div>
    <div className="overview-grid lower-grid"><section className="panel"><PanelTitle title="Resource readiness" subtitle="Current inventory status" action={<button className="text-button" onClick={() => go('resources')}>Open board →</button>} />{resources.length ? <div className="resource-mini-grid">{resources.slice(0, 6).map(r => <div className="resource-mini" key={r.id}><Truck size={17} /><div><b>{r.code}</b><small>{nice(r.resource_type)} · {r.capacity} {r.capacity_unit}</small></div><StatusPill status={r.status} /></div>)}</div> : <Empty title="Inventory not set up" text="An administrator can add resources or seed the synthetic demo inventory." />}</section><section className="panel"><PanelTitle title="Verified locations" subtitle="Only coordinator-verified coordinates are plotted" /><div className="verified-map-list">{(mapData?.features || []).slice(0, 5).map((feature: Row) => { const [longitude, latitude] = feature.geometry.coordinates; const props = feature.properties; const mapUrl = `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=14/${latitude}/${longitude}`; return <a key={props.report_id} href={mapUrl} target="_blank" rel="noreferrer"><span className="map-priority-dot" data-priority={String(props.priority || '').toLowerCase()} /><span><b>{props.ward || props.location_description || `Report #${props.report_id}`}</b><small>Report #{props.report_id} · {props.priority || 'Priority unknown'}</small></span><MapPin size={15} /></a> })}{!(mapData?.features || []).length && <div className="map-empty"><MapPin size={20} /><span>No verified map pins yet.</span></div>}<small className="muted">{mapData?.unmapped_reports?.length || 0} reports remain unmapped; their coordinates are not inferred.</small></div></section><section className="panel"><PanelTitle title="Safety & AI status" subtitle="Configuration visibility, no credentials shown" /><div className="safety-list"><div><ShieldCheck size={17} /><span>Dispatch approval</span><b>Coordinator required</b></div><div><Users size={17} /><span>Open field assignments</span><b>{assignments.length}</b></div><div><AudioLines size={17} /><span>Nexus AI key</span><b className={capabilities?.nexus_key_configured ? 'text-green' : 'text-amber'}>{capabilities?.nexus_key_configured ? 'Configured' : 'Not configured'}</b></div></div><small className="muted">Model configuration does not confirm live provider access.</small></section></div>
  </>
}

function Stat({ icon: Icon, label, value, hint, tone }: { icon: LucideIcon; label: string; value: string | number; hint: string; tone: string }) { return <article className="stat-card"><div className={`stat-icon ${tone}`}><Icon size={19} /></div><span>{label}</span><strong>{value}</strong><small>{hint}</small></article> }
function PanelTitle({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) { return <div className="panel-title"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div> }
function Empty({ title, text }: { title: string; text: string }) { return <div className="empty-state"><div className="empty-icon"><FileText size={19} /></div><b>{title}</b><p>{text}</p></div> }
function StatusPill({ status }: { status?: string }) { return <span className={`status-pill status-${(status || '').toLowerCase()}`}>{nice(status)}</span> }
function ReportRow({ report, compact = false }: { report: Row; compact?: boolean }) {
  const norm = report.normalized_data || {}; const loc = norm.location || {}; const priority = norm.priority_assessment?.priority
  return <div className="report-row"><div className={`source-icon source-${report.source_type}`} title={nice(report.source_type)}>{report.source_type === 'image' ? <FileImage size={17} /> : report.source_type === 'audio' ? <FileAudio size={17} /> : <FileText size={17} />}</div><div className="report-main"><div className="report-title-line"><b>Report #{report.id}</b><span>{nice(report.source_type)} · {fmt(report.received_at)}</span></div><p>{report.raw_text || report.source_description || report.original_filename || 'Media report submitted for processing'}</p>{!compact && <div className="report-facts"><span><MapPin size={13} />{loc.ward || loc.description || 'Location unverified'}</span><span><Users size={13} />{norm.people_affected ?? 'Unknown'} people</span></div>}</div><div className="report-right">{priority ? <span className={priorityClass(priority)}>{priority}</span> : <StatusPill status={report.status} />}{!compact && <small>{nice(report.status)}</small>}</div></div>
}

function Reports({ token, reports, canWrite, busy, action }: { token: string; reports: Row[]; canWrite: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [sourceType, setSourceType] = useState<'text' | 'image' | 'audio'>('text')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [verifyId, setVerifyId] = useState<number | null>(null)
  const [filter, setFilter] = useState('all')
  const filtered = reports.filter(r => filter === 'all' || (r.normalized_data?.priority_assessment?.priority || '').toLowerCase() === filter || r.status === filter)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form); const description = String(data.get('description') || '')
    if (sourceType === 'text') {
      const rawText = String(data.get('raw_text') || '')
      await action('submit-report', () => api('/reports', token, { method: 'POST', body: JSON.stringify({ source_type: 'text', raw_text: rawText, source_description: description || null }) }), 'Report saved. Run normalisation to extract incident details.')
    } else {
      if (!selectedFile) return
      const payload = new FormData(); payload.append('file', selectedFile); payload.append('source_description', description); payload.append('context_text', String(data.get('context_text') || ''))
      const endpoint = sourceType === 'image' ? '/reports/upload-image' : '/reports/upload-audio'
      await action('submit-report', () => api(endpoint, token, { method: 'POST', body: payload }), `${nice(sourceType)} report uploaded and saved.`)
    }
    form.reset(); setSelectedFile(null)
  }
  return <>
    <div className="page-heading"><div><span className="eyebrow">INTAKE / SOURCE EVIDENCE</span><h1>Incoming reports</h1><p>Keep original reports intact. AI extraction and priority review are separate steps.</p></div><span className="count-chip">{reports.length} source records</span></div>
    {canWrite && <section className="panel intake-panel"><PanelTitle title="Create an incident report" subtitle="Submit text, image or audio evidence" /><div className="segmented-tabs">{(['text', 'image', 'audio'] as const).map(kind => <button key={kind} className={sourceType === kind ? 'selected' : ''} onClick={() => { setSourceType(kind); setSelectedFile(null) }}>{kind === 'text' ? <FileText size={15} /> : kind === 'image' ? <FileImage size={15} /> : <FileAudio size={15} />}{nice(kind)}</button>)}</div><form className="intake-form" onSubmit={submit}><label className="field-grow">{sourceType === 'text' ? 'Original report text' : 'Source context (optional)'}{sourceType === 'text' ? <textarea required name="raw_text" maxLength={12000} rows={3} placeholder="Example: Family of five stranded on a rooftop in Ward 12…" /> : <textarea name="context_text" maxLength={12000} rows={2} placeholder="Optional caller notes, source details or location hints" />}</label>{sourceType !== 'text' && <label className="file-drop"><Upload size={19} /><b>{selectedFile ? selectedFile.name : `Choose ${sourceType} file`}</b><small>{sourceType === 'image' ? 'PNG, JPEG, WEBP or GIF · maximum 10 MB' : 'WAV, MP3, M4A or supported audio · maximum 25 MB'}</small><input required type="file" accept={sourceType === 'image' ? 'image/*' : 'audio/*'} onChange={e => setSelectedFile(e.target.files?.[0] || null)} /></label>}<label className="description-field">Source label<input name="description" maxLength={255} placeholder="Caller, field team, or channel" /></label><button className="button button-primary" disabled={busy === 'submit-report'}><Upload size={16} />{busy === 'submit-report' ? 'Saving…' : 'Save report'}</button></form></section>}
    <section className="panel reports-panel"><PanelTitle title="Report queue" subtitle="Raw source evidence with separate normalized fields" action={<select value={filter} onChange={e => setFilter(e.target.value)} aria-label="Filter reports"><option value="all">All statuses</option><option value="p0">P0 priority</option><option value="p1">P1 priority</option><option value="p2">P2 priority</option><option value="p3">P3 priority</option><option value="needs_review">Needs review</option><option value="failed">Failed</option></select>} />{filtered.length ? <div className="report-queue">{filtered.map(r => <ReportCard key={r.id} token={token} report={r} canWrite={canWrite} busy={busy} action={action} verifying={verifyId === r.id} setVerify={() => setVerifyId(verifyId === r.id ? null : r.id)} />)}</div> : <Empty title="No reports match" text="Try another filter or submit a new report." />}</section>
  </>
}

function ReportCard({ token, report, canWrite, busy, action, verifying, setVerify }: { token: string; report: Row; canWrite: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void>; verifying: boolean; setVerify: () => void }) {
  const [expanded, setExpanded] = useState(false); const norm = report.normalized_data || {}; const loc = norm.location || {}
  const [mediaAssets, setMediaAssets] = useState<Row[]>([]); const [mediaPreviews, setMediaPreviews] = useState<Record<number, string>>({}); const [mediaError, setMediaError] = useState('')
  useEffect(() => {
    if (!expanded || !['image', 'audio'].includes(report.source_type)) return
    let cancelled = false; const urls: string[] = []; setMediaError('')
    const load = async () => {
      try {
        const assets = await api<Row[]>(`/reports/${report.id}/media`, token)
        if (cancelled) return
        setMediaAssets(assets)
        const entries = await Promise.all(assets.map(async asset => {
          const response = await fetch(`${API}/media-assets/${asset.id}/content`, { headers: { Authorization: `Bearer ${token}` } })
          if (!response.ok) throw new Error(`Media preview failed (${response.status})`)
          const url = URL.createObjectURL(await response.blob()); urls.push(url); return [asset.id, url] as const
        }))
        if (!cancelled) setMediaPreviews(Object.fromEntries(entries))
      } catch (e) { if (!cancelled) setMediaError((e as Error).message) }
    }
    void load()
    return () => { cancelled = true; urls.forEach(url => URL.revokeObjectURL(url)) }
  }, [expanded, report.id, report.source_type, token])
  const run = (name: string, path: string, success: string) => action(`${name}-${report.id}`, () => api(path, token, { method: 'POST' }), success)
  return <article className="report-card"><div className="report-card-main"><ReportRow report={report} /><div className="report-actions">
    {canWrite && (report.source_type === 'text' || !!report.raw_text) && <button disabled={busy === `normalize-${report.id}`} onClick={() => void run('normalize', `/reports/${report.id}/normalize`, `Report #${report.id} normalized; priority calculated by rules.`)}>{report.source_type === 'text' ? 'Normalize' : 'Retry normalization'}</button>}
    {canWrite && report.source_type === 'image' && <button disabled={busy === `analyze-${report.id}`} onClick={() => void run('analyze', `/reports/${report.id}/analyze-image`, `Image analysis completed for report #${report.id}.`)}>Analyze image</button>}
    {canWrite && report.source_type === 'audio' && <button disabled={busy === `transcribe-${report.id}`} onClick={() => void run('transcribe', `/reports/${report.id}/transcribe-audio`, `Audio transcription attempted for report #${report.id}.`)}>Transcribe audio</button>}
    {canWrite && <button disabled={busy === `duplicates-${report.id}`} onClick={() => void run('duplicates', `/reports/${report.id}/find-duplicates`, `Duplicate candidates checked for report #${report.id}.`)}>Find duplicates</button>}
    <button className="text-button" onClick={() => setExpanded(!expanded)}>{expanded ? 'Hide details' : 'Details'} <ChevronDown size={14} /></button>{canWrite && <button className="text-button" onClick={setVerify}><MapPin size={14} /> Verify location</button>}
  </div>{verifying && <VerificationForm token={token} report={report} action={action} close={setVerify} />}{expanded && <div className="detail-grid"><div><small>ORIGINAL SOURCE</small><p className="preserved-text">{report.raw_text || report.original_filename || 'No text supplied.'}</p></div><div><small>NORMALIZED DATA</small><pre>{JSON.stringify(norm || { state: 'Not yet normalized' }, null, 2)}</pre></div>{report.source_type !== 'text' && <div className="media-preview-column"><small>ORIGINAL UPLOADED EVIDENCE</small>{mediaError && <p className="media-error">{mediaError}</p>}{mediaAssets.map(asset => <div className="media-preview" key={asset.id}>{asset.media_type === 'image' && mediaPreviews[asset.id] ? <img src={mediaPreviews[asset.id]} alt={`Original evidence for report ${report.id}`} /> : asset.media_type === 'audio' && mediaPreviews[asset.id] ? <audio controls src={mediaPreviews[asset.id]}>Audio playback is not supported by this browser.</audio> : <span>{asset.original_filename} · {nice(asset.processing_status)}</span>}</div>)}{!mediaAssets.length && !mediaError && <span className="muted">Loading original media…</span>}</div>}<div className="verified-note"><ShieldCheck size={15} /> Coordinates are shown as mapped only after a coordinator records verification. Current: {loc.verified ? 'Verified' : 'Unverified'}.</div></div>}</div></article>
}

function VerificationForm({ token, report, action, close }: { token: string; report: Row; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void>; close: () => void }) {
  const loc = report.normalized_data?.location || {}
  const submit = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const d = new FormData(event.currentTarget); void action(`verify-${report.id}`, () => api(`/reports/${report.id}/verify-location`, token, { method: 'PATCH', body: JSON.stringify({ latitude: Number(d.get('latitude')), longitude: Number(d.get('longitude')), ward: String(d.get('ward') || '') || null, location_description: String(d.get('description') || '') || null, verification_note: String(d.get('note') || '') || null }) }), `Location for report #${report.id} marked verified.`).then(close) }
  return <form className="verify-form" onSubmit={submit}><b>Coordinator location verification</b><div className="form-row"><label>Latitude<input name="latitude" type="number" step="any" min="-90" max="90" defaultValue={loc.latitude ?? ''} required /></label><label>Longitude<input name="longitude" type="number" step="any" min="-180" max="180" defaultValue={loc.longitude ?? ''} required /></label><label>Ward<input name="ward" defaultValue={loc.ward || ''} /></label></div><div className="form-row"><label>Location description<input name="description" defaultValue={loc.description || ''} /></label><label>Verification note<input name="note" placeholder="How was this location checked?" /></label><button className="button button-primary button-small">Save verified location</button></div></form>
}

function Duplicates({ reviews, canWrite, busy, action, token }: { reviews: Row[]; canWrite: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void>; token: string }) {
  return <><div className="page-heading"><div><span className="eyebrow">INCIDENT LINKING / HUMAN REVIEW</span><h1>Duplicate review</h1><p>AI matches are suggestions only. Confirming links records without deleting their original evidence.</p></div><span className="count-chip">{reviews.length} pending</span></div><section className="panel"><PanelTitle title="Coordinator review queue" subtitle="Review the model evidence before linking source reports" />{reviews.length ? <div className="review-list">{reviews.map(r => <article className="review-card" key={r.id}><div className="review-heading"><div><span className="eyebrow">CANDIDATE PAIR · REVIEW #{r.id}</span><h3>Report #{r.report_a_id} <span>↔</span> Report #{r.report_b_id}</h3></div><span className="confidence">{Math.round((r.llm_confidence || 0) * 100)}% confidence</span></div><div className="review-score"><span>Rule score</span><b>{Number(r.rule_score).toFixed(2)}</b><span className="review-model">{r.ai_model}</span></div><blockquote>{r.llm_reasoning}</blockquote><div className="evidence-chips">{(r.llm_evidence || []).map((text: string, i: number) => <span key={i}>“{text}”</span>)}{(r.rule_reasons || []).map((text: string, i: number) => <span className="neutral-chip" key={`r${i}`}>{text}</span>)}</div>{canWrite && <div className="review-actions"><button className="button button-secondary" disabled={busy === `separate-${r.id}`} onClick={() => void action(`separate-${r.id}`, () => api(`/duplicate-reviews/${r.id}`, token, { method: 'PATCH', body: JSON.stringify({ decision: 'keep_separate' }) }), 'Reports kept separate.')}>Keep separate</button><button className="button button-primary" disabled={busy === `confirm-${r.id}`} onClick={() => void action(`confirm-${r.id}`, () => api(`/duplicate-reviews/${r.id}`, token, { method: 'PATCH', body: JSON.stringify({ decision: 'confirm_duplicate' }) }), 'Duplicate confirmed and reports linked to an incident group.')}>Confirm duplicate</button></div>}</article>)}</div> : <Empty title="No pending duplicate reviews" text="Possible matches appear here after running duplicate checks from a report." />}</section></>
}

function Resources({ token, resources, assignments, canWrite, canAdmin, busy, action }: { token: string; resources: Row[]; assignments: Row[]; canWrite: boolean; canAdmin: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [history, setHistory] = useState<{ id: number; rows: Row[] } | null>(null); const [showAdd, setShowAdd] = useState(false)
  const changeStatus = (resource: Row, status: string) => action(`resource-${resource.id}`, () => api(`/resources/${resource.id}/status`, token, { method: 'PATCH', body: JSON.stringify({ status, note: 'Updated in operations console' }) }), `${resource.code} marked ${nice(status)}.`)
  const seed = () => action('seed', () => api('/resources/seed-demo', token, { method: 'POST' }), 'Synthetic demo inventory seeded; existing resource states were preserved.')
  const addResource = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const d = new FormData(event.currentTarget); void action('add-resource', () => api('/resources', token, { method: 'POST', body: JSON.stringify({ code: d.get('code'), display_name: d.get('name'), resource_type: d.get('type'), capacity: Number(d.get('capacity')), capacity_unit: d.get('unit'), current_location: d.get('location') || null }) }), 'Resource added.').then(() => setShowAdd(false)) }
  const loadHistory = async (id: number) => { try { setHistory({ id, rows: await api(`/resources/${id}/history`, token) }) } catch (e) { setHistory(null); window.alert((e as Error).message) } }
  return <><div className="page-heading"><div><span className="eyebrow">RESOURCE READINESS / INVENTORY</span><h1>Resource board</h1><p>Availability changes are audited. Assignment status changes only through dispatch approval.</p></div><div className="heading-actions">{canAdmin && <button className="button button-secondary" onClick={() => void seed()}>Seed demo inventory</button>}{canAdmin && <button className="button button-primary" onClick={() => setShowAdd(!showAdd)}>+ Add resource</button>}</div></div>
    {showAdd && <section className="panel"><PanelTitle title="Register resource" /><form className="form-row add-resource-form" onSubmit={addResource}><label>Code<input name="code" required pattern="[A-Za-z0-9_-]+" /></label><label>Display name<input name="name" minLength={2} required /></label><label>Type<select name="type"><option value="boat">Boat</option><option value="water_tanker">Water tanker</option><option value="medical_team">Medical team</option><option value="food_vehicle">Food vehicle</option></select></label><label>Capacity<input name="capacity" type="number" min="1" required /></label><label>Unit<input name="unit" placeholder="people / litres / kits" required /></label><label>Location<input name="location" /></label><button className="button button-primary">Save resource</button></form></section>}
    <section className="resource-grid">{resources.map(r => <article className="resource-card" key={r.id}><div className="resource-card-head"><div className="resource-type-icon"><Truck size={19} /></div><StatusPill status={r.status} /></div><span className="eyebrow">{nice(r.resource_type)}</span><h3>{r.display_name}</h3><div className="resource-code">{r.code}</div><div className="resource-capacity"><b>{r.capacity}</b><span>{r.capacity_unit} capacity</span></div><div className="resource-location"><MapPin size={14} />{r.current_location || 'Location not recorded'}</div><div className="resource-card-actions">{canWrite && r.status !== 'assigned' && <select aria-label={`Set status for ${r.code}`} value={r.status} disabled={busy === `resource-${r.id}`} onChange={e => void changeStatus(r, e.target.value)}><option value="available">Available</option><option value="maintenance">Maintenance</option><option value="unavailable">Unavailable</option></select>}<button className="text-button" onClick={() => void loadHistory(r.id)}>Status history</button></div></article>)}</section>
    {!resources.length && <section className="panel"><Empty title="No resources registered" text="Add operational resources or seed synthetic demo inventory to explore the coordination workflow." /></section>}
    {history && <section className="panel history-panel"><PanelTitle title={`Status history · Resource #${history.id}`} action={<button className="icon-button" onClick={() => setHistory(null)} aria-label="Close history"><X size={17} /></button>} />{history.rows.length ? history.rows.map(row => <div className="history-row" key={row.id}><span>{nice(row.previous_status)} → {nice(row.new_status)}</span><small>{row.changed_by} · {fmt(row.changed_at)} · {row.change_source}</small>{row.note && <small>{row.note}</small>}</div>) : <p className="muted">No status changes recorded.</p>}</section>}
    <section className="panel assignments-panel"><PanelTitle title="Open field assignments" subtitle={`${assignments.length} resources currently assigned`} />{assignments.length ? assignments.map(a => <div className="assignment-row" key={a.id}><div><b>Assignment #{a.id}</b><small>Resource #{a.resource_id} · Recommendation #{a.recommendation_id}</small></div><StatusPill status={a.status} /></div>) : <Empty title="No open assignments" text="Approved dispatches will appear here until a field team reports completion." />}</section>
  </>
}

function Dispatch({ token, reports, recommendations, assignments, canWrite, busy, action }: { token: string; reports: Row[]; recommendations: Row[]; assignments: Row[]; canWrite: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [reportId, setReportId] = useState(''); const [selected, setSelected] = useState<Record<number, number[]>>({}); const [confirming, setConfirming] = useState<number | null>(null)
  const create = () => { if (!reportId) return; void action('create-recommendation', () => api('/dispatch-recommendations', token, { method: 'POST', body: JSON.stringify({ report_id: Number(reportId) }) }), 'Dispatch draft created. Review assumptions, risks and candidates before any approval.') }
  const choose = (recId: number, id: number) => setSelected(old => ({ ...old, [recId]: (old[recId] || []).includes(id) ? old[recId].filter(x => x !== id) : [...(old[recId] || []), id] }))
  const approve = (event: FormEvent<HTMLFormElement>, rec: Row) => { event.preventDefault(); const chosen = selected[rec.id] || []; if (!chosen.length) return; const d = new FormData(event.currentTarget); void action(`approve-${rec.id}`, () => api(`/dispatch-recommendations/${rec.id}/approve`, token, { method: 'POST', body: JSON.stringify({ resource_ids: chosen, confirm_dispatch: true, coordinator_note: String(d.get('note') || '').trim() || null, capacity_override_reason: String(d.get('override') || '').trim() || null }) }), `Dispatch approved by you; ${chosen.length} resource(s) assigned.`).then(() => setConfirming(null)) }
  const reject = (rec: Row) => { const reason = window.prompt('Reason for rejecting this draft?'); if (!reason) return; void action(`reject-${rec.id}`, () => api(`/dispatch-recommendations/${rec.id}/reject`, token, { method: 'POST', body: JSON.stringify({ reason }) }), 'Recommendation rejected.') }
  const complete = (a: Row) => { if (!window.confirm(`Mark assignment #${a.id} complete and release its resource?`)) return; void action(`complete-${a.id}`, () => api(`/dispatch-assignments/${a.id}/complete`, token, { method: 'POST', body: JSON.stringify({}) }), 'Assignment completed; resource released.') }
  const pending = recommendations.filter(r => ['pending', 'resource_shortage'].includes(r.status))
  return <><div className="page-heading"><div><span className="eyebrow">RESOURCE COORDINATION / HUMAN APPROVAL</span><h1>Dispatch approvals</h1><p>Application code matches resources. AI drafts context. A coordinator decides and confirms.</p></div><span className="status-chip status-amber"><ShieldCheck size={14} /> APPROVAL REQUIRED</span></div>
    {canWrite && <section className="panel create-dispatch"><PanelTitle title="Draft a resource recommendation" subtitle="Choose an already normalized report. A draft does not assign resources." /><div className="create-row"><label>Incident report<select value={reportId} onChange={e => setReportId(e.target.value)}><option value="">Select report…</option>{reports.filter(r => r.normalized_data).map(r => <option key={r.id} value={r.id}>#{r.id} · {r.normalized_data?.priority_assessment?.priority || '—'} · {(r.raw_text || '').slice(0, 75)}</option>)}</select></label><button className="button button-primary" disabled={!reportId || busy === 'create-recommendation'} onClick={create}>Create draft</button></div></section>}
    {pending.length ? <div className="dispatch-list">{pending.map(rec => <article className={`panel dispatch-card ${rec.resource_shortage ? 'has-shortage' : ''}`} key={rec.id}><div className="dispatch-heading"><div><span className="eyebrow">RECOMMENDATION #{rec.id} · REPORT #{rec.report_id ?? 'GROUP ' + rec.incident_group_id}</span><h2>Resource coordination draft</h2></div><span className={priorityClass(rec.priority)}>{rec.priority}</span></div>{rec.escalation_required && <div className="alert alert-warning"><AlertTriangle size={17} /><b>Immediate escalation required:</b> this life-threat incident has a resource shortage. Use external escalation; do not treat it as queued.</div>}<div className="dispatch-facts"><Fact label="People affected" value={rec.people_affected ?? 'Unknown'} /><Fact label="Needs" value={(rec.needs || []).map(nice).join(', ') || 'Not specified'} /><Fact label="Draft status" value={nice(rec.ai_draft_status)} /></div><div className="draft-copy"><b>AI explanation draft</b><p>{rec.ai_recommendation || 'No AI explanation available; use the deterministic candidates and assumptions below.'}</p></div><div className="assumption-grid"><div><b>Assumptions</b>{(rec.assumptions || []).concat(rec.ai_assumptions || []).map((x: string, i: number) => <p key={i}>• {x}</p>)}</div><div><b>Risks & checks</b>{(rec.ai_risks || []).map((x: string, i: number) => <p key={i}>• {x}</p>)}</div></div><div className="match-list"><b>Code-calculated resource candidates</b>{(rec.resource_matches || []).map((match: Row, i: number) => <div className="match-row" key={i}><div className="match-need"><span>{nice(match.need)}</span><small>{nice(match.match_status)}{match.required_capacity ? ` · ${match.required_capacity} ${match.required_capacity_unit}` : ''}</small></div><div className="candidate-list">{(match.candidate_resources || []).map((candidate: Row) => { const isSuggested = (match.suggested_resource_ids || []).includes(candidate.resource_id); const checked = (selected[rec.id] || []).includes(candidate.resource_id); return <label className={`candidate ${isSuggested ? 'suggested' : ''}`} key={candidate.resource_id}><input type="checkbox" disabled={!canWrite || !isSuggested || candidate.fit_status === 'insufficient_capacity'} checked={checked} onChange={() => choose(rec.id, candidate.resource_id)} /><b>{candidate.code}</b><span>{candidate.display_name}</span><small>{candidate.capacity} {candidate.capacity_unit} · {nice(candidate.fit_status)}</small>{isSuggested && <em>Suggested</em>}</label> })}{!match.candidate_resources?.length && <small className="muted">No suitable available candidates.</small>}</div></div>)}</div>{canWrite && <div className="dispatch-footer"><button className="button button-danger-quiet" onClick={() => reject(rec)}>Reject draft</button>{confirming === rec.id ? <form className="approval-form" onSubmit={e => approve(e, rec)}><label>Coordinator note<input name="note" placeholder="Optional operational note" /></label><label>Capacity override reason<input name="override" placeholder="Required only for an override" /></label><label className="confirm-warning"><input type="checkbox" required /> I have reviewed candidates, assumptions and risks and explicitly approve dispatch.</label><button className="button button-primary" disabled={!selected[rec.id]?.length || busy === `approve-${rec.id}`}>Confirm dispatch</button><button type="button" className="button button-quiet" onClick={() => setConfirming(null)}>Cancel</button></form> : <button className="button button-primary" disabled={!selected[rec.id]?.length || rec.resource_shortage || busy === `approve-${rec.id}`} onClick={() => setConfirming(rec.id)}>Review & approve</button>}</div>}</article>)}</div> : <section className="panel"><Empty title="No dispatch drafts awaiting decision" text="Create a recommendation from a normalized report when resource coordination is needed." /></section>}
    <section className="panel assignments-panel"><PanelTitle title="Current open dispatches" subtitle="Resources remain assigned until a coordinator records field completion" />{assignments.length ? assignments.map(a => <div className="assignment-row" key={a.id}><div><b>Assignment #{a.id}</b><small>Resource #{a.resource_id} · Report #{a.report_id ?? '—'} · {fmt(a.assigned_at)}</small></div><StatusPill status={a.status} />{canWrite && <button className="button button-secondary button-small" onClick={() => void complete(a)}>Record completion & release</button>}</div>) : <Empty title="No active assignments" text="Approved and confirmed dispatches appear here." />}</section>
  </>
}

function Fact({ label, value }: { label: string; value: string | number }) { return <div><small>{label}</small><b>{value}</b></div> }

function Briefings({ token, summaries, handovers, canWrite, busy, action }: { token: string; summaries: Row[]; handovers: Row[]; canWrite: boolean; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void> }) {
  const [audio, setAudio] = useState<{ url: string; id: number } | null>(null)
  const createSummary = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const d = new FormData(event.currentTarget); void action('summary', () => api('/situation-summaries', token, { method: 'POST', body: JSON.stringify({ focus: d.get('focus') || null, report_limit: Number(d.get('limit')) }) }), 'Situation summary requested from current verified data snapshot.') }
  const createHandover = (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const form = event.currentTarget; const d = new FormData(form); void action('handover', () => api('/shift-handovers', token, { method: 'POST', body: JSON.stringify({ incoming_coordinator: d.get('incoming'), handover_notes: d.get('notes') || null, report_limit: 100 }) }), 'Shift handover saved with an attached situation summary.').then(() => form.reset()) }
  const createAudio = (id: number) => void action(`audio-${id}`, () => api(`/situation-summaries/${id}/audio`, token, { method: 'POST' }), `Audio briefing generated for summary #${id}.`)
  const playAudio = async (id: number) => { try { const response = await fetch(`${API}/situation-summaries/${id}/audio`, { headers: { Authorization: `Bearer ${token}` } }); if (!response.ok) throw new Error('Audio download failed'); const blob = await response.blob(); setAudio({ url: URL.createObjectURL(blob), id }) } catch (e) { window.alert((e as Error).message) } }
  return <><div className="page-heading"><div><span className="eyebrow">SITUATION AWARENESS / SHIFT TRANSFER</span><h1>Briefings & handover</h1><p>Summaries include an application-rendered facts block. Audio is generated from the saved briefing.</p></div><span className="count-chip">{summaries.length} saved summaries</span></div>
    {canWrite && <div className="overview-grid"><section className="panel"><PanelTitle title="Generate situation summary" subtitle="The database snapshot grounds its verified facts" /><form className="stack-form compact-form" onSubmit={createSummary}><label>Focus (optional)<input name="focus" maxLength={500} placeholder="e.g. north district access and rescue capacity" /></label><label>Recent reports to include<input name="limit" type="number" min="1" max="200" defaultValue="100" /></label><button className="button button-primary" disabled={busy === 'summary'}><Activity size={15} /> Generate summary</button></form></section><section className="panel"><PanelTitle title="Create shift handover" subtitle="Outgoing identity is recorded from your signed-in account" /><form className="stack-form compact-form" onSubmit={createHandover}><label>Incoming coordinator<input name="incoming" required minLength={2} placeholder="Coordinator name or email" /></label><label>Handover notes<textarea name="notes" rows={3} maxLength={5000} placeholder="Priority incidents, follow-up and field cautions" /></label><button className="button button-secondary" disabled={busy === 'handover'}><Send size={15} /> Save handover</button></form></section></div>}
    {audio && <section className="panel audio-player-panel"><PanelTitle title={`Field briefing · Summary #${audio.id}`} action={<button className="icon-button" onClick={() => { URL.revokeObjectURL(audio.url); setAudio(null) }} aria-label="Close audio player"><X size={17} /></button>} /><audio controls autoPlay src={audio.url}>Your browser does not support audio playback.</audio></section>}
    <section className="panel"><PanelTitle title="Situation summaries" subtitle="Known facts are code-authored; the AI note is qualitative context" />{summaries.length ? <div className="summary-list">{summaries.map(s => <article className="summary-card" key={s.id}><div className="summary-top"><div><span className="eyebrow">SUMMARY #{s.id} · {fmt(s.created_at)}</span><small>Created by {s.created_by} · {s.ai_model}</small></div><div className="summary-actions">{canWrite && <button className="button button-secondary button-small" disabled={busy === `audio-${s.id}`} onClick={() => createAudio(s.id)}><AudioLines size={15} /> Generate audio</button>}<button className="button button-quiet button-small" onClick={() => void playAudio(s.id)}>Play briefing</button></div></div><pre className="summary-text">{s.summary_text}</pre><details><summary>Verified source snapshot</summary><pre>{JSON.stringify(s.source_snapshot, null, 2)}</pre></details></article>)}</div> : <Empty title="No summaries generated" text="Create a current situation summary when Nexus text access is configured." />}</section>
    <section className="panel"><PanelTitle title="Shift handovers" subtitle="Handover records keep the incoming coordinator and notes together" />{handovers.length ? handovers.map(h => <article className="handover-card" key={h.id}><div><span className="eyebrow">HANDOVER #{h.id} · {fmt(h.created_at)}</span><p><b>{h.outgoing_coordinator}</b> → <b>{h.incoming_coordinator}</b></p>{h.handover_notes && <blockquote>{h.handover_notes}</blockquote>}<small>{h.situation_summary}</small></div></article>) : <Empty title="No handovers recorded" text="Save a handover to give the next shift an attributed summary and notes." />}</section>
  </>
}

function Team({ token, team, currentUser, busy, action, onPasswordChanged }: { token: string; team: User[]; currentUser: User | null; busy: string; action: (label: string, work: () => Promise<unknown>, success: string) => Promise<void>; onPasswordChanged: () => void }) {
  const [showCreate, setShowCreate] = useState(false)
  const createUser = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form)
    void action('create-user', () => api('/auth/users', token, { method: 'POST', body: JSON.stringify({ email: data.get('email'), full_name: data.get('full_name'), password: data.get('password'), role: data.get('role') }) }), 'Account created. Share its credentials through your approved secure channel.').then(() => { form.reset(); setShowCreate(false) })
  }
  const toggleActive = (account: User) => void action(`user-${account.id}`, () => api(`/auth/users/${account.id}/active`, token, { method: 'PATCH', body: JSON.stringify({ is_active: !account.is_active }) }), `${account.email} ${account.is_active ? 'deactivated' : 'activated'}.`)
  const changePassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form)
    const current = String(data.get('current_password') || ''); const next = String(data.get('new_password') || '')
    if (next !== String(data.get('confirm_password') || '')) { window.alert('The new passwords do not match.'); return }
    try {
      await api('/auth/change-password', token, { method: 'POST', body: JSON.stringify({ current_password: current, new_password: next }) })
      window.alert('Password changed. Please sign in again with your new password.')
      onPasswordChanged()
    } catch (e) { window.alert((e as Error).message || 'Could not change password') }
  }
  return <><div className="page-heading"><div><span className="eyebrow">ACCESS CONTROL / ACCOUNT ADMINISTRATION</span><h1>Team access</h1><p>Administrators create and deactivate accounts. Roles are enforced by the backend on every request.</p></div><button className="button button-primary" onClick={() => setShowCreate(!showCreate)}>+ Create account</button></div>
    {showCreate && <section className="panel"><PanelTitle title="Provision coordinator or viewer" subtitle="The initial administrator is created locally through the backend CLI" /><form className="form-row add-resource-form" onSubmit={createUser}><label>Full name<input name="full_name" required minLength={2} maxLength={120} /></label><label>Email<input name="email" required type="email" maxLength={254} /></label><label>Role<select name="role"><option value="coordinator">Coordinator</option><option value="viewer">Viewer</option></select></label><label>Temporary password<input name="password" type="password" required minLength={12} maxLength={128} autoComplete="new-password" /></label><button className="button button-primary" disabled={busy === 'create-user'}>Create account</button></form><small className="muted">Use a unique password of at least 12 characters. Deliver it to the account holder securely.</small></section>}
    <section className="panel"><PanelTitle title="Registered accounts" subtitle={`${team.length} accounts · role and active status are read from the database`} />{team.length ? team.map(account => <div className="team-row" key={account.id}><div className="avatar">{account.full_name.slice(0, 1).toUpperCase()}</div><div className="team-user"><b>{account.full_name}</b><small>{account.email} · {nice(account.role)}{account.last_login_at ? ` · last sign-in ${fmt(account.last_login_at)}` : ' · never signed in'}</small></div><span className={`status-pill ${account.is_active ? 'status-available' : 'status-unavailable'}`}>{account.is_active ? 'active' : 'inactive'}</span><button className="button button-secondary button-small" disabled={account.id === currentUser?.id || busy === `user-${account.id}`} title={account.id === currentUser?.id ? 'You cannot deactivate your own account' : ''} onClick={() => toggleActive(account)}>{account.is_active ? 'Deactivate' : 'Activate'}</button></div>) : <Empty title="No accounts returned" text="Refresh the console or use the initial administrator bootstrap command." />}</section>
    <section className="panel"><PanelTitle title="Change your password" subtitle="Changing the password invalidates this session" /><form className="form-row password-change-form" onSubmit={changePassword}><label>Current password<input name="current_password" type="password" required autoComplete="current-password" /></label><label>New password<input name="new_password" type="password" required minLength={12} maxLength={128} autoComplete="new-password" /></label><label>Confirm new password<input name="confirm_password" type="password" required minLength={12} maxLength={128} autoComplete="new-password" /></label><button className="button button-secondary">Change password</button></form></section>
  </>
}
