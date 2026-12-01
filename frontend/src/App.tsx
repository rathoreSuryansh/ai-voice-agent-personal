import { lazy, Suspense, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BedDouble, CalendarDays, Check, ChevronDown, Clock3, Headphones, Home, LayoutDashboard, MapPin, Menu, Mic2, Phone, Search, Settings2, Sparkles, X } from 'lucide-react'

const VoicePanel = lazy(() => import('./VoicePanel'))

type Tab = 'overview' | 'voice' | 'properties' | 'bookings' | 'calls'
type Property = { id: number; title: string; area: string; city: string; price_inr: number; bedrooms: number; area_sqft: number; property_type: string; description: string }
type Slot = { id: number; property_id: number; starts_at: string }
type Booking = { id: number; property_id: number; slot_id: number; customer_name: string; phone: string; starts_at: string; property_title: string; area: string }
type Call = { id: number; room_name: string; channel: string; status: string; outcome: string; language: string | null; started_at: string; ended_at: string | null; transcript: { role: string; text: string }[]; usage: Record<string, unknown>; avg_latency_ms: number | null; estimated_cost_usd: number | null; callback_name: string | null; callback_phone: string | null }
type Stats = { properties: number; available_slots: number; bookings: number; calls: number; handoffs: number; avg_latency_ms: number | null; estimated_cost_usd: number | null }

const api = async <T,>(path: string, init?: RequestInit): Promise<T> => {
  const accessCode = window.sessionStorage.getItem('harbor-access-code')
  const headers = new Headers(init?.headers)
  if (accessCode) headers.set('X-Demo-Access', accessCode)
  const response = await fetch(`/api${path}`, { ...init, headers })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(error.detail || 'Request failed')
  }
  return response.json()
}

const money = (value: number) => value >= 10000000 ? `₹${(value / 10000000).toFixed(2)} Cr` : `₹${(value / 100000).toFixed(0)} L`
const date = (value: string) => new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' }).format(new Date(value))
const outcomeLabel = (value: string) => ({ viewing_booked: 'Viewing booked', callback_requested: 'Callback requested', transferred: 'Transferred', answered: 'Answered', in_progress: 'In progress' }[value] || value)

const tileClasses = ['tile-ocean', 'tile-sand', 'tile-olive', 'tile-indigo', 'tile-rose', 'tile-sky', 'tile-forest', 'tile-sunset']

function PropertyArt({ index, compact = false }: { index: number; compact?: boolean }) {
  return <div className={`property-art ${tileClasses[index % tileClasses.length]} ${compact ? 'compact' : ''}`}>
    <div className="art-sun" /><div className="art-building art-back" /><div className="art-building art-front"><span /><span /><span /></div><div className="art-ground" />
  </div>
}

export default function App() {
  const [tab, setTab] = useState<Tab>('overview')
  const [properties, setProperties] = useState<Property[]>([])
  const [bookings, setBookings] = useState<Booking[]>([])
  const [calls, setCalls] = useState<Call[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [bedFilter, setBedFilter] = useState('all')
  const [selectedProperty, setSelectedProperty] = useState<Property | null>(null)
  const [selectedCall, setSelectedCall] = useState<Call | null>(null)
  const [slots, setSlots] = useState<Slot[]>([])
  const [slotId, setSlotId] = useState('')
  const [customerName, setCustomerName] = useState('')
  const [phone, setPhone] = useState('')
  const [formError, setFormError] = useState('')
  const [formSuccess, setFormSuccess] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [voiceOpened, setVoiceOpened] = useState(false)
  const [requiresAccess, setRequiresAccess] = useState(false)
  const [accessInput, setAccessInput] = useState('')

  const refresh = async () => {
    try {
      const [p, b, c, s] = await Promise.all([
        api<Property[]>('/properties'), api<Booking[]>('/bookings'), api<Call[]>('/calls'), api<Stats>('/overview'),
      ])
      setProperties(p); setBookings(b); setCalls(c); setStats(s); setError('')
      setRequiresAccess(false)
    } catch (e) {
      const message = e instanceof Error ? e.message : 'Could not connect to the API'
      if (message === 'Enter the demo access code.') setRequiresAccess(true)
      setError(message)
    }
    finally { setLoading(false) }
  }

  useEffect(() => { refresh(); const interval = window.setInterval(refresh, 15000); return () => window.clearInterval(interval) }, [])
  useEffect(() => { if (tab === 'voice') setVoiceOpened(true) }, [tab])

  const filtered = useMemo(() => properties.filter(p => {
    const term = search.toLowerCase().trim()
    return (!term || `${p.title} ${p.area} ${p.property_type}`.toLowerCase().includes(term)) && (bedFilter === 'all' || p.bedrooms >= Number(bedFilter))
  }), [properties, search, bedFilter])

  const openBooking = async (property: Property) => {
    setSelectedProperty(property); setFormError(''); setFormSuccess(''); setSlotId(''); setCustomerName(''); setPhone('')
    try { setSlots(await api<Slot[]>(`/properties/${property.id}/slots`)) }
    catch { setSlots([]); setFormError('Could not load viewing slots.') }
  }

  const submitBooking = async (event: FormEvent) => {
    event.preventDefault(); setFormError(''); setFormSuccess('')
    if (!selectedProperty || !slotId) { setFormError('Choose a viewing time.'); return }
    try {
      const result = await api<{ id: number }>('/bookings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ property_id: selectedProperty.id, slot_id: Number(slotId), customer_name: customerName, phone }) })
      setFormSuccess(`Viewing confirmed · Booking #${result.id}`)
      setSlots(current => current.filter(slot => slot.id !== Number(slotId)))
      setSlotId(''); await refresh()
    } catch (e) { setFormError(e instanceof Error ? e.message : 'Could not create booking') }
  }

  const nav = [
    { id: 'overview' as Tab, label: 'Overview', icon: LayoutDashboard },
    { id: 'voice' as Tab, label: 'Talk to Harbor', icon: Mic2 },
    { id: 'properties' as Tab, label: 'Properties', icon: Home },
    { id: 'bookings' as Tab, label: 'Viewings', icon: CalendarDays },
    { id: 'calls' as Tab, label: 'Call history', icon: Headphones },
  ]

  const unlock = async (event: FormEvent) => {
    event.preventDefault()
    window.sessionStorage.setItem('harbor-access-code', accessInput.trim())
    await refresh()
  }

  if (requiresAccess) return <div className="access-page"><form className="access-card" onSubmit={unlock}>
    <div className="brand"><div className="brand-mark"><Mic2 size={20} /></div><div><strong>harbor<span>.</span></strong><small>VOICE CONCIERGE</small></div></div>
    <h1>Open the demo</h1><p>Enter the access code shared by the project owner to try the voice assistant and view bookings.</p>
    <label htmlFor="demo-access-code">Demo access code</label>
    <input id="demo-access-code" type="password" required value={accessInput} onChange={event => setAccessInput(event.target.value)} autoComplete="off" />
    <button className="primary-button" type="submit">Open dashboard <ArrowRight size={16} /></button>
    {error && <span className="form-error">{error}</span>}
  </form></div>

  return <div className="app-shell">
    <aside className={`sidebar ${menuOpen ? 'open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Mic2 size={20} strokeWidth={2.5} /></div><div><strong>harbor<span>.</span></strong><small>VOICE CONCIERGE</small></div></div>
      <div className="workspace-label">WORKSPACE</div>
      <nav>{nav.map(item => <button key={item.id} className={`nav-item ${tab === item.id ? 'active' : ''}`} onClick={() => { setTab(item.id); setMenuOpen(false) }}><item.icon size={18} /><span>{item.label}</span>{item.id === 'bookings' && bookings.length > 0 && <em>{bookings.length}</em>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="agent-card"><div className="agent-orb"><Activity size={18} /></div><strong>Harbor agent</strong><span>Speak to your property assistant in the dashboard.</span><button className="agent-card-link" onClick={() => { setTab('voice'); setMenuOpen(false) }}>Open voice studio <ArrowRight size={14} /></button></div><div className="sidebar-footer"><Settings2 size={16} /> Demo workspace <ChevronDown size={15} /></div></div>
    </aside>
    <main className="main-content">
      <header className="topbar"><button className="mobile-menu" onClick={() => setMenuOpen(!menuOpen)}><Menu size={20} /></button><div className="breadcrumb">Workspace <span>/</span> <strong>{nav.find(n => n.id === tab)?.label}</strong></div><div className="top-actions"><span className="demo-badge"><span /> DEMO DATA</span><div className="avatar">SS</div></div></header>
      {error && <div className="api-error">The dashboard could not reach the local API: {error}. Start the API server and refresh this page.</div>}
      {loading ? <div className="loading">Loading workspace...</div> : <div className="page-wrap">
        {tab === 'overview' && <>
          <div className="page-heading"><div><div className="eyebrow">{new Intl.DateTimeFormat('en-IN', { weekday: 'long', timeZone: 'Asia/Kolkata' }).format(new Date()).toUpperCase()} · YOUR PROPERTY DESK</div><h1>Good to see you, Suryansh <span className="wave">✳</span></h1><p>Here’s what’s happening with your voice concierge today.</p></div><button className="secondary-button" onClick={refresh}><Activity size={16} /> Refresh data</button></div>
          <div className="hero"><div className="hero-content"><div className="hero-kicker"><Sparkles size={14} /> YOUR AI PROPERTY ASSISTANT</div><h2>Every property enquiry,<br /><em>beautifully handled.</em></h2><p>Explore listings, manage viewings, and review conversations from one calm workspace.</p><button className="hero-button" onClick={() => setTab('voice')}>Talk to Harbor <ArrowRight size={16} /></button></div><div className="hero-illustration"><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /><div className="hero-center"><Mic2 size={43} /></div><div className="sound-wave wave-left"><i /><i /><i /><i /><i /></div><div className="sound-wave wave-right"><i /><i /><i /><i /><i /></div></div></div>
          <div className="section-title"><div><h3>At a glance</h3><p>A live view of your demo workspace</p></div><span>Updated every 15 sec</span></div>
          <div className="stats-grid"><Stat icon={Home} label="Active listings" value={stats?.properties ?? 0} note="Udupi demo inventory" tone="blue" /><Stat icon={CalendarDays} label="Viewings booked" value={stats?.bookings ?? 0} note="Confirmed appointments" tone="mint" /><Stat icon={Phone} label="Conversations" value={stats?.calls ?? 0} note="Browser & phone sessions" tone="peach" /><Stat icon={Clock3} label="Avg. response" value={stats?.avg_latency_ms ? `${(stats.avg_latency_ms / 1000).toFixed(1)}s` : '—'} note="Measured after live calls" tone="lavender" /></div>
          <div className="dashboard-grid"><section className="panel"><div className="panel-heading"><div><h3>Featured properties</h3><p>Ready for your agent to recommend</p></div><button className="text-button" onClick={() => setTab('properties')}>View all <ArrowRight size={15} /></button></div><div className="feature-list">{properties.slice(0, 3).map((p, index) => <div className="feature-row" key={p.id}><PropertyArt index={index} compact /><div className="feature-info"><strong>{p.title}</strong><span><MapPin size={12} /> {p.area}, Udupi</span></div><b>{money(p.price_inr)}</b></div>)}</div></section><section className="panel activity-panel"><div className="panel-heading"><div><h3>Recent activity</h3><p>The latest actions across your desk</p></div><div className="panel-icon"><Activity size={17} /></div></div><div className="activity-list">{bookings.length === 0 && calls.length === 0 ? <div className="empty-activity"><div><Sparkles size={22} /></div><strong>Your activity starts here</strong><span>Book a sample viewing or connect LiveKit to see conversations.</span></div> : <>{bookings.slice(-3).reverse().map(b => <div className="activity-row" key={`b-${b.id}`}><div className="activity-icon mint"><Check size={15} /></div><div><strong>Viewing booked</strong><span>{b.customer_name} · {b.property_title}</span></div><small>{date(b.starts_at)}</small></div>)}{calls.slice(0, 3).map(c => <div className="activity-row" key={`c-${c.id}`}><div className="activity-icon blue"><Phone size={15} /></div><div><strong>{outcomeLabel(c.outcome)}</strong><span>{c.channel} conversation</span></div><small>{date(c.started_at)}</small></div>)}</>}</div></section></div>
        </>}
        {voiceOpened && <Suspense fallback={tab === 'voice' ? <div className="loading">Opening voice studio...</div> : null}><VoicePanel visible={tab === 'voice'} onSessionEnd={refresh} /></Suspense>}
        {tab === 'properties' && <><div className="page-heading"><div><div className="eyebrow">DISCOVER THE INVENTORY</div><h1>Properties <span className="count-chip">{filtered.length}</span></h1><p>Curated demo listings across Udupi and its neighbourhoods.</p></div><span className="section-tag">Sample listings only</span></div><div className="filter-bar"><div className="search-box"><Search size={18} /><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by property, area or type..." /></div><select value={bedFilter} onChange={e => setBedFilter(e.target.value)}><option value="all">All bedrooms</option><option value="1">1+ bedrooms</option><option value="2">2+ bedrooms</option><option value="3">3+ bedrooms</option></select></div><div className="property-grid">{filtered.map(p => <article className="property-card" key={p.id}><PropertyArt index={properties.findIndex(q => q.id === p.id)} /><div className="property-card-body"><div className="property-topline"><span>{p.property_type}</span><b>{money(p.price_inr)}</b></div><h3>{p.title}</h3><div className="property-location"><MapPin size={14} /> {p.area}, Udupi</div><p>{p.description}</p><div className="property-meta"><span><BedDouble size={16} /> {p.bedrooms} beds</span><span>{p.area_sqft.toLocaleString('en-IN')} sq ft</span></div><button className="property-action" onClick={() => openBooking(p)}>Book a viewing <ArrowUpRight size={17} /></button></div></article>)}</div>{filtered.length === 0 && <div className="empty-list">No properties match those filters.</div>}</>}
        {tab === 'bookings' && <><div className="page-heading"><div><div className="eyebrow">YOUR SCHEDULE</div><h1>Viewings <span className="count-chip">{bookings.length}</span></h1><p>Confirmed appointments from the agent and dashboard.</p></div><button className="primary-button" onClick={() => setTab('properties')}>+ New viewing</button></div><section className="panel list-panel"><div className="table-head booking-table"><span>PROPERTY</span><span>VISITOR</span><span>DATE & TIME</span><span>STATUS</span></div>{bookings.length === 0 ? <div className="empty-list"><CalendarDays size={28} /><strong>No viewings yet</strong><span>Choose a property to book the first demo appointment.</span></div> : bookings.map(b => <div className="table-row booking-table" key={b.id}><div><strong>{b.property_title}</strong><small>{b.area}, Udupi</small></div><div><strong>{b.customer_name}</strong><small>{b.phone}</small></div><span>{date(b.starts_at)}</span><span className="confirmed"><Check size={13} /> Confirmed</span></div>)}</section></>}
        {tab === 'calls' && <><div className="page-heading"><div><div className="eyebrow">EVERY CONVERSATION COUNTS</div><h1>Call history <span className="count-chip">{calls.length}</span></h1><p>Transcripts and outcomes appear here after LiveKit sessions.</p></div><span className="section-tag">Live records only</span></div><div className="call-summary"><div><span>Total calls</span><strong>{stats?.calls ?? 0}</strong><ArrowUpRight size={20} /></div><div><span>Human transfers</span><strong>{stats?.handoffs ?? 0}</strong><ArrowDownRight size={20} /></div><div><span>Estimated AI cost</span><strong>{stats?.estimated_cost_usd != null ? `$${stats.estimated_cost_usd.toFixed(4)}` : '—'}</strong><Sparkles size={20} /></div></div><section className="panel list-panel"><div className="table-head call-table"><span>SESSION</span><span>CHANNEL</span><span>OUTCOME</span><span>LATENCY</span><span>STARTED</span></div>{calls.length === 0 ? <div className="empty-list"><Headphones size={28} /><strong>No calls recorded yet</strong><span>Once LiveKit is connected, browser and phone sessions will show here.</span></div> : calls.map(c => <button className="table-row call-table call-button" key={c.id} onClick={() => setSelectedCall(c)}><div><strong>Session #{c.id}</strong><small>{c.room_name}</small></div><span className="capitalized">{c.channel}</span><span className={`outcome outcome-${c.outcome}`}>{outcomeLabel(c.outcome)}</span><span>{c.avg_latency_ms ? `${(c.avg_latency_ms / 1000).toFixed(1)} s` : '—'}</span><span>{date(c.started_at)}</span></button>)}</section></>}
      </div>}
    </main>
    {selectedProperty && <div className="modal-backdrop" onClick={() => setSelectedProperty(null)}><div className="modal" onClick={e => e.stopPropagation()}><button className="modal-close" onClick={() => setSelectedProperty(null)}><X size={19} /></button><div className="modal-eyebrow">SCHEDULE A VISIT</div><h2>Book a viewing</h2><p className="modal-subtitle">{selectedProperty.title} · {selectedProperty.area}, Udupi</p><form onSubmit={submitBooking}><label>Available time<select required value={slotId} onChange={e => setSlotId(e.target.value)}><option value="">Choose a time</option>{slots.map(s => <option key={s.id} value={s.id}>{date(s.starts_at)}</option>)}</select></label><label>Your name<input required minLength={2} value={customerName} onChange={e => setCustomerName(e.target.value)} placeholder="Full name" /></label><label>Callback number<input required minLength={7} value={phone} onChange={e => setPhone(e.target.value)} placeholder="+91 98765 43210" /></label>{formError && <div className="form-error">{formError}</div>}{formSuccess && <div className="form-success"><Check size={16} /> {formSuccess}</div>}<button className="primary-button form-submit" disabled={slots.length === 0}>Confirm viewing <ArrowRight size={16} /></button></form><small className="demo-note">This booking uses sample property data and is for demo purposes.</small></div></div>}
    {selectedCall && <div className="modal-backdrop" onClick={() => setSelectedCall(null)}><div className="modal call-modal" onClick={e => e.stopPropagation()}><button className="modal-close" onClick={() => setSelectedCall(null)}><X size={19} /></button><div className="modal-eyebrow">CONVERSATION DETAILS</div><h2>Session #{selectedCall.id}</h2><p className="modal-subtitle">{date(selectedCall.started_at)} · {outcomeLabel(selectedCall.outcome)} · Estimated AI cost {selectedCall.estimated_cost_usd != null ? `$${selectedCall.estimated_cost_usd.toFixed(4)}` : 'unavailable'}</p>{selectedCall.callback_phone && <div className="callback-card"><strong>Callback requested</strong><span>{selectedCall.callback_name} · {selectedCall.callback_phone}</span></div>}<div className="transcript"><h4>Transcript</h4>{selectedCall.transcript.length ? selectedCall.transcript.map((line, index) => <div className={`message ${line.role}`} key={index}><small>{line.role === 'assistant' ? 'HARBOR' : 'CALLER'}</small><p>{line.text}</p></div>) : <p className="muted">No transcript was captured for this session.</p>}</div><div className="usage-block"><strong>Usage data</strong><pre>{Object.keys(selectedCall.usage).length ? JSON.stringify(selectedCall.usage, null, 2) : 'Available after a live session'}</pre></div></div></div>}
  </div>
}

function Stat({ icon: Icon, label, value, note, tone }: { icon: typeof Home; label: string; value: string | number; note: string; tone: string }) {
  return <div className="stat-card"><div className={`stat-icon ${tone}`}><Icon size={20} /></div><span>{label}</span><strong>{value}</strong><small>{note}</small></div>
}
