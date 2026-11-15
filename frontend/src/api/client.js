const jsonHeaders = () => {
  const headers = { 'Content-Type': 'application/json' }
  const csrf = localStorage.getItem('csrf_token')
  if (csrf) headers['X-CSRF-Token'] = csrf
  return headers
}

async function request(path, options = {}) {
  const res = await fetch(path, {
    credentials: 'include',
    ...options,
    headers: { ...(options.headers || {}) },
  })
  const text = await res.text()
  let data = null
  try { data = text ? JSON.parse(text) : null } catch { data = text }
  if (!res.ok) {
    const message = (data && (data.detail || data.message)) || `Request failed (${res.status})`
    const err = new Error(typeof message === 'string' ? message : JSON.stringify(message))
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

export async function login(email, password) {
  const data = await request('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (data?.csrf_token) localStorage.setItem('csrf_token', data.csrf_token)
  return data
}

export async function logout() {
  try {
    await request('/auth/logout', { method: 'POST', headers: jsonHeaders() })
  } finally {
    localStorage.removeItem('csrf_token')
  }
}

export async function me() {
  return request('/auth/me')
}

export async function listConversations() {
  return request('/conversations')
}

export async function getConversation(id) {
  return request(`/conversations/${id}`)
}

export async function createConversation(title) {
  return request('/conversations', { method: 'POST', headers: jsonHeaders(), body: JSON.stringify({ title }) })
}

export async function sendChat(message, conversationId) {
  return request('/chat', {
    method: 'POST',
    headers: jsonHeaders(),
    body: JSON.stringify({ message, conversation_id: conversationId || null }),
  })
}