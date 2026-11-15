import React, { useEffect, useMemo, useRef, useState } from 'react'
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
      <h2>Customer Support Chat</h2>
      <p className="muted">Sign in to ask policy and support questions.</p>
      {error && <div className="error">{error}</div>}
      <form onSubmit={submit}>
        <div className="field"><label>Email</label><input value={email} onChange={e=>setEmail(e.target.value)} /></div>
        <div className="field"><label>Password</label><input type="password" value={password} onChange={e=>setPassword(e.target.value)} /></div>
        <button className="btn" disabled={loading} type="submit">{loading ? 'Signing in...' : 'Sign in'}</button>
      </form>
      <p className="muted" style={{marginTop:12}}>Demo: customer@example.com / CustomerPass123!</p>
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
    try {
      const data = await api.getConversation(id)
      setMessages(data.messages || [])
    } catch (e) { setError(e.message) }
  }

  useEffect(() => { loadConversations() }, [])
  useEffect(() => { if (activeId) loadConversation(activeId) }, [activeId])
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  async function send(e) {
    e.preventDefault()
    const text = input.trim()
    if (!text || loading) return
    setError(''); setLoading(true)
    const optimistic = { id: `tmp-${Date.now()}`, role: 'customer', content: text, citations: [] }
    setMessages(m => [...m, optimistic])
    setInput('')
    try {
      const res = await api.sendChat(text, activeId)
      const convId = res.conversation?.id
      if (convId && convId !== activeId) setActiveId(convId)
      // reload authoritative conversation/messages and list
      if (convId) await loadConversation(convId)
      await loadConversations(convId)
    } catch (err) {
      setError(err.message || 'Failed to send message')
      // remove optimistic on error? keep but show error
    } finally { setLoading(false) }
  }

  async function newChat() {
    setActiveId(null)
    setMessages([])
    setError('')
  }

  return (
    <div className="app">
      <div className="header card">
        <div>
          <strong>AI E-commerce Support</strong>
          <div className="muted">Signed in as {user?.email} ({user?.role})</div>
        </div>
        <div style={{display:'flex', gap:8}}>
          <button className="btn secondary" onClick={newChat}>New chat</button>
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
                <div className="muted">{c.status} · {c.id.slice(0,8)}</div>
              </li>
            ))}
            {!loadingConvs && conversations.length === 0 && <li className="muted">No conversations yet</li>}
          </ul>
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
          <div className="muted" style={{marginTop:8}}>Answers are grounded in approved knowledge sources when available. If evidence is missing, the assistant will say so.</div>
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
      } catch {
        setUser(null)
      } finally { setChecking(false) }
    })()
  }, [])

  async function handleLogout() {
    try { await api.logout() } catch {}
    setUser(null)
  }

  if (checking) return <div className="app"><div className="card">Loading...</div></div>
  if (!user) return <Login onLoggedIn={setUser} />
  if (user.role !== 'customer') return (
    <div className="app card">
      <h3>Customer chat only</h3>
      <p>This basic M3 chat UI is for customer accounts. Signed in as {user.email} ({user.role}).</p>
      <button className="btn secondary" onClick={handleLogout}>Logout</button>
    </div>
  )
  return <ChatView user={user} onLogout={handleLogout} />
}