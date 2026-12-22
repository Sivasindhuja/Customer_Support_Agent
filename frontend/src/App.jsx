import React, { useEffect, useRef, useState } from 'react'
import * as api from './api/client'

const DEMO_ACCOUNTS = [
  { role: 'Customer', email: 'customer@example.com', password: 'CustomerPass123!', tone: 'customer', note: 'Ask about orders, returns, refunds' },
  { role: 'Support agent', email: 'agent@example.com', password: 'AgentPass123!', tone: 'agent', note: 'Handle escalations & replies' },
  { role: 'Admin', email: 'admin@example.com', password: 'AdminPass123!', tone: 'admin', note: 'Manage knowledge & oversight' },
]

function initials(text = '') {
  const parts = String(text).split(/[@.\s_-]+/).filter(Boolean)
  return ((parts[0]?.[0] || 'U') + (parts[1]?.[0] || '')).toUpperCase()
}

function statusPill(status = '', control = '') {
  const s = (control || status || '').toLowerCase()
  if (s.includes('human') || s === 'claimed') return 'pill warn'
  if (s.includes('resolved') || s.includes('closed')) return 'pill success'
  if (s.includes('escalat') || s.includes('open')) return 'pill info'
  return 'pill neutral'
}

function Brand({ small = false }) {
  return (
    <div className={small ? 'topbar-brand' : 'brand'}>
      <div className="brand-mark" aria-hidden="true">✦</div>
      <div>
        <div className={small ? 'topbar-title' : 'brand-name'}>ShopAssist</div>
        <div className={small ? 'topbar-sub' : 'brand-tag'}>AI e-commerce support</div>
      </div>
    </div>
  )
}

function Login({ onLoggedIn }) {
  const [email, setEmail] = useState('customer@example.com')
  const [password, setPassword] = useState('CustomerPass123!')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function submit(e) {
    e.preventDefault()
    setLoading(true); setError('')
    try {
      const data = await api.login(email, password)
      onLoggedIn(data.user)
    } catch (err) {
      setError(err.message || 'Login failed')
    } finally { setLoading(false) }
  }

  function useDemo(a) { setEmail(a.email); setPassword(a.password); setError('') }

  return (
    <div className="login-page">
      <div className="login-shell">
        <div className="login-hero">
          <Brand />
          <h1>Customer support, handled with clarity.</h1>
          <p className="hero-lead">Get grounded answers from approved policies, track orders, check refund eligibility, and escalate to a human agent when needed.</p>
          <ul className="feature-list">
            <li><span className="feature-icon">📚</span><span><strong>Grounded answers</strong> with source citations from your knowledge base.</span></li>
            <li><span className="feature-icon">📦</span><span><strong>Order & refund help</strong> using real account/order tools.</span></li>
            <li><span className="feature-icon">🤝</span><span><strong>Smooth handoff</strong> to a human support agent when issues need it.</span></li>
          </ul>
        </div>

        <div className="login-card">
          <h2>Welcome back</h2>
          <p className="sub">Sign in to continue to your support workspace.</p>
          {error && <div className="error-banner">{error}</div>}
          <form onSubmit={submit}>
            <div className="field">
              <label htmlFor="email">Email</label>
              <input id="email" className="input" value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="username" />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input id="password" className="input" type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Enter your password" autoComplete="current-password" />
            </div>
            <button className="btn btn-block" disabled={loading} type="submit">{loading ? 'Signing in…' : 'Sign in'}</button>
          </form>

          <div className="login-divider"><span>Demo accounts</span></div>
          <div className="demo-accounts">
            {DEMO_ACCOUNTS.map(a => (
              <button key={a.email} type="button" className="demo-account" onClick={() => useDemo(a)}>
                <div className="demo-left">
                  <div className={`demo-avatar ${a.tone}`}>{a.role[0]}</div>
                  <div>
                    <span className="demo-role">{a.role}</span>
                    <span className="demo-email">{a.note}</span>
                  </div>
                </div>
                <span className="demo-use">Use</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function Citations({ citations }) {
  if (!citations || citations.length === 0) return null
  return (
    <div className="citations">
      <div className="citations-label">Sources</div>
      <ul className="citation-list">
        {citations.map((c, i) => (
          <li key={c.chunk_id || i} className="citation-chip">
            <span>{c.title || 'Untitled'}</span>
            {c.source_type ? <span className="pill neutral" style={{padding:'1px 6px'}}>{c.source_type}</span> : null}
            {typeof c.score === 'number' ? <span className="score">{c.score.toFixed(3)}</span> : null}
          </li>
        ))}
      </ul>
    </div>
  )
}

function MemoryPanel() {
  const [items, setItems] = useState([])
  const [err, setErr] = useState('')
  async function load() { try { const d = await api.listMyMemories(); setItems(d.items || []) } catch (e) { setErr(e.message) } }
  useEffect(() => { load() }, [])
  async function del(id) { try { await api.deleteMyMemory(id); await load() } catch (e) { setErr(e.message) } }
  return (
    <div className="sidebar-section">
      <div className="sidebar-section-head">
        <h4>Saved memory</h4>
        <span className="count-badge">{items.length}</span>
      </div>
      {err && <div className="error-banner" style={{marginBottom:10}}>{err}</div>}
      {items.length === 0 ? (
        <div className="muted small">No saved memories yet. Details you share may be remembered to help you faster next time.</div>
      ) : (
        <ul className="memory-list">
          {items.map(m => (
            <li key={m.id} className="memory-item">
              <div className="memory-top">
                <span className="pill neutral">{m.memory_type}</span>
                <span className="memory-key">{m.memory_key}</span>
              </div>
              <div className="memory-content">{m.content}</div>
              <button className="link-btn" onClick={() => del(m.id)}>Remove</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ChatView({ user, onLogout }) {
  const [conversations, setConversations] = useState([])
  const [activeId, setActiveId] = useState(null)
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [loadingConvs, setLoadingConvs] = useState(false)
  const [error, setError] = useState('')
  const bottomRef = useRef(null)

  const activeConv = conversations.find(c => c.id === activeId)

  async function loadConversations(selectId = null) {
    setLoadingConvs(true)
    try {
      const data = await api.listConversations()
      const items = data.items || []
      setConversations(items)
      if (selectId) setActiveId(selectId)
      else if (!activeId && items[0]) setActiveId(items[0].id)
    } catch (e) { setError(e.message) }
    finally { setLoadingConvs(false) }
  }
  async function loadConversation(id) {
    if (!id) { setMessages([]); return }
    try { const data = await api.getConversation(id); setMessages(data.messages || []) } catch (e) { setError(e.message) }
  }
  useEffect(() => { loadConversations() }, [])
  useEffect(() => { if (activeId) loadConversation(activeId) }, [activeId])
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  async function sendText(text) {
    const msg = (text || '').trim()
    if (!msg || loading) return
    setError(''); setLoading(true)
    setMessages(m => [...m, { id: `tmp-${Date.now()}`, role: 'customer', content: msg, citations: [] }])
    setInput('')
    try {
      const res = await api.sendChat(msg, activeId)
      const convId = res.conversation?.id
      if (convId && convId !== activeId) setActiveId(convId)
      if (convId) await loadConversation(convId)
      await loadConversations(convId)
    } catch (err) { setError(err.message || 'Failed to send message') }
    finally { setLoading(false) }
  }

  async function send(e) { e.preventDefault(); await sendText(input) }

  const suggestions = [
    'What is the return window for delivered orders?',
    'Can you check order ORD-10001 status?',
    'Am I eligible for a refund for ORD-10001?',
    'I need help with a damaged item',
  ]

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left"><Brand small /></div>
        <div className="topbar-right">
          <div className="user-chip">
            <div className="user-avatar">{initials(user?.email)}</div>
            <div className="user-meta">
              <div className="user-email">{user?.email}</div>
              <div className="user-role">{user?.role}</div>
            </div>
          </div>
          <button className="btn secondary sm" onClick={onLogout}>Log out</button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-head">
            <h3>Conversations</h3>
            <button className="btn secondary sm" onClick={() => { setActiveId(null); setMessages([]); setError('') }}>+ New</button>
          </div>
          {error && <div className="error-banner">{error}</div>}
          {loadingConvs && conversations.length === 0 ? <div className="muted small">Loading conversations…</div> : null}
          <ul className="conv-list">
            {conversations.map(c => (
              <li key={c.id} className={`conv-item ${c.id === activeId ? 'active' : ''}`} onClick={() => setActiveId(c.id)}>
                <div className="conv-top">
                  <div className="conv-title">{c.title || 'Conversation'}</div>
                  <span className={statusPill(c.status, c.control_mode)}>{c.control_mode === 'human' ? 'Human' : c.status}</span>
                </div>
                <div className="conv-meta">
                  <span>{c.control_mode === 'human' ? 'Agent handling' : 'AI assistant'}</span>
                  <span className="dot">•</span>
                  <span>{c.id.slice(0, 8)}</span>
                </div>
              </li>
            ))}
            {!loadingConvs && conversations.length === 0 && (
              <li className="empty-state" style={{padding:'18px 14px'}}>
                <div className="empty-icon">💬</div>
                <p>No conversations yet. Start a new chat!</p>
              </li>
            )}
          </ul>
          <MemoryPanel />
        </aside>

        <main className="main-panel">
          <div className="panel-head">
            <div>
              <h2>{activeConv ? (activeConv.title || 'Conversation') : 'New support chat'}</h2>
              <p>{activeConv ? 'Ask follow-up questions or request help with an order.' : 'Get help with orders, returns, refunds, and product questions.'}</p>
            </div>
            <div className="panel-badges">
              {activeConv ? <span className={statusPill(activeConv.status, activeConv.control_mode)}>{activeConv.control_mode === 'human' ? 'Human agent' : 'AI active'}</span> : <span className="pill primary">AI powered</span>}
              <span className="pill neutral">Grounded answers</span>
            </div>
          </div>

          <div className="messages">
            {messages.length === 0 && !loading && (
              <div className="empty-state" style={{margin:'auto', maxWidth:520}}>
                <div className="empty-icon">👋</div>
                <strong style={{display:'block', color:'var(--text)', marginBottom:4}}>How can we help today?</strong>
                <p>Ask about a policy, track an order, or check refund eligibility. Use a suggestion below to get started.</p>
              </div>
            )}
            {messages.map(m => {
              const isUser = m.role === 'customer'
              return (
                <div key={m.id} className={`msg-row ${isUser ? 'user' : 'assistant'}`}>
                  <div className="msg-avatar">{isUser ? initials(user?.email) : '✦'}</div>
                  <div className="msg-bubble">
                    <div className="msg-role">{isUser ? 'You' : (m.role === 'support_agent' ? 'Support agent' : 'ShopAssist')}</div>
                    <div className="msg-content">{m.content}</div>
                    {!isUser && <Citations citations={m.citations || []} />}
                  </div>
                </div>
              )
            })}
            {loading && (
              <div className="msg-row assistant">
                <div className="msg-avatar">✦</div>
                <div className="msg-bubble">
                  <div className="msg-role">ShopAssist</div>
                  <div className="typing" aria-label="Assistant is typing"><span></span><span></span><span></span></div>
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <div className="composer-wrap">
            <div className="suggestions">
              {suggestions.map(s => (
                <button key={s} type="button" className="suggestion-chip" disabled={loading} onClick={() => sendText(s)}>{s}</button>
              ))}
            </div>
            <form className="composer" onSubmit={send}>
              <input className="input" value={input} onChange={e => setInput(e.target.value)} placeholder="Type your message… (e.g. “Where is order ORD-10001?”)" disabled={loading} />
              <button className="btn" type="submit" disabled={loading || !input.trim()}>{loading ? 'Sending…' : 'Send'}</button>
            </form>
            <div className="composer-meta"><span>🔒</span><span>Answers are grounded in approved knowledge when available. If a human agent takes over, AI pauses automatically.</span></div>
          </div>
        </main>
      </div>
    </div>
  )
}

function SupportDashboard({ user, onLogout }) {
  const [items, setItems] = useState([])
  const [active, setActive] = useState(null)
  const [detail, setDetail] = useState(null)
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function loadQueue() {
    try { const data = await api.getSupportQueue(); setItems(data.items || []) } catch (e) { setError(e.message) }
  }
  async function loadDetail(id) {
    if (!id) return setDetail(null)
    try { const d = await api.getSupportConversation(id); setDetail(d) } catch (e) { setError(e.message) }
  }
  useEffect(() => { loadQueue() }, [])
  useEffect(() => { if (active) loadDetail(active) }, [active])

  async function doAction(fn) {
    setLoading(true); setError('')
    try { await fn(); await loadQueue(); if (active) await loadDetail(active) } catch (e) { setError(e.message) } finally { setLoading(false) }
  }

  const activeItem = items.find(i => i.id === active)

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <Brand small />
          <span className="pill primary" style={{marginLeft:8}}>Support workspace</span>
        </div>
        <div className="topbar-right">
          <div className="user-chip">
            <div className="user-avatar" style={{background:'#ecfdf3', color:'#1a8a57'}}>{initials(user?.email)}</div>
            <div className="user-meta">
              <div className="user-email">{user?.email}</div>
              <div className="user-role">{user?.role?.replace('_', ' ')}</div>
            </div>
          </div>
          <button className="btn secondary sm" onClick={onLogout}>Log out</button>
        </div>
      </header>

      <div className="workspace support">
        <aside className="sidebar">
          <div className="sidebar-head">
            <h3>Escalation queue</h3>
            <button className="btn ghost sm" onClick={loadQueue} title="Refresh">↻ Refresh</button>
          </div>
          {error && <div className="error-banner">{error}</div>}
          <ul className="conv-list" style={{maxHeight:'calc(100vh - 220px)'}}>
            {items.map(c => (
              <li key={c.id} className={`conv-item ${c.id === active ? 'active' : ''}`} onClick={() => setActive(c.id)}>
                <div className="conv-top">
                  <div className="conv-title">{c.title || 'Conversation'}</div>
                  <span className={statusPill(c.status, c.control_mode)}>{c.control_mode || c.status}</span>
                </div>
                <div className="conv-meta">
                  <span><span className={`status-dot ${c.control_mode === 'human' ? 'claimed' : c.status}`}></span>{c.assigned_agent_id ? 'Claimed' : 'Unclaimed'}</span>
                  <span className="dot">•</span>
                  <span>{c.id.slice(0, 8)}</span>
                </div>
              </li>
            ))}
            {items.length === 0 && (
              <li className="empty-state" style={{padding:'20px 14px'}}>
                <div className="empty-icon">✅</div>
                <p>No escalated conversations right now.</p>
              </li>
            )}
          </ul>
        </aside>

        <main className="main-panel">
          {!detail ? (
            <div className="messages" style={{justifyContent:'center'}}>
              <div className="empty-state" style={{margin:'auto', maxWidth:460}}>
                <div className="empty-icon">📥</div>
                <strong style={{display:'block', color:'var(--text)', marginBottom:4}}>Select a conversation</strong>
                <p>Pick an escalated conversation from the queue to review context, claim it, and reply.</p>
              </div>
            </div>
          ) : (
            <>
              <div className="panel-head">
                <div>
                  <h2>{activeItem?.title || 'Conversation'} <span className="muted" style={{fontWeight:500}}>#{detail.id.slice(0, 8)}</span></h2>
                  <div className="detail-meta">
                    <span className={statusPill(detail.status, detail.control_mode)}>{detail.control_mode === 'human' ? 'Human control' : 'AI control'}</span>
                    <span className="pill neutral">Status: {detail.status}</span>
                    <span className="pill neutral">{detail.assigned_agent_id ? 'Assigned to you/team' : 'Unassigned'}</span>
                  </div>
                </div>
                <div className="panel-badges">
                  <button className="btn secondary sm" disabled={loading} onClick={() => doAction(() => api.claimSupportConversation(detail.id))}>Claim</button>
                </div>
              </div>

              <div className="messages">
                {(detail.messages || []).map(m => {
                  const isCustomer = m.role === 'customer'
                  return (
                    <div key={m.id} className={`msg-row ${isCustomer ? 'user' : 'assistant'}`}>
                      <div className="msg-avatar" style={!isCustomer && m.role === 'support_agent' ? {background:'#dcfce7', color:'#166534'} : undefined}>{isCustomer ? 'C' : (m.role === 'support_agent' ? 'A' : '✦')}</div>
                      <div className="msg-bubble" style={isCustomer ? {background:'#eef2ff', color:'#273446', border:'1px solid #dbe4ff', boxShadow:'none'} : undefined}>
                        <div className="msg-role" style={isCustomer ? {color:'#667085', textAlign:'left'} : undefined}>{isCustomer ? 'Customer' : (m.role === 'support_agent' ? 'Support agent' : 'ShopAssist AI')}</div>
                        <div className="msg-content">{m.content}</div>
                      </div>
                    </div>
                  )
                })}
              </div>

              <div className="action-bar">
                <button className="btn secondary sm" disabled={loading} onClick={() => doAction(() => api.resolveSupportConversation(detail.id, { resolution_note: 'Resolved by support', return_to_ai: false }))}>Mark resolved</button>
                <button className="btn ghost sm" disabled={loading} onClick={() => doAction(() => api.resolveSupportConversation(detail.id, { resolution_note: 'Returned to AI', return_to_ai: true }))}>Return to AI</button>
                <span className="muted small" style={{marginLeft:'auto'}}>Replying as a human agent pauses AI for this conversation.</span>
              </div>

              <div className="composer-wrap" style={{paddingTop:12}}>
                <form className="composer" onSubmit={(e) => { e.preventDefault(); const msg = reply.trim(); if (!msg) return; doAction(async () => { await api.replySupportConversation(detail.id, msg); setReply('') }) }}>
                  <input className="input" value={reply} onChange={e => setReply(e.target.value)} placeholder="Write a helpful reply to the customer…" disabled={loading} />
                  <button className="btn" type="submit" disabled={loading || !reply.trim()}>{loading ? 'Sending…' : 'Send reply'}</button>
                </form>
              </div>
            </>
          )}
        </main>
      </div>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(true)

  useEffect(() => {
    (async () => {
      try {
        const data = await api.me()
        setUser(data.user)
        if (data.csrf_token) localStorage.setItem('csrf_token', data.csrf_token)
      } catch { setUser(null) } finally { setChecking(false) }
    })()
  }, [])

  async function handleLogout() { try { await api.logout() } catch {} setUser(null) }

  if (checking) return <div className="login-page"><div className="login-card" style={{maxWidth:420, width:'100%', textAlign:'center'}}><div className="brand-mark" style={{margin:'0 auto 14px'}}>✦</div><div className="muted">Loading your workspace…</div></div></div>
  if (!user) return <Login onLoggedIn={setUser} />
  if (user.role === 'customer') return <ChatView user={user} onLogout={handleLogout} />
  return <SupportDashboard user={user} onLogout={handleLogout} />
}
