import React, { useEffect, useRef, useState } from 'react'
import * as api from './api/client'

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

  return (
    <div className="login card">
      <h2>AI E-commerce Support</h2>
      <p className="muted">Sign in to continue.</p>
      {error && <div className="error">{error}</div>}
      <form onSubmit={submit}>
        <div className="field"><label>Email</label><input value={email} onChange={e=>setEmail(e.target.value)} /></div>
        <div className="field"><label>Password</label><input type="password" value={password} onChange={e=>setPassword(e.target.value)} /></div>
        <button className="btn" disabled={loading} type="submit">{loading ? 'Signing in...' : 'Sign in'}</button>
      </form>
      <div className="muted" style={{marginTop:12}}>
        <div>Customer: customer@example.com / CustomerPass123!</div>
        <div>Agent: agent@example.com / AgentPass123!</div>
        <div>Admin: admin@example.com / AdminPass123!</div>
      </div>
    </div>
  )
}

function Citations({ citations }) {
  if (!citations || citations.length === 0) return null
  return (
    <div className="citations">
      <strong>Sources</strong>
      <ul>
        {citations.map((c, i) => (
          <li key={c.chunk_id || i}>
            {c.title || 'Untitled'} {c.source_type ? <span className="pill">{c.source_type}</span> : null}
            {typeof c.score === 'number' ? <span className="muted"> (score {c.score.toFixed(3)})</span> : null}
          </li>
        ))}
      </ul>
    </div>
  )
}

function MemoryPanel() {
  const [items, setItems] = React.useState([])
  const [err, setErr] = React.useState('')
  async function load(){ try{ const d = await api.listMyMemories(); setItems(d.items||[]) } catch(e){ setErr(e.message) } }
  React.useEffect(()=>{ load() },[])
  async function del(id){ try{ await api.deleteMyMemory(id); await load() } catch(e){ setErr(e.message) } }
  return <div style={{marginTop:12}}><h4 style={{margin:'8px 0'}}>My saved memory</h4>{err && <div className="error">{err}</div>}<ul className="list">{items.map(m => <li key={m.id}><div><span className="pill">{m.memory_type}</span> {m.memory_key}</div><div className="muted">{m.content}</div><button className="btn secondary" style={{marginTop:6}} onClick={()=>del(m.id)}>Delete</button></li>)}{items.length===0 && <li className="muted">No saved memories</li>}</ul></div>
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

  async function loadConversations(selectId=null) {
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

  async function send(e) {
    e.preventDefault()
    const text = input.trim()
    if (!text || loading) return
    setError(''); setLoading(true)
    setMessages(m => [...m, { id: `tmp-${Date.now()}`, role: 'customer', content: text, citations: [] }])
    setInput('')
    try {
      const res = await api.sendChat(text, activeId)
      const convId = res.conversation?.id
      if (convId && convId !== activeId) setActiveId(convId)
      if (convId) await loadConversation(convId)
      await loadConversations(convId)
    } catch (err) { setError(err.message || 'Failed to send message') }
    finally { setLoading(false) }
  }

  return (
    <div className="app">
      <div className="header card">
        <div><strong>Customer Support Chat</strong><div className="muted">Signed in as {user?.email} ({user?.role})</div></div>
        <div style={{display:'flex', gap:8}}>
          <button className="btn secondary" onClick={()=>{setActiveId(null); setMessages([])}}>New chat</button>
          <button className="btn secondary" onClick={onLogout}>Logout</button>
        </div>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="row">
        <div className="sidebar card">
          <h3 style={{marginTop:0}}>Conversations</h3>
          {loadingConvs && <div className="muted">Loading...</div>}
          <ul className="list">
            {conversations.map(c => (
              <li key={c.id} className={c.id === activeId ? 'active' : ''} onClick={() => setActiveId(c.id)}>
                <div>{c.title || 'Conversation'}</div>
                <div className="muted">{c.status} · {c.control_mode || 'ai'} · {c.id.slice(0,8)}</div>
              </li>
            ))}
            {!loadingConvs && conversations.length === 0 && <li className="muted">No conversations yet</li>}
          </ul>
          <MemoryPanel />
        </div>
        <div className="col card">
          <h3 style={{marginTop:0}}>{activeId ? 'Chat' : 'New chat'}</h3>
          <div className="messages">
            {messages.map(m => (
              <div key={m.id} className={`msg ${m.role === 'customer' ? 'user' : 'assistant'}`}>
                <div className="role">{m.role}</div>
                <div style={{whiteSpace:'pre-wrap'}}>{m.content}</div>
                {m.role === 'assistant' && <Citations citations={m.citations || []} />}
              </div>
            ))}
            {loading && <div className="msg assistant"><div className="role">assistant</div><div className="muted">Thinking...</div></div>}
            <div ref={bottomRef} />
          </div>
          <form className="composer" onSubmit={send}>
            <input value={input} onChange={e=>setInput(e.target.value)} placeholder="Ask a support question..." disabled={loading} />
            <button className="btn" type="submit" disabled={loading || !input.trim()}>{loading ? 'Sending...' : 'Send'}</button>
          </form>
          <div className="muted" style={{marginTop:8}}>Answers are grounded in approved knowledge sources when available. If a human agent takes over, AI pauses automatically.</div>
        </div>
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

  return (
    <div className="app">
      <div className="header card">
        <div><strong>Support Dashboard</strong><div className="muted">Signed in as {user?.email} ({user?.role})</div></div>
        <div style={{display:'flex', gap:8}}><button className="btn secondary" onClick={loadQueue}>Refresh</button><button className="btn secondary" onClick={onLogout}>Logout</button></div>
      </div>
      {error && <div className="error">{error}</div>}
      <div className="row">
        <div className="sidebar card">
          <h3 style={{marginTop:0}}>Escalations / Queue</h3>
          <ul className="list">
            {items.map(c => (
              <li key={c.id} className={c.id === active ? 'active' : ''} onClick={()=>setActive(c.id)}>
                <div>{c.title || 'Conversation'} <span className="pill">{c.control_mode}</span></div>
                <div className="muted">{c.status} · {c.id.slice(0,8)} {c.assigned_agent_id ? '· claimed' : ''}</div>
              </li>
            ))}
            {items.length === 0 && <li className="muted">No escalated conversations</li>}
          </ul>
        </div>
        <div className="col card">
          {!detail ? <div className="muted">Select a conversation.</div> : (
            <>
              <div style={{display:'flex', justifyContent:'space-between', gap:8, alignItems:'center'}}>
                <div><h3 style={{margin:0}}>Conversation {detail.id.slice(0,8)}</h3><div className="muted">status={detail.status} control={detail.control_mode} assigned={detail.assigned_agent_id || 'none'}</div></div>
                <div style={{display:'flex', gap:8, flexWrap:'wrap'}}>
                  <button className="btn secondary" disabled={loading} onClick={()=>doAction(()=>api.claimSupportConversation(detail.id))}>Claim</button>
                  <button className="btn secondary" disabled={loading} onClick={()=>doAction(()=>api.resolveSupportConversation(detail.id,{resolution_note:'Resolved by support', return_to_ai:false}))}>Resolve</button>
                  <button className="btn secondary" disabled={loading} onClick={()=>doAction(()=>api.resolveSupportConversation(detail.id,{resolution_note:'Returned to AI', return_to_ai:true}))}>Return to AI</button>
                </div>
              </div>
              <div className="messages" style={{marginTop:12}}>
                {(detail.messages||[]).map(m => (
                  <div key={m.id} className={`msg ${m.role === 'customer' ? 'user' : 'assistant'}`}>
                    <div className="role">{m.role}</div>
                    <div style={{whiteSpace:'pre-wrap'}}>{m.content}</div>
                  </div>
                ))}
              </div>
              <form className="composer" onSubmit={(e)=>{e.preventDefault(); const msg=reply.trim(); if(!msg) return; doAction(async ()=>{ await api.replySupportConversation(detail.id,msg); setReply('') })}}>
                <input value={reply} onChange={e=>setReply(e.target.value)} placeholder="Reply as human agent..." disabled={loading} />
                <button className="btn" type="submit" disabled={loading || !reply.trim()}>Send reply</button>
              </form>
            </>
          )}
        </div>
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

  if (checking) return <div className="app"><div className="card">Loading...</div></div>
  if (!user) return <Login onLoggedIn={setUser} />
  if (user.role === 'customer') return <ChatView user={user} onLogout={handleLogout} />
  return <SupportDashboard user={user} onLogout={handleLogout} />
}
