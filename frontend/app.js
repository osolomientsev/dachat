console.log('[DAChat] app.js v2 loaded');

/* ================================================================
   STATE
================================================================ */
const S = {
  user: null,
  room: null,         // current room object
  isDM: false,        // current chat is a DM
  dmUserId: null,     // DM partner user ID
  dmRoomId: null,     // personal room ID for current DM
  view: 'empty',
  myRooms: [],
  friends: [],
  friendReqs: [],
  outgoingReqs: [],
  ignoredUsers: [],
  messages: [],
  members: {},        // uid -> {username, status, role}
  presence: {},       // uid -> status (from WS)
  typing: {},         // uid -> username (who's typing)
  typingTimers: {},   // uid -> timeout id
  newRoomIds: new Set(), // room IDs added via invite, not yet visited
  unread: {},         // roomId -> count
  dmUnread: {},       // uid -> count
  replyTo: null,
  pendingFiles: [],
  oldestMsgId: null,
  hasMore: true,
  ws: null,
  afkTimer: null,
  lastActivity: Date.now(),
  ctxMessageId: null,
  ctxRoomId: null,
};

/* ================================================================
   UTILITIES
================================================================ */
function escapeHtml(s) {
  if (s == null) return '';
  const d = document.createElement('div');
  d.textContent = String(s);
  return d.innerHTML;
}

function formatTime(dateStr) {
  const d = new Date(dateStr);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatDate(dateStr) {
  const d = new Date(dateStr);
  const now = new Date();
  const diff = now - d;
  if (diff < 86400000 && d.getDate() === now.getDate()) return 'Today';
  if (diff < 172800000) return 'Yesterday';
  return d.toLocaleDateString([], { month: 'short', day: 'numeric', year: diff > 31536000000 ? 'numeric' : undefined });
}

function formatDateTime(dateStr) {
  return new Date(dateStr).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

const AVATAR_COLORS = ['#5865f2','#e91e8c','#f04747','#faa61a','#43b581','#1abc9c','#3498db','#9b59b6','#e67e22','#2ecc71'];

function avatarColor(username) {
  let h = 0;
  for (let i = 0; i < username.length; i++) h = username.charCodeAt(i) + ((h << 5) - h);
  return AVATAR_COLORS[Math.abs(h) % AVATAR_COLORS.length];
}

function avatarLetter(username) {
  return username ? username[0].toUpperCase() : '?';
}

function avatarHtml(username, cls = '') {
  return `<div class="avatar ${cls}" style="background:${avatarColor(username)}">${escapeHtml(avatarLetter(username))}</div>`;
}

function presenceStatus(uid) {
  return S.presence[uid] || 'offline';
}

function presenceDot(status) {
  return `<span class="presence-dot ${status}"></span>`;
}

function presenceLabel(status) {
  return status === 'online' ? 'Online' : status === 'afk' ? 'Away' : 'Offline';
}

function el(id) { return document.getElementById(id); }

function show(id) { const e = el(id); if (e) e.style.display = ''; }
function hide(id) { const e = el(id); if (e) e.style.display = 'none'; }
function showEl(e, d = '') { if (e) e.style.display = d; }
function hideEl(e) { if (e) e.style.display = 'none'; }

/* ================================================================
   PRESENCE HELPERS
================================================================ */
function updateNavPresenceDot(status) {
  const dot = el('nav-presence-dot');
  if (dot) dot.className = `presence-dot ${status}`;
}

/* ================================================================
   BROWSER NOTIFICATIONS
================================================================ */
function requestNotificationPermission() {
  if ('Notification' in window && Notification.permission === 'default') {
    Notification.requestPermission();
  }
}

function showBrowserNotification(title, body) {
  if ('Notification' in window && Notification.permission === 'granted') {
    new Notification(title, { body: body || '' });
  }
}

/* ================================================================
   TOAST
================================================================ */
function toast(msg, type = '') {
  const t = document.createElement('div');
  t.className = 'toast' + (type ? ' ' + type : '');
  t.textContent = msg;
  el('toast-container').appendChild(t);
  setTimeout(() => t.remove(), 3500);
}

/* ================================================================
   API
================================================================ */
async function api(path, opts = {}) {
  const isFormData = opts.body instanceof FormData;
  const headers = {};
  if (!isFormData && opts.body) headers['Content-Type'] = 'application/json';
  Object.assign(headers, opts.headers || {});

  const res = await fetch(path, {
    credentials: 'include',
    headers,
    ...opts,
  });

  if (res.status === 204) return null;

  const data = await res.json().catch(() => null);

  if (!res.ok) {
    let msg;
    if (typeof data?.detail === 'string') {
      msg = data.detail;
    } else if (Array.isArray(data?.detail) && data.detail.length > 0) {
      msg = data.detail.map(e => e.msg).join('; ');
    } else {
      msg = data?.error || `Request failed (${res.status})`;
    }
    throw new Error(msg);
  }

  return data;
}

/* ================================================================
   INIT
================================================================ */
document.addEventListener('DOMContentLoaded', async () => {
  console.log('[DAChat] DOMContentLoaded fired');

  // Auth listeners must be set up before any early returns
  setupAuthListeners();

  // Check for reset password token
  const params = new URLSearchParams(location.search);
  if (params.get('token')) {
    showAuthScreen('screen-reset');
    el('screen-reset').dataset.token = params.get('token');
    return;
  }

  try {
    const user = await api('/api/auth/me');
    S.user = user;
    showApp();
  } catch {
    showAuthScreen('screen-login');
  }
});

/* ================================================================
   AUTH
================================================================ */
function showAuthScreen(id) {
  hide('app-view');
  show('auth-view');
  ['screen-login','screen-register','screen-forgot','screen-reset'].forEach(s => hide(s));
  show(id);
}

function setupAuthListeners() {
  el('goto-register').onclick = () => showAuthScreen('screen-register');
  el('goto-login').onclick = () => showAuthScreen('screen-login');
  el('goto-forgot').onclick = () => showAuthScreen('screen-forgot');
  el('goto-login2').onclick = () => showAuthScreen('screen-login');

  // Login
  el('login-btn').onclick = doLogin;
  el('login-password').onkeydown = e => { if (e.key === 'Enter') doLogin(); };

  // Register
  el('register-btn').onclick = doRegister;

  // Forgot
  el('forgot-btn').onclick = doForgot;
  el('dev-mailbox-btn').onclick = openMailbox;

  // Mailbox modal close (accessible before showApp)
  el('modal-mailbox').querySelector('[data-close]').onclick = () => {
    el('modal-mailbox').style.display = 'none';
    el('modal-overlay').style.display = 'none';
  };

  // Reset
  el('reset-btn').onclick = doReset;
}

async function doLogin() {
  console.log('[DAChat] Sign in clicked');
  const email = el('login-email').value.trim();
  const password = el('login-password').value;
  const errEl = el('login-error');
  errEl.style.display = 'none';

  if (!email || !password) { errEl.textContent = 'Email and password are required'; errEl.style.display = ''; return; }

  el('login-btn').disabled = true;
  try {
    S.user = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
    showApp();
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  } finally {
    el('login-btn').disabled = false;
  }
}

async function doRegister() {
  const email = el('reg-email').value.trim();
  const username = el('reg-username').value.trim();
  const password = el('reg-password').value;
  const confirm_password = el('reg-confirm').value;
  const errEl = el('register-error');
  errEl.style.display = 'none';

  if (!email || !username || !password) { errEl.textContent = 'All fields are required'; errEl.style.display = ''; return; }
  if (password !== confirm_password) { errEl.textContent = 'Passwords do not match'; errEl.style.display = ''; return; }

  el('register-btn').disabled = true;
  try {
    S.user = await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, username, password, confirm_password }) });
    showApp();
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  } finally {
    el('register-btn').disabled = false;
  }
}

async function doForgot() {
  const email = el('forgot-email').value.trim();
  const errEl = el('forgot-error');
  const sucEl = el('forgot-success');
  errEl.style.display = 'none';
  sucEl.style.display = 'none';

  if (!email) { errEl.textContent = 'Email is required'; errEl.style.display = ''; return; }

  try {
    await api('/api/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email }) });
    sucEl.textContent = 'Check your mailbox (or Dev Mailbox below).';
    sucEl.style.display = '';
    el('dev-mailbox-btn').style.display = '';
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

async function openMailbox() {
  const listEl = el('mailbox-list');
  listEl.innerHTML = '<p style="color:var(--text-muted)">Loading…</p>';
  el('modal-mailbox').style.display = '';
  el('modal-overlay').style.display = '';

  try {
    const emails = await api('/api/dev/mailbox');
    if (!emails || emails.length === 0) {
      listEl.innerHTML = '<p style="color:var(--text-muted)">No emails yet.</p>';
      return;
    }
    listEl.innerHTML = emails.slice().reverse().map(m => `
      <div style="border:1px solid var(--border);border-radius:var(--radius);padding:12px;margin-bottom:10px">
        <div style="font-size:12px;color:var(--text-muted);margin-bottom:4px">${escapeHtml(m.sent_at)}</div>
        <div><strong>To:</strong> ${escapeHtml(m.to)}</div>
        <div><strong>Subject:</strong> ${escapeHtml(m.subject)}</div>
        <div style="margin-top:8px"><a href="${escapeHtml(m.reset_link)}" target="_blank" style="color:var(--primary)">🔗 Open reset link</a></div>
      </div>
    `).join('');
  } catch (e) {
    listEl.innerHTML = `<p style="color:var(--danger)">${escapeHtml(e.message)}</p>`;
  }
}

async function doReset() {
  const token = el('screen-reset').dataset.token;
  const new_password = el('reset-password').value;
  const confirm = el('reset-confirm').value;
  const errEl = el('reset-error');
  const sucEl = el('reset-success');
  errEl.style.display = 'none'; sucEl.style.display = 'none';

  if (!new_password) { errEl.textContent = 'Password is required'; errEl.style.display = ''; return; }
  if (new_password !== confirm) { errEl.textContent = 'Passwords do not match'; errEl.style.display = ''; return; }

  try {
    await api('/api/auth/reset-password', { method: 'POST', body: JSON.stringify({ token, new_password }) });
    sucEl.textContent = 'Password changed! You can now sign in.';
    sucEl.style.display = '';
    setTimeout(() => { history.replaceState({}, '', '/'); showAuthScreen('screen-login'); }, 2000);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

/* ================================================================
   APP INIT
================================================================ */
async function showApp() {
  hide('auth-view');
  show('app-view');

  el('nav-username').textContent = S.user.username;
  updateNavPresenceDot('online');

  setupNavListeners();
  setupSidebarListeners();
  setupInputListeners();
  setupModalListeners();
  setupCtxMenu();

  await Promise.all([loadMyRooms(), loadFriends(), loadUnread(), loadFriendReqs(), loadIgnoredUsers()]);

  renderSidebar();
  switchView('empty');
  requestNotificationPermission();
  connectGlobalWS();
}

async function loadMyRooms() {
  try {
    S.myRooms = await api('/api/rooms/my') || [];
  } catch { S.myRooms = []; }
}

async function loadFriends() {
  try {
    S.friends = await api('/api/friends') || [];
    S.friends.forEach(f => { if (f.status) S.presence[f.user_id] = f.status; });
  } catch { S.friends = []; }
}

async function loadUnread() {
  try {
    const data = await api('/api/rooms/unread') || [];
    S.unread = {};
    S.dmUnread = {};
    data.forEach(r => {
      if (r.user_id) {
        S.dmUnread[r.user_id] = r.count;
      } else {
        S.unread[r.room_id] = r.count;
      }
    });
  } catch {}
}

async function loadFriendReqs() {
  try {
    S.friendReqs = await api('/api/friends/requests?direction=incoming') || [];
    updateFriendReqBadge();
  } catch { S.friendReqs = []; }
}

async function loadOutgoingReqs() {
  try {
    S.outgoingReqs = await api('/api/friends/requests?direction=outgoing') || [];
  } catch { S.outgoingReqs = []; }
}

async function loadIgnoredUsers() {
  try {
    S.ignoredUsers = await api('/api/users/banned') || [];
  } catch { S.ignoredUsers = []; }
}

function updateMyRoomsBadge() {
  const badge = el('my-rooms-badge');
  if (!badge) return;
  const count = S.newRoomIds.size;
  if (count > 0) {
    badge.textContent = count;
    badge.style.display = '';
  } else {
    badge.style.display = 'none';
  }
}

function updateFriendReqBadge() {
  const badge = el('friend-req-badge');
  const count = S.friendReqs.length;
  if (count > 0) {
    badge.textContent = count;
    badge.style.display = '';
  } else {
    badge.style.display = 'none';
  }
}

/* ================================================================
   NAVIGATION
================================================================ */
function setupNavListeners() {
  document.querySelectorAll('.nav-link').forEach(link => {
    link.onclick = e => {
      e.preventDefault();
      const v = link.dataset.view;
      switchView(v);
    };
  });

  el('sign-out-btn').onclick = async () => {
    try { await api('/api/auth/logout', { method: 'POST' }); } catch {}
    S.user = null;
    disconnectWS();
    disconnectGlobalWS();
    showAuthScreen('screen-login');
  };
}

function switchView(name) {
  // Close WS if leaving chat
  if (name !== 'chat' && S.view === 'chat') {
    // Keep WS if just switching nav views and coming back
  }

  S.view = name;

  const views = ['empty','chat','public-rooms','my-rooms','contacts','sessions','profile'];
  views.forEach(v => {
    const el_ = el(`view-${v}`);
    if (el_) el_.style.display = v === name ? 'flex' : 'none';
  });

  // Update nav active state
  document.querySelectorAll('.nav-link').forEach(l => {
    l.classList.toggle('active', l.dataset.view === name);
  });

  // Members panel + accordion: only for room chat (not DM)
  const mp = el('members-panel');
  const rcp = el('rooms-contacts-panel');
  if (name === 'chat' && !S.isDM) {
    mp.style.display = '';
    rcp.classList.add('compacted');
  } else {
    mp.style.display = 'none';
    rcp.classList.remove('compacted');
  }

  // Load content for views
  if (name === 'public-rooms') { initPubRoomsSearch(); loadPublicRooms(); }
  else if (name === 'my-rooms') renderMyRooms();
  else if (name === 'contacts') renderContactsView();
  else if (name === 'profile') renderProfileView();
}

/* ================================================================
   SIDEBAR
================================================================ */
function setupSidebarListeners() {
  el('create-room-btn').onclick = () => openModal('create-room');
  el('sidebar-friend-req-btn').onclick = () => openFriendReqsModal();

  el('sidebar-search-input').oninput = e => {
    const q = e.target.value.toLowerCase();
    filterSidebar(q);
  };

  // Accordion toggle for sections when in compacted mode
  document.querySelectorAll('#rooms-contacts-panel .sidebar-section-hdr').forEach(hdr => {
    hdr.addEventListener('click', e => {
      const panel = el('rooms-contacts-panel');
      if (!panel.classList.contains('compacted')) return;
      if (e.target.closest('.sidebar-btn')) return;
      hdr.closest('.sidebar-section').classList.toggle('expanded');
    });
  });
}

function renderSidebar() {
  const pubList = el('sb-public-rooms');
  const privList = el('sb-private-rooms');
  const contList = el('sb-contacts');
  const ignList = el('sb-ignored');

  const search = el('sidebar-search-input').value.toLowerCase();

  // Rooms
  const pubRooms = S.myRooms.filter(r => r.visibility === 'public' && (!search || r.name.toLowerCase().includes(search)));
  const privRooms = S.myRooms.filter(r => r.visibility === 'private' && (!search || r.name.toLowerCase().includes(search)));

  pubList.innerHTML = pubRooms.map(r => roomSidebarItem(r)).join('') || '<li class="empty-list">No public rooms</li>';
  privList.innerHTML = privRooms.map(r => roomSidebarItem(r)).join('') || '<li class="empty-list">None</li>';

  // Contacts (friends)
  const visibleFriends = S.friends.filter(f => !search || f.username.toLowerCase().includes(search));
  contList.innerHTML = visibleFriends.map(f => friendSidebarItem(f)).join('') || '<li class="empty-list">No contacts</li>';

  // Ignored users
  if (ignList) {
    const visibleIgnored = (S.ignoredUsers || []).filter(u => !search || u.username.toLowerCase().includes(search));
    ignList.innerHTML = visibleIgnored.map(u => `
      <li class="sidebar-item sidebar-item-ignored" data-uid="${u.id}">
        <span class="sidebar-item-name">${escapeHtml(u.username)}</span>
        <button class="btn btn-sm" onclick="event.stopPropagation();unignoreUser(${u.id})">Unignore</button>
      </li>`).join('') || '<li class="empty-list">Nobody ignored</li>';
  }

  // Re-attach click handlers
  pubList.querySelectorAll('.sidebar-item[data-room-id]').forEach(el_ => {
    el_.onclick = () => openRoom(parseInt(el_.dataset.roomId));
  });
  privList.querySelectorAll('.sidebar-item[data-room-id]').forEach(el_ => {
    el_.onclick = () => openRoom(parseInt(el_.dataset.roomId));
  });
  contList.querySelectorAll('.sidebar-item[data-uid]').forEach(el_ => {
    el_.onclick = () => openDM(parseInt(el_.dataset.uid), el_.dataset.username);
  });

  updateTabTitle();
}

function filterSidebar(q) {
  renderSidebar();
}

async function unignoreUser(userId) {
  try {
    await api(`/api/users/${userId}/ban`, { method: 'DELETE' });
    toast('User unignored');
    await loadIgnoredUsers();
    renderSidebar();
  } catch (e) {
    toast(e.message, 'error');
  }
}

function roomSidebarItem(r) {
  const unread = S.unread[r.id] || 0;
  const isNew = S.newRoomIds.has(r.id);
  const icon = r.visibility === 'public' ? '#' : '🔒';
  const isActive = S.room && S.room.id === r.id && !S.isDM;
  return `<li class="sidebar-item${isActive ? ' active' : ''}" data-room-id="${r.id}">
    <span class="sidebar-item-icon">${icon}</span>
    <span class="sidebar-item-name">${escapeHtml(r.name)}</span>
    ${isNew ? `<span class="unread-badge">new</span>` : unread > 0 ? `<span class="unread-badge">${unread > 99 ? '99+' : unread}</span>` : ''}
  </li>`;
}

function friendSidebarItem(f) {
  const status = S.presence[f.user_id] || f.status || 'offline';
  const unread = S.dmUnread[f.user_id] || 0;
  const isActive = S.isDM && S.dmUserId === f.user_id;
  const roomAttr = f.dm_room_id ? ` data-room-id="${f.dm_room_id}"` : '';
  return `<li class="sidebar-item${isActive ? ' active' : ''}" data-uid="${f.user_id}" data-username="${escapeHtml(f.username)}"${roomAttr}>
    ${presenceDot(status)}
    <span class="sidebar-item-name">${escapeHtml(f.username)}</span>
    ${unread > 0 ? `<span class="unread-badge">${unread}</span>` : ''}
  </li>`;
}

function renderUnreadBadge(roomId, count) {
  const item = document.querySelector(`[data-room-id="${roomId}"]`);
  if (!item) return;
  let badge = item.querySelector('.unread-badge');
  if (count > 0) {
    if (!badge) {
      badge = document.createElement('span');
      badge.className = 'unread-badge';
      item.appendChild(badge);
    }
    badge.textContent = count > 99 ? '99+' : String(count);
  } else if (badge) {
    badge.remove();
  }
}

/* ================================================================
   OPEN ROOM
================================================================ */
async function openRoom(roomId) {
  // Disconnect from previous WS
  disconnectWS();
  S.isDM = false;
  S.dmUserId = null;

  try {
    const room = await api(`/api/rooms/${roomId}`);
    S.room = room;
    S.messages = [];
    S.members = {};
    S.removedMembers = new Set();
    S.presence = {};
    S.typing = {};
    S.oldestMsgId = null;
    S.hasMore = true;
    S.replyTo = null;
    S.pendingFiles = [];
    renderAttachPreviews();

    if (S.newRoomIds.has(roomId)) {
      S.newRoomIds.delete(roomId);
      updateMyRoomsBadge();
    }

    switchView('chat');

    // Header
    el('chat-room-name').textContent = room.name;
    el('chat-room-desc').textContent = room.description || '';
    el('chat-room-icon').textContent = room.visibility === 'public' ? '#' : room.visibility === 'private' ? '🔒' : '👤';

    // Right panel
    el('rp-room-name').textContent = room.name;
    el('rp-visibility').textContent = room.visibility === 'public' ? '🌐 Public' : '🔒 Private';

    const isOwner = room.owner_id === S.user.id;
    const isAdmin = room.is_admin || isOwner;
    el('invite-btn').style.display = (isAdmin && room.visibility === 'private') ? '' : 'none';
    el('manage-room-btn').style.display = isAdmin ? '' : 'none';
    el('leave-room-btn').style.display = isOwner ? 'none' : '';

    el('invite-btn').onclick = () => openManageRoomModal('mr-invites');
    el('manage-room-btn').onclick = () => openManageRoomModal('mr-members');
    el('leave-room-btn').onclick = () => leaveRoom(roomId);

    // Load messages and members in parallel
    const [msgs, members] = await Promise.all([
      api(`/api/messages/${roomId}?limit=50`),
      api(`/api/rooms/${roomId}/members`),
    ]);

    S.messages = msgs || [];
    if (S.messages.length > 0) S.oldestMsgId = S.messages[0].id;
    S.hasMore = S.messages.length >= 50;

    // Build members map
    (members || []).forEach(m => {
      S.members[m.id] = { username: m.username, role: m.role, status: 'offline' };
    });
    el('chat-member-count').textContent = `${members.length} member${members.length !== 1 ? 's' : ''}`;

    renderMessages(true);
    renderMembers();

    // Mark as read
    if (S.messages.length > 0) {
      const lastId = S.messages[S.messages.length - 1].id;
      api(`/api/rooms/${roomId}/read`, { method: 'POST', body: JSON.stringify({ message_id: lastId }) }).catch(() => {});
      delete S.unread[roomId];
      renderSidebar();
    }

    // Connect WebSocket
    connectWS(roomId);

    // Clear reply
    hideEl(el('reply-bar'));
    S.replyTo = null;

    el('message-input').focus();

  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   OPEN DM
================================================================ */
async function openDM(userId, username) {
  disconnectWS();
  S.isDM = true;
  S.dmUserId = userId;
  S.dmRoomId = null;
  S.room = null;
  S.messages = [];
  S.replyTo = null;
  S.pendingFiles = [];
  S.oldestMsgId = null;
  S.hasMore = true;
  renderAttachPreviews();

  switchView('chat');

  el('chat-room-name').textContent = username;
  el('chat-room-desc').textContent = 'Direct message';
  el('chat-room-icon').textContent = '👤';
  el('chat-member-count').textContent = '';

  hideEl(el('reply-bar'));

  try {
    const [msgs, roomInfo] = await Promise.all([
      api(`/api/personal/${userId}/messages?limit=50`),
      api(`/api/personal/${userId}/info`).catch(() => null),
    ]);
    S.messages = msgs || [];
    if (S.messages.length > 0) S.oldestMsgId = S.messages[0].id;
    S.hasMore = S.messages.length >= 50;
    if (roomInfo) {
      S.dmRoomId = roomInfo.room_id;
      connectWS(S.dmRoomId);
      api(`/api/rooms/${roomInfo.room_id}/read`, { method: 'POST', body: JSON.stringify({}) }).catch(() => {});
      delete S.unread[roomInfo.room_id];
    }
    renderMessages(true);
    delete S.dmUnread[userId];
    renderSidebar();
    el('message-input').focus();
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   MESSAGES RENDERING
================================================================ */
function renderMessages(scrollBottom = false) {
  const list = el('messages-list');
  if (S.messages.length === 0) {
    list.innerHTML = '<div class="empty-list">No messages yet. Say hello!</div>';
    el('load-more-wrap').style.display = 'none';
    return;
  }

  el('load-more-wrap').style.display = S.hasMore ? '' : 'none';

  let html = '';
  let prevMsg = null;
  let prevDate = null;

  for (let i = 0; i < S.messages.length; i++) {
    const msg = S.messages[i];
    const msgDate = formatDate(msg.created_at);

    if (msgDate !== prevDate) {
      html += `<div class="msg-date-divider">${escapeHtml(msgDate)}</div>`;
      prevDate = msgDate;
      prevMsg = null;
    }

    html += renderMessageHtml(msg, prevMsg);
    prevMsg = msg;
  }

  list.innerHTML = html;

  attachMsgActions();

  if (scrollBottom) scrollToBottom();
}

function isDeletedUser(msg) {
  return !msg.username || msg.username.startsWith('deleted_');
}

function renderMessageHtml(msg, prevMsg) {
  const isContinuation = prevMsg &&
    prevMsg.user_id === msg.user_id &&
    !prevMsg.is_deleted &&
    (new Date(msg.created_at) - new Date(prevMsg.created_at)) < 300000;

  const deletedUser = isDeletedUser(msg);
  const displayName = deletedUser ? 'Deleted User' : (msg.username || 'Unknown');
  const username = deletedUser
    ? `<span style="color:var(--color-text-muted);font-style:italic">Deleted User</span>`
    : escapeHtml(displayName);
  const isOwn = msg.user_id === S.user.id && !deletedUser;

  let replyHtml = '';
  if (msg.reply_to && msg.reply_to.id) {
    replyHtml = `<div class="msg-reply-ref" data-reply-id="${msg.reply_to.id}">
      <span class="msg-reply-username">${escapeHtml(msg.reply_to.username || 'Unknown')}</span>
      <span class="msg-reply-content">${escapeHtml(msg.reply_to.content || '')}</span>
    </div>`;
  }

  let contentHtml = '';
  if (msg.is_deleted) {
    contentHtml = `<span class="msg-content" style="color:var(--text-light);font-style:italic">[deleted]</span>`;
  } else {
    contentHtml = `<span class="msg-content">${escapeHtml(msg.content)}</span>`;
    if (msg.is_edited) contentHtml += `<span class="msg-edited">(edited)</span>`;
  }

  let attachHtml = '';
  if (!msg.is_deleted && msg.attachments && msg.attachments.length > 0) {
    attachHtml = '<div class="msg-attachments">';
    msg.attachments.forEach(att => {
      if (att.mime_type && att.mime_type.startsWith('image/')) {
        attachHtml += `<img class="attachment-image" src="/api/attachments/${att.id}" alt="${escapeHtml(att.original_name)}" data-att-id="${att.id}" loading="lazy">`;
      } else {
        const size = formatFileSize(att.file_size);
        attachHtml += `<a class="attachment-file" href="/api/attachments/${att.id}" download="${escapeHtml(att.original_name)}">
          <span class="attachment-file-icon">📎</span>
          ${escapeHtml(att.original_name)} <span style="color:var(--text-light)">(${size})</span>
        </a>`;
      }
    });
    attachHtml += '</div>';
  }

  let actionsHtml = '';
  if (!msg.is_deleted) {
    const canEdit = isOwn;
    const canDelete = isOwn || (S.room && (S.room.is_admin || S.room.is_owner || S.room.owner_id === S.user.id));
    if (canEdit || canDelete) {
      actionsHtml = '<div class="msg-actions">';
      actionsHtml += `<button class="msg-action-btn reply-btn" data-id="${msg.id}">↩</button>`;
      if (canEdit) actionsHtml += `<button class="msg-action-btn edit-btn" data-id="${msg.id}">Edit</button>`;
      if (canDelete) actionsHtml += `<button class="msg-action-btn danger delete-btn" data-id="${msg.id}">Del</button>`;
      actionsHtml += '</div>';
    } else {
      actionsHtml = `<div class="msg-actions"><button class="msg-action-btn reply-btn" data-id="${msg.id}">↩</button></div>`;
    }
  }

  const deletedAvatar = `<div class="avatar" style="background:#aaa;color:#fff;font-size:14px">?</div>`;
  const avatarOrTime = isContinuation
    ? `<div class="msg-timestamp-inline">${formatTime(msg.created_at)}</div>`
    : (deletedUser ? deletedAvatar : avatarHtml(displayName));

  const headerHtml = isContinuation ? '' : `<div class="msg-header">
    ${deletedUser
      ? `<span class="msg-username" style="color:var(--color-text-muted);font-style:italic;cursor:default">Deleted User</span>`
      : `<span class="msg-username" data-uid="${msg.user_id}">${escapeHtml(displayName)}</span>`
    }
    <span class="msg-timestamp">${formatTime(msg.created_at)}</span>
  </div>`;

  return `<div class="msg-group${isContinuation ? ' is-continuation' : ''}${msg.is_deleted ? ' msg-deleted' : ''}" data-msg-id="${msg.id}">
    <div class="msg-avatar-col">${avatarOrTime}</div>
    <div class="msg-body">
      ${replyHtml}
      ${headerHtml}
      <div class="msg-content-wrap" id="msg-content-${msg.id}">${contentHtml}</div>
      ${attachHtml}
    </div>
    ${actionsHtml}
  </div>`;
}

function formatFileSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / 1048576).toFixed(1) + ' MB';
}

function attachMsgActions() {
  const list = el('messages-list');

  list.querySelectorAll('.reply-btn').forEach(btn => {
    btn.onclick = e => { e.stopPropagation(); setReplyTo(parseInt(btn.dataset.id)); };
  });

  list.querySelectorAll('.edit-btn').forEach(btn => {
    btn.onclick = e => { e.stopPropagation(); startEditMessage(parseInt(btn.dataset.id)); };
  });

  list.querySelectorAll('.delete-btn').forEach(btn => {
    btn.onclick = e => { e.stopPropagation(); deleteMessage(parseInt(btn.dataset.id)); };
  });

  list.querySelectorAll('.msg-username').forEach(el_ => {
    el_.onclick = () => { const uid = parseInt(el_.dataset.uid); if (uid && uid !== S.user.id) openUserProfileModal(uid); };
  });

  list.querySelectorAll('.member-name[data-uid]').forEach(el_ => {
    el_.onclick = () => openUserProfileModal(parseInt(el_.dataset.uid));
  });

  list.querySelectorAll('.attachment-image').forEach(img => {
    img.onclick = () => openLightbox(img.src);
  });

  list.querySelectorAll('.msg-reply-ref').forEach(el_ => {
    el_.onclick = () => {
      const id = el_.dataset.replyId;
      const target = list.querySelector(`[data-msg-id="${id}"]`);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
  });
}

function appendMessageToList(msg) {
  // Deduplicate: WS and optimistic send both deliver the same message
  if (S.messages.some(m => m.id === msg.id)) {
    updateMessageInList(msg);
    return;
  }
  const wasAtBottom = isAtBottom();
  S.messages.push(msg);

  const list = el('messages-list');
  list.querySelector('.empty-list')?.remove();
  const prev = S.messages.length > 1 ? S.messages[S.messages.length - 2] : null;
  list.insertAdjacentHTML('beforeend', renderMessageHtml(msg, prev));
  attachMsgActions();

  if (wasAtBottom) scrollToBottom();
}

function updateMessageInList(msg) {
  const idx = S.messages.findIndex(m => m.id === msg.id);
  if (idx >= 0) S.messages[idx] = msg;

  const wrap = el(`msg-content-${msg.id}`);
  if (!wrap) return;
  let html = msg.is_deleted
    ? `<span class="msg-content" style="color:var(--text-light);font-style:italic">[deleted]</span>`
    : `<span class="msg-content">${escapeHtml(msg.content)}</span>`;
  if (msg.is_edited && !msg.is_deleted) html += `<span class="msg-edited">(edited)</span>`;
  wrap.innerHTML = html;
}

function deleteMessageInList(msgId) {
  const idx = S.messages.findIndex(m => m.id === msgId);
  if (idx >= 0) {
    S.messages[idx].is_deleted = true;
    S.messages[idx].content = '[deleted]';
    S.messages[idx].attachments = [];
    updateMessageInList(S.messages[idx]);
  }
  const msgEl = el('messages-list')?.querySelector(`[data-msg-id="${msgId}"]`);
  if (msgEl) {
    msgEl.querySelector('.msg-actions')?.remove();
    msgEl.querySelector('.msg-attachments')?.remove();
  }
}

function scrollToBottom() {
  const c = el('messages-container');
  c.scrollTop = c.scrollHeight;
}

function isAtBottom() {
  const c = el('messages-container');
  return c.scrollHeight - c.scrollTop - c.clientHeight < 100;
}

/* ================================================================
   LOAD MORE MESSAGES
================================================================ */
async function loadMoreMessages() {
  if (!S.hasMore || !S.oldestMsgId) return;
  const roomId = S.isDM ? null : S.room?.id;
  const uid = S.dmUserId;

  try {
    el('load-more-btn').textContent = 'Loading…';
    el('load-more-btn').disabled = true;

    let msgs;
    if (S.isDM) {
      msgs = await api(`/api/personal/${uid}/messages?before_id=${S.oldestMsgId}&limit=50`);
    } else {
      msgs = await api(`/api/messages/${roomId}?before_id=${S.oldestMsgId}&limit=50`);
    }

    msgs = msgs || [];
    S.hasMore = msgs.length >= 50;
    if (msgs.length === 0) {
      el('load-more-wrap').style.display = 'none';
      return;
    }

    S.oldestMsgId = msgs[0].id;
    S.messages = [...msgs, ...S.messages];

    const container = el('messages-container');
    const prevScrollHeight = container.scrollHeight;

    prependMessagesToList(msgs);

    container.scrollTop = container.scrollHeight - prevScrollHeight;

  } catch (e) {
    toast(e.message, 'error');
  } finally {
    const btn = el('load-more-btn');
    if (btn) { btn.textContent = 'Load older messages'; btn.disabled = false; }
  }
}

function prependMessagesToList(msgs) {
  const list = el('messages-list');
  let html = '';
  let prevMsg = null;
  let prevDate = null;

  for (let i = 0; i < msgs.length; i++) {
    const msg = msgs[i];
    const msgDate = formatDate(msg.created_at);
    if (msgDate !== prevDate) {
      html += `<div class="msg-date-divider">${escapeHtml(msgDate)}</div>`;
      prevDate = msgDate;
      prevMsg = null;
    }
    html += renderMessageHtml(msg, prevMsg);
    prevMsg = msg;
  }

  list.insertAdjacentHTML('afterbegin', html);
  attachMsgActions();

  el('load-more-wrap').style.display = S.hasMore ? '' : 'none';
}

/* ================================================================
   MESSAGE INPUT
================================================================ */
function setupInputListeners() {
  const input = el('message-input');

  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
    // Activity tracking
    resetActivity();
    sendTyping();
  });

  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 160) + 'px';
  });

  el('send-btn').onclick = sendMessage;

  el('cancel-reply-btn').onclick = () => {
    S.replyTo = null;
    el('reply-bar').style.display = 'none';
  };

  el('file-input').onchange = e => {
    if (!S.room && !S.isDM) return;
    Array.from(e.target.files).forEach(file => handleFileAttachment(file));
    e.target.value = '';
  };

  document.addEventListener('paste', e => {
    if (!S.room && !S.isDM) return;
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of items) {
      if (item.kind === 'file') {
        e.preventDefault();
        const file = item.getAsFile();
        if (file) handleFileAttachment(file);
      }
    }
  });

  const chatEl = el('view-chat');
  const dragOverlay = el('drag-overlay');
  let dragCounter = 0;

  chatEl.addEventListener('dragenter', e => {
    if (!S.room && !S.isDM) return;
    const types = e.dataTransfer ? Array.from(e.dataTransfer.types) : [];
    if (types.includes('Files')) {
      dragCounter++;
      dragOverlay.classList.add('active');
    }
  });

  chatEl.addEventListener('dragleave', () => {
    dragCounter = Math.max(0, dragCounter - 1);
    if (dragCounter === 0) dragOverlay.classList.remove('active');
  });

  chatEl.addEventListener('dragover', e => e.preventDefault());

  chatEl.addEventListener('drop', e => {
    e.preventDefault();
    dragCounter = 0;
    dragOverlay.classList.remove('active');
    if (!S.room && !S.isDM) return;
    Array.from(e.dataTransfer?.files || []).forEach(file => handleFileAttachment(file));
  });

  el('emoji-btn').onclick = e => {
    e.stopPropagation();
    toggleEmojiPicker();
  };

  el('messages-container').addEventListener('scroll', () => {
    const c = el('messages-container');
    if (c.scrollTop < 50 && S.hasMore) loadMoreMessages();
  });

  el('load-more-btn').onclick = loadMoreMessages;

  document.addEventListener('click', e => {
    if (!el('emoji-picker').contains(e.target) && e.target !== el('emoji-btn')) {
      el('emoji-picker').style.display = 'none';
    }
  });

  setupActivityTracking();
}

async function sendMessage() {
  const input = el('message-input');
  const content = input.value.trim();
  const hasPending = S.pendingFiles.length > 0;
  if (!content && !hasPending) return;

  const effectiveContent = content || S.pendingFiles[0].name;
  input.value = '';
  input.style.height = 'auto';

  const replyToId = S.replyTo ? S.replyTo.id : null;
  S.replyTo = null;
  el('reply-bar').style.display = 'none';

  const filesToUpload = [...S.pendingFiles];
  S.pendingFiles = [];
  renderAttachPreviews();

  try {
    if (S.isDM) {
      const msg = await api(`/api/personal/${S.dmUserId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ content: effectiveContent }),
      });
      if (msg) appendMessageToList(msg);
    } else if (S.room) {
      const msg = await api(`/api/messages/${S.room.id}`, {
        method: 'POST',
        body: JSON.stringify({ content: effectiveContent, reply_to_id: replyToId }),
      });
      if (msg) {
        appendMessageToList(msg);
        for (const file of filesToUpload) {
          await uploadPendingFile(file, msg.id);
        }
      }
    }
  } catch (e) {
    toast(e.message, 'error');
    if (content) input.value = content;
  }
}

function handleFileAttachment(file) {
  if (!S.room && !S.isDM) return;
  const isImage = file.type.startsWith('image/');
  const maxBytes = isImage ? 3 * 1024 * 1024 : 20 * 1024 * 1024;
  if (file.size > maxBytes) {
    toast(isImage ? 'Image is too large. Maximum size is 3 MB.' : 'File is too large. Maximum size is 20 MB.', 'error');
    return;
  }
  S.pendingFiles.push(file);
  renderAttachPreviews();
  flashAttachPreviews();
}

function renderAttachPreviews() {
  const bar = el('attach-preview-bar');
  if (!bar) return;
  bar.innerHTML = '';
  S.pendingFiles.forEach((file, idx) => {
    const chip = document.createElement('div');
    chip.className = 'attach-chip';
    const nameSpan = document.createElement('span');
    nameSpan.className = 'attach-chip-name';
    nameSpan.textContent = file.name;
    const removeBtn = document.createElement('button');
    removeBtn.className = 'attach-chip-remove';
    removeBtn.title = 'Remove';
    removeBtn.textContent = '×';
    removeBtn.onclick = () => {
      S.pendingFiles.splice(idx, 1);
      renderAttachPreviews();
    };
    chip.appendChild(nameSpan);
    chip.appendChild(removeBtn);
    bar.appendChild(chip);
  });
}

function flashAttachPreviews() {
  const bar = el('attach-preview-bar');
  if (!bar) return;
  bar.classList.remove('attach-preview-flash');
  void bar.offsetWidth;
  bar.classList.add('attach-preview-flash');
}

async function uploadPendingFile(file, msgId) {
  const sendBtn = el('send-btn');
  sendBtn.disabled = true;
  const indicator = document.createElement('div');
  indicator.className = 'upload-indicator';
  indicator.textContent = `⏳ ${file.name}…`;
  el('input-area').insertBefore(indicator, sendBtn);

  const formData = new FormData();
  formData.append('file', file);

  try {
    const att = await api(`/api/messages/${S.room.id}/${msgId}/attachments`, {
      method: 'POST',
      body: formData,
    });
    if (att) {
      const msgIdx = S.messages.findIndex(m => m.id === msgId);
      if (msgIdx >= 0) {
        if (!S.messages[msgIdx].attachments) S.messages[msgIdx].attachments = [];
        S.messages[msgIdx].attachments.push(att);
      }
      appendAttachmentToMessage(msgId, att);
    }
  } catch (e) {
    toast('Upload failed: ' + e.message, 'error');
  } finally {
    sendBtn.disabled = false;
    indicator.remove();
  }
}

function appendAttachmentToMessage(msgId, att) {
  const msgEl = document.querySelector(`[data-msg-id="${msgId}"]`);
  if (!msgEl) return;

  let container = msgEl.querySelector('.msg-attachments');
  if (!container) {
    container = document.createElement('div');
    container.className = 'msg-attachments';
    const body = msgEl.querySelector('.msg-body');
    if (body) body.appendChild(container);
  }

  if (att.mime_type && att.mime_type.startsWith('image/')) {
    const img = document.createElement('img');
    img.className = 'attachment-image';
    img.src = `/api/attachments/${att.id}`;
    img.alt = escapeHtml(att.original_name);
    img.dataset.attId = att.id;
    img.loading = 'lazy';
    img.onclick = () => openLightbox(img.src);
    container.appendChild(img);
  } else {
    const link = document.createElement('a');
    link.className = 'attachment-file';
    link.href = `/api/attachments/${att.id}`;
    link.download = att.original_name;
    const size = formatFileSize(att.file_size);
    link.innerHTML = `<span class="attachment-file-icon">📎</span>${escapeHtml(att.original_name)} <span style="color:var(--text-light)">(${size})</span>`;
    container.appendChild(link);
  }
}

function setReplyTo(msgId) {
  const msg = S.messages.find(m => m.id === msgId);
  if (!msg) return;
  S.replyTo = msg;
  el('reply-to-username').textContent = msg.username || 'Unknown';
  el('reply-to-content').textContent = msg.content || '';
  el('reply-bar').style.display = '';
  el('message-input').focus();
}

async function startEditMessage(msgId) {
  const msg = S.messages.find(m => m.id === msgId);
  if (!msg) return;

  const wrap = el(`msg-content-${msgId}`);
  if (!wrap) return;

  const textarea = document.createElement('textarea');
  textarea.className = 'msg-edit-input';
  textarea.value = msg.content;
  textarea.rows = 2;

  const actions = document.createElement('div');
  actions.className = 'msg-edit-actions';
  actions.innerHTML = `<button class="btn btn-primary btn-sm" id="edit-save-${msgId}">Save</button>
    <button class="btn btn-sm" id="edit-cancel-${msgId}">Cancel</button>`;

  const form = document.createElement('div');
  form.className = 'msg-edit-form';
  form.appendChild(textarea);
  form.appendChild(actions);

  wrap.innerHTML = '';
  wrap.appendChild(form);

  textarea.focus();
  textarea.select();

  const doSave = async () => {
    const content = textarea.value.trim();
    if (!content) return;
    try {
      const updated = await api(`/api/messages/${S.room.id}/${msgId}`, {
        method: 'PUT',
        body: JSON.stringify({ content }),
      });
      updateMessageInList(updated);
    } catch (e) {
      toast(e.message, 'error');
      updateMessageInList(msg);
    }
  };

  const doCancel = () => updateMessageInList(msg);

  el(`edit-save-${msgId}`).onclick = doSave;
  el(`edit-cancel-${msgId}`).onclick = doCancel;
  textarea.onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); doSave(); }
    if (e.key === 'Escape') doCancel();
  };
}

async function deleteMessage(msgId) {
  if (!S.room) return;
  try {
    await api(`/api/messages/${S.room.id}/${msgId}`, { method: 'DELETE' });
    // Will be handled by WS event
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   GLOBAL WEBSOCKET  (keeps user in manager regardless of current view)
================================================================ */
let _globalWS = null;
let _globalWSActive = false;
let _globalWSReconnect = null;

function connectGlobalWS() {
  _globalWSActive = true;
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';

  function connect() {
    if (!_globalWSActive) return;
    const ws = new WebSocket(`${protocol}//${location.host}/ws/global`);
    _globalWS = ws;
    ws.onmessage = e => { try { handleWSMessage(JSON.parse(e.data)); } catch {} };
    ws.onclose = () => { if (_globalWSActive) _globalWSReconnect = setTimeout(connect, 3000); };
    ws.onerror = () => {};
  }

  connect();
}

function disconnectGlobalWS() {
  _globalWSActive = false;
  clearTimeout(_globalWSReconnect);
  if (_globalWS) { _globalWS.close(); _globalWS = null; }
}

/* ================================================================
   WEBSOCKET
================================================================ */
function connectWS(roomId) {
  disconnectWS();

  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${protocol}//${location.host}/ws/${roomId}`;

  let reconnectTimer = null;
  let active = true;

  function connect() {
    const ws = new WebSocket(url);
    S.ws = ws;

    ws.onopen = () => {
      console.log('WS connected:', roomId);
    };

    ws.onmessage = e => {
      try {
        const msg = JSON.parse(e.data);
        handleWSMessage(msg);
      } catch {}
    };

    ws.onclose = () => {
      if (!active) return;
      console.log('WS disconnected, reconnecting…');
      reconnectTimer = setTimeout(connect, 3000);
    };

    ws.onerror = () => {};
  }

  connect();

  S._wsCleanup = () => {
    active = false;
    clearTimeout(reconnectTimer);
    if (S.ws) { S.ws.close(); S.ws = null; }
  };
}

function disconnectWS() {
  if (S._wsCleanup) { S._wsCleanup(); S._wsCleanup = null; }
  S.ws = null;
}

function wsSend(type, data = {}) {
  if (S.ws && S.ws.readyState === WebSocket.OPEN) {
    S.ws.send(JSON.stringify({ type, data }));
  }
}

function handleWSMessage(msg) {
  switch (msg.type) {
    case 'new_message':
      if (S.view === 'chat' && S.room && msg.message.room_id === S.room.id) {
        appendMessageToList(msg.message);
        api(`/api/rooms/${S.room.id}/read`, { method: 'POST', body: JSON.stringify({ message_id: msg.message.id }) }).catch(() => {});
      } else if (S.view === 'chat' && S.isDM && msg.message.room_id === S.dmRoomId) {
        appendMessageToList(msg.message);
      } else if (msg.message.room_id && msg.message.user_id !== S.user.id) {
        S.unread[msg.message.room_id] = (S.unread[msg.message.room_id] || 0) + 1;
        renderSidebar();
        updateTabTitle();
        const room = S.myRooms.find(r => r.id === msg.message.room_id);
        const roomName = room ? room.name : 'a room';
        const preview = (msg.message.content || '').substring(0, 60);
        toast(`${msg.message.username} in #${roomName}: ${preview}`);
        showBrowserNotification(`${msg.message.username} in #${roomName}`, preview);
      }
      break;

    case 'personal_message': {
      const pmsg = msg.message;
      const senderId = pmsg.user_id;
      if (senderId === S.user.id) break;
      if (S.view === 'chat' && S.isDM && S.dmUserId === senderId) {
        appendMessageToList(pmsg);
        delete S.dmUnread[senderId];
        renderSidebar();
      } else {
        S.dmUnread[senderId] = (S.dmUnread[senderId] || 0) + 1;
        renderSidebar();
        updateTabTitle();
        toast(`New message from ${pmsg.username}`);
        showBrowserNotification(`New message from ${pmsg.username}`, (pmsg.content || '').substring(0, 100));
      }
      break;
    }

    case 'unread_count_update': {
      const d = msg.data;
      if (d.user_id) {
        if (S.isDM && S.dmUserId === d.user_id) break;
        S.dmUnread[d.user_id] = d.count;
      } else {
        if (S.room && S.room.id === d.room_id) break;
        S.unread[d.room_id] = d.count;
      }
      renderSidebar();
      updateTabTitle();
      break;
    }

    case 'message_edited':
      updateMessageInList(msg.message);
      break;

    case 'message_deleted':
      deleteMessageInList(msg.message_id);
      break;

    case 'new_attachment':
      if (msg.message) updateMessageInList(msg.message);
      break;

    case 'presence_update':
      S.presence[msg.user_id] = msg.status;
      if (!S.isDM) {
        if (S.members[msg.user_id]) {
          S.members[msg.user_id].status = msg.status;
          S.members[msg.user_id].username = msg.username;
        } else if (msg.status !== 'offline' && !S.removedMembers?.has(msg.user_id)) {
          S.members[msg.user_id] = { username: msg.username, role: 'member', status: msg.status };
          const cnt = Object.keys(S.members).length;
          el('chat-member-count').textContent = `${cnt} member${cnt !== 1 ? 's' : ''}`;
        }
        renderMembers();
      }
      renderSidebar();
      break;

    case 'friend_request_sent': {
      const d = msg.data;
      if (d && !S.outgoingReqs.some(r => r.id === d.friendship_id)) {
        S.outgoingReqs.unshift({ id: d.friendship_id, user_id: d.to_user.id, username: d.to_user.username, message: null, created_at: d.created_at });
        if (S.view === 'contacts') renderRequestsTab();
        const modal = el('modal-friend-reqs');
        if (modal && modal.style.display !== 'none') renderOutgoingRequests();
      }
      break;
    }

    case 'friend_request_received': {
      const d = msg.data;
      if (d && !S.friendReqs.some(r => r.id === d.friendship_id)) {
        S.friendReqs.unshift({ id: d.friendship_id, requester_id: d.from_user.id, username: d.from_user.username, message: null, created_at: d.created_at });
        updateFriendReqBadge();
        if (S.view === 'contacts') renderRequestsTab();
        const modal = el('modal-friend-reqs');
        if (modal && modal.style.display !== 'none') renderIncomingRequests();
        toast(`New friend request from ${d.from_user.username}`);
      }
      break;
    }

    case 'friend_request_accepted':
      loadOutgoingReqs().then(() => {
        if (S.view === 'contacts') renderRequestsTab();
      });
      loadFriends().then(() => renderSidebar());
      toast(`${msg.by_username} accepted your friend request`);
      break;

    case 'friend_request_declined':
      loadOutgoingReqs().then(() => {
        if (S.view === 'contacts') renderRequestsTab();
      });
      toast(`${msg.by_username} declined your friend request`);
      break;

    case 'friend_request_cancelled':
      loadFriendReqs().then(() => {
        updateFriendReqBadge();
        if (S.view === 'contacts') renderRequestsTab();
      });
      break;

    case 'room_added': {
      const room = msg.room;
      if (room && !S.myRooms.some(r => r.id === room.id)) {
        S.myRooms.unshift(room);
        S.newRoomIds.add(room.id);
        updateMyRoomsBadge();
        renderSidebar();
        toast(`You were added to #${room.name} by ${msg.invited_by}`);
      }
      break;
    }

    case 'room_member_banned': {
      const d = msg.data;
      if (S.view === 'chat' && S.room && S.room.id === d.room_id) {
        S.removedMembers.add(d.user_id);
        delete S.members[d.user_id];
        renderMembers();
        const cnt = Object.keys(S.members).length;
        const cntEl = el('chat-member-count');
        if (cntEl) cntEl.textContent = `${cnt} member${cnt !== 1 ? 's' : ''}`;
      }
      break;
    }

    case 'you_were_banned': {
      const d = msg.data;
      S.myRooms = S.myRooms.filter(r => r.id !== d.room_id);
      delete S.unread[d.room_id];
      if (S.view === 'chat' && S.room && S.room.id === d.room_id) {
        disconnectWS();
        S.room = null;
        switchView('empty');
      }
      renderSidebar();
      toast(`You have been removed from the room «${d.room_name}»`, 'error');
      break;
    }

    case 'room_deleted': {
      const d = msg.data;
      S.myRooms = S.myRooms.filter(r => r.id !== d.room_id);
      delete S.unread[d.room_id];
      if (S.view === 'chat' && S.room && S.room.id === d.room_id) {
        disconnectWS();
        S.room = null;
        switchView('empty');
        toast(`The room «${d.room_name}» was deleted because its owner deleted their account.`, 'error');
      } else {
        toast(`Room «${d.room_name}» was deleted.`, 'error');
      }
      renderSidebar();
      break;
    }

    case 'user_deleted': {
      const d = msg.data;
      // Remove from friends list
      S.friends = S.friends.filter(f => f.user_id !== d.user_id);
      // If currently in DM with this user, show read-only banner
      if (S.view === 'chat' && S.isDM && S.dmUserId === d.user_id) {
        const existing = el('dm-deleted-banner');
        if (!existing) {
          const banner = document.createElement('div');
          banner.id = 'dm-deleted-banner';
          banner.className = 'form-error';
          banner.style.cssText = 'margin:8px 16px;text-align:center';
          banner.textContent = 'This user has deleted their account. Conversation is read-only.';
          const inputArea = el('input-area');
          if (inputArea) inputArea.before(banner);
          if (inputArea) inputArea.style.display = 'none';
        }
      }
      renderSidebar();
      break;
    }

    case 'typing':
      if (msg.user_id !== S.user.id) showTyping(msg.user_id, msg.username);
      break;

    case 'ping':
      wsSend('ping');
      break;

    case 'pong':
      break;
  }
}

/* ================================================================
   PRESENCE & TYPING
================================================================ */
function showTyping(uid, username) {
  S.typing[uid] = username;
  clearTimeout(S.typingTimers[uid]);
  S.typingTimers[uid] = setTimeout(() => {
    delete S.typing[uid];
    updateTypingIndicator();
  }, 3000);
  updateTypingIndicator();
}

function updateTypingIndicator() {
  const names = Object.values(S.typing);
  const indicator = el('typing-indicator');
  const text = el('typing-text');
  if (!indicator) return;

  if (names.length === 0) {
    indicator.style.display = 'none';
    return;
  }

  indicator.style.display = '';
  if (names.length === 1) text.textContent = `${names[0]} is typing…`;
  else if (names.length === 2) text.textContent = `${names[0]} and ${names[1]} are typing…`;
  else text.textContent = 'Several people are typing…';
}

let _typingCooldown = false;
function sendTyping() {
  if (_typingCooldown || !S.ws || S.isDM) return;
  wsSend('typing');
  _typingCooldown = true;
  setTimeout(() => { _typingCooldown = false; }, 2000);
}

function setupActivityTracking() {
  const events = ['mousemove','keydown','click','scroll'];
  events.forEach(ev => document.addEventListener(ev, resetActivity, { passive: true }));
}

function resetActivity() {
  S.lastActivity = Date.now();
  const myId = S.user?.id;
  // Check both local tab flag and server-reported status so that when another
  // tab sent 'afk' on our behalf, this tab corrects it on next activity.
  const serverIsAfk = myId && S.presence[myId] === 'afk';
  if (S.isAfk || serverIsAfk) {
    S.isAfk = false;
    // Optimistic local update prevents rapid duplicate 'active' sends
    if (myId) S.presence[myId] = 'online';
    wsSend('active');
    updateNavPresenceDot('online');
  }
  clearTimeout(S.afkTimer);
  S.afkTimer = setTimeout(() => {
    S.isAfk = true;
    wsSend('afk');
    updateNavPresenceDot('afk');
  }, 60000);
}

/* ================================================================
   MEMBERS PANEL
================================================================ */
function renderMembers() {
  const list = el('members-list');
  if (!list) return;

  const members = Object.entries(S.members).map(([uid, m]) => ({
    uid: parseInt(uid),
    username: m.username,
    role: m.role,
    status: S.presence[parseInt(uid)] || m.status || 'offline',
  }));

  // Sort: online first, then by username
  members.sort((a, b) => {
    const order = { online: 0, afk: 1, offline: 2 };
    const od = (order[a.status] || 2) - (order[b.status] || 2);
    return od !== 0 ? od : a.username.localeCompare(b.username);
  });

  const hdr = el('members-count-hdr');
  if (hdr) hdr.textContent = `MEMBERS (${members.length})`;

  if (members.length === 0) {
    list.innerHTML = '<li class="empty-list">No members</li>';
    return;
  }

  list.innerHTML = members.map(m => `
    <li class="member-item" data-uid="${m.uid}">
      ${avatarHtml(m.username, 'avatar-sm')}
      ${presenceDot(m.status)}
      <span class="member-name">${escapeHtml(m.username)}</span>
      ${m.role !== 'member' ? `<span class="member-role">${escapeHtml(m.role)}</span>` : ''}
    </li>
  `).join('');

  list.querySelectorAll('.member-item').forEach(item => {
    item.onclick = () => {
      const uid = parseInt(item.dataset.uid);
      if (uid !== S.user.id) openUserProfileModal(uid);
    };
  });
}

/* ================================================================
   EMOJI PICKER
================================================================ */
const EMOJIS = ['😀','😂','😅','😊','😍','🥰','😎','🤔','😴','😭',
  '😡','🥺','😱','🙄','😏','🤣','😇','🤗','😈','👻',
  '❤️','🔥','✅','⭐','🎉','🚀','💯','👍','👎','👋',
  '🙏','🤝','💪','👀','🎯','💡','🔑','⚡','🌟','🏆',
  '☕','🍕','🍔','🎮','📱','💻','🔧','📝','📌','🗓️'];

function toggleEmojiPicker() {
  const picker = el('emoji-picker');
  if (picker.style.display === 'none' || !picker.style.display) {
    if (!picker.innerHTML) {
      picker.innerHTML = `<div class="emoji-grid">${EMOJIS.map(e =>
        `<button class="emoji-btn-item">${e}</button>`).join('')}</div>`;
      picker.querySelectorAll('.emoji-btn-item').forEach(btn => {
        btn.onclick = () => {
          el('message-input').value += btn.textContent;
          el('message-input').focus();
          picker.style.display = 'none';
        };
      });
    }
    picker.style.display = '';
  } else {
    picker.style.display = 'none';
  }
}

/* ================================================================
   CONTEXT MENU (right-click on message)
================================================================ */
function setupCtxMenu() {
  const menu = el('ctx-menu');
  document.addEventListener('contextmenu', e => {
    const msgEl = e.target.closest('[data-msg-id]');
    if (!msgEl) { menu.style.display = 'none'; return; }
    const msgId = parseInt(msgEl.dataset.msgId);
    const msg = S.messages.find(m => m.id === msgId);
    if (!msg || msg.is_deleted) { menu.style.display = 'none'; return; }

    e.preventDefault();
    S.ctxMessageId = msgId;

    const canEdit = msg.user_id === S.user.id;
    const canDelete = msg.user_id === S.user.id || (S.room && (S.room.is_admin || S.room.owner_id === S.user.id));

    el('ctx-edit').style.display = canEdit ? '' : 'none';
    el('ctx-delete').style.display = canDelete ? '' : 'none';

    menu.style.display = '';
    menu.style.left = `${e.clientX}px`;
    menu.style.top = `${e.clientY}px`;
  });

  document.addEventListener('click', () => { menu.style.display = 'none'; });

  el('ctx-edit').onclick = () => { if (S.ctxMessageId) startEditMessage(S.ctxMessageId); };
  el('ctx-delete').onclick = () => { if (S.ctxMessageId) deleteMessage(S.ctxMessageId); };
  el('ctx-reply').onclick = () => { if (S.ctxMessageId) setReplyTo(S.ctxMessageId); };
}

/* ================================================================
   LIGHTBOX
================================================================ */
function openLightbox(src) {
  el('lightbox-img').src = src;
  el('modal-lightbox').style.display = '';
  el('modal-overlay').style.display = '';
}

/* ================================================================
   PUBLIC ROOMS VIEW
================================================================ */
async function loadPublicRooms(search = '') {
  const grid = el('pub-rooms-grid');
  grid.innerHTML = '<div class="empty-list">Loading…</div>';
  try {
    const rooms = await api(`/api/rooms/public${search ? '?search=' + encodeURIComponent(search) : ''}`);
    renderRoomsGrid(grid, rooms || [], true);
  } catch (e) {
    grid.innerHTML = `<div class="empty-list">${escapeHtml(e.message)}</div>`;
  }
}

function renderMyRooms() {
  const grid = el('my-rooms-grid');
  renderRoomsGrid(grid, S.myRooms.filter(r => r.visibility !== 'personal'), false);
}

function renderRoomsGrid(container, rooms, showJoin) {
  if (rooms.length === 0) {
    container.innerHTML = '<div class="empty-list">No rooms found</div>';
    return;
  }
  container.innerHTML = rooms.map(r => {
    const isMember = S.myRooms.some(mr => mr.id === r.id);
    const icon = r.visibility === 'public' ? '#' : '🔒';
    return `<div class="room-card">
      <div class="room-card-name"><span class="room-card-icon">${icon}</span>${escapeHtml(r.name)}</div>
      ${r.description ? `<div class="room-card-desc">${escapeHtml(r.description)}</div>` : ''}
      <div class="room-card-footer">
        <span class="room-card-members">👥 ${r.member_count}</span>
        ${showJoin && !isMember
          ? `<button class="btn btn-primary btn-sm" onclick="joinRoom(${r.id})">Join</button>`
          : `<button class="btn btn-sm" onclick="openRoom(${r.id})">${isMember ? 'Open' : 'View'}</button>`
        }
      </div>
    </div>`;
  }).join('');
}

let _pubRoomsSearchInited = false;
function initPubRoomsSearch() {
  if (_pubRoomsSearchInited) return;
  _pubRoomsSearchInited = true;
  const searchEl = el('pub-rooms-search');
  if (!searchEl) return;
  let debounce;
  searchEl.oninput = () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => loadPublicRooms(searchEl.value.trim()), 300);
  };
}

async function joinRoom(roomId) {
  try {
    await api(`/api/rooms/${roomId}/join`, { method: 'POST' });
    toast('Joined room!', 'success');
    await loadMyRooms();
    renderSidebar();
    openRoom(roomId);
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function leaveRoom(roomId) {
  if (!confirm('Leave this room?')) return;
  try {
    await api(`/api/rooms/${roomId}/leave`, { method: 'POST' });
    toast('Left room', 'success');
    S.room = null;
    disconnectWS();
    await loadMyRooms();
    renderSidebar();
    switchView('empty');
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   CONTACTS VIEW
================================================================ */
async function renderContactsView() {
  await Promise.all([loadFriends(), loadFriendReqs(), loadOutgoingReqs()]);
  renderFriendsTab();
  renderRequestsTab();

  el('add-friend-open-btn').onclick = () => {
    el('af-error').style.display = 'none';
    el('af-success').style.display = 'none';
    el('af-username').value = '';
    el('af-message').value = '';
    openModal('add-friend');
  };

  document.querySelectorAll('.tab').forEach(tab => {
    tab.onclick = () => {
      document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      document.querySelectorAll('.tab-content').forEach(c => c.style.display = 'none');
      const target = el(tab.dataset.tab);
      if (target) target.style.display = '';
    };
  });
}

function renderFriendsTab() {
  const container = el('tab-friends');
  if (S.friends.length === 0) {
    container.innerHTML = '<div class="empty-list">No friends yet</div>';
    return;
  }
  container.innerHTML = S.friends.map(f => {
    const status = S.presence[f.user_id] || f.status || 'offline';
    return `<div class="contact-row">
      ${avatarHtml(f.username)}
      <div class="contact-info">
        <div class="contact-name">${escapeHtml(f.username)}</div>
        <div class="contact-status">${presenceDot(status)} ${presenceLabel(status)}</div>
      </div>
      <div class="contact-actions">
        <button class="btn btn-sm" onclick="openDM(${f.user_id}, '${escapeHtml(f.username)}')">Message</button>
        <button class="btn btn-sm btn-danger" onclick="removeFriend(${f.user_id})">Remove</button>
      </div>
    </div>`;
  }).join('');
}

function renderRequestsTab() {
  const container = el('tab-requests');
  const incoming = S.friendReqs || [];
  const outgoing = S.outgoingReqs || [];

  if (incoming.length === 0 && outgoing.length === 0) {
    container.innerHTML = '<div class="empty-list">No pending requests</div>';
    return;
  }

  let html = '';

  if (incoming.length > 0) {
    html += `<div class="freq-section-hdr">Incoming</div>`;
    html += incoming.map(r => `
      <div class="freq-row">
        ${avatarHtml(r.username)}
        <div class="freq-info">
          <div class="freq-username">${escapeHtml(r.username)}</div>
          ${r.message ? `<div class="freq-msg">${escapeHtml(r.message)}</div>` : ''}
        </div>
        <div class="freq-actions">
          <button class="btn btn-primary btn-sm" onclick="acceptFriendReq(${r.id})">Accept</button>
          <button class="btn btn-sm btn-danger" onclick="rejectFriendReq(${r.id})">Decline</button>
          <button class="btn btn-sm" onclick="ignoreFriendReq(${r.id}, ${r.requester_id})">Ignore</button>
        </div>
      </div>`).join('');
  }

  if (outgoing.length > 0) {
    html += `<div class="freq-section-hdr">Outgoing</div>`;
    html += outgoing.map(r => `
      <div class="freq-row">
        ${avatarHtml(r.username)}
        <div class="freq-info">
          <div class="freq-username">${escapeHtml(r.username)}</div>
          ${r.message ? `<div class="freq-msg">${escapeHtml(r.message)}</div>` : ''}
        </div>
        <div class="freq-actions">
          <button class="btn btn-sm btn-danger" onclick="cancelFriendReqFromContacts(${r.id})">Cancel</button>
        </div>
      </div>`).join('');
  }

  container.innerHTML = html;
}

async function cancelFriendReqFromContacts(reqId) {
  try {
    await api(`/api/friends/requests/${reqId}`, { method: 'DELETE' });
    toast('Request cancelled');
    await loadOutgoingReqs();
    renderRequestsTab();
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function removeFriend(friendshipId) {
  if (!confirm('Remove this friend?')) return;
  try {
    await api(`/api/friends/${friendshipId}`, { method: 'DELETE' });
    toast('Friend removed');
    await loadFriends();
    renderFriendsTab();
    renderSidebar();
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function acceptFriendReq(reqId) {
  try {
    await api(`/api/friends/requests/${reqId}/accept`, { method: 'POST' });
    toast('Friend request accepted!', 'success');
    await Promise.all([loadFriends(), loadFriendReqs()]);
    renderFriendsTab();
    renderRequestsTab();
    updateFriendReqBadge();
    renderSidebar();
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function rejectFriendReq(reqId) {
  try {
    await api(`/api/friends/requests/${reqId}/reject`, { method: 'POST' });
    toast('Request declined');
    await loadFriendReqs();
    renderRequestsTab();
    updateFriendReqBadge();
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   SESSIONS VIEW
================================================================ */
async function loadSessionsView() {
  const container = el('sessions-list');
  container.innerHTML = '<div class="empty-list">Loading…</div>';
  try {
    const sessions = await api('/api/auth/sessions') || [];
    if (sessions.length === 0) {
      container.innerHTML = '<div class="empty-list">No sessions found</div>';
      return;
    }
    container.innerHTML = sessions.map(s => `
      <div class="session-item">
        <div class="session-info">
          <div class="session-ua">${escapeHtml(s.user_agent || 'Unknown device')}</div>
          <div class="session-meta">
            IP: ${escapeHtml(s.ip_address || 'Unknown')} ·
            Created: ${formatDateTime(s.created_at)} ·
            Active: ${formatDateTime(s.last_active_at)}
          </div>
        </div>
        ${s.is_current
          ? '<span class="session-current-badge">Current</span>'
          : `<button class="btn btn-sm btn-danger" onclick="revokeSession(${s.id})">Revoke</button>`
        }
      </div>`).join('');
  } catch (e) {
    container.innerHTML = `<div class="empty-list">${escapeHtml(e.message)}</div>`;
  }
}

async function revokeSession(sessionId) {
  try {
    await api(`/api/auth/sessions/${sessionId}`, { method: 'DELETE' });
    toast('Session revoked');
    loadSessionsView();
  } catch (e) {
    toast(e.message, 'error');
  }
}

/* ================================================================
   PROFILE VIEW
================================================================ */
async function renderProfileView() {
  if (!S.user) return;
  const av = el('profile-avatar');
  av.style.background = avatarColor(S.user.username);
  av.textContent = avatarLetter(S.user.username);
  el('profile-username').textContent = S.user.username;
  el('profile-email').textContent = S.user.email;
  el('profile-joined').textContent = 'Joined ' + formatDate(S.user.created_at);
  await loadSessionsView();
}

/* ================================================================
   DELETE ACCOUNT
================================================================ */
function openDeleteAccountModal() {
  const errEl = el('da-error');
  errEl.style.display = 'none';
  el('da-username-hint').textContent = S.user.username;
  el('da-username-confirm').value = '';
  el('da-password').value = '';
  el('da-submit').disabled = true;
  openModal('delete-account');
}

async function doDeleteAccount() {
  const confirmInput = el('da-username-confirm').value.trim();
  const password = el('da-password').value;
  const errEl = el('da-error');
  errEl.style.display = 'none';

  if (confirmInput !== S.user.username) {
    errEl.textContent = 'Username does not match';
    errEl.style.display = '';
    return;
  }
  if (!password) {
    errEl.textContent = 'Password is required';
    errEl.style.display = '';
    return;
  }

  if (!confirm('Are you absolutely sure? This action cannot be undone.')) return;

  el('da-submit').disabled = true;
  try {
    await api('/api/users/me', { method: 'DELETE', body: JSON.stringify({ password }) });
    disconnectGlobalWS();
    disconnectWS();
    S.user = null;
    showAuthScreen('screen-login');
    toast('Your account has been deleted.');
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
    el('da-submit').disabled = false;
  }
}

/* ================================================================
   TAB TITLE
================================================================ */
function updateTabTitle() {
  const total = Object.values(S.unread).reduce((a, b) => a + b, 0) +
    Object.values(S.dmUnread).reduce((a, b) => a + b, 0);
  document.title = total > 0 ? `(${total}) DAChat` : 'DAChat';
}

/* ================================================================
   MODALS
================================================================ */
function setupModalListeners() {
  // Close on overlay click
  el('modal-overlay').addEventListener('click', e => {
    if (e.target === el('modal-overlay')) closeAllModals();
  });

  // Generic close buttons
  document.querySelectorAll('[data-close]').forEach(btn => {
    btn.onclick = () => closeModal(btn.dataset.close);
  });

  // Create room
  el('cr-submit').onclick = doCreateRoom;

  // Change password
  el('cpwd-submit').onclick = doChangePassword;
  el('open-change-pwd-btn').onclick = () => openModal('change-pwd');

  // Delete account
  el('open-delete-account-btn').onclick = openDeleteAccountModal;
  el('da-submit').onclick = doDeleteAccount;
  el('da-username-confirm').oninput = () => {
    el('da-submit').disabled = el('da-username-confirm').value.trim() !== S.user?.username;
  };

  // Add friend
  el('af-submit').onclick = doAddFriend;

  // Manage room save/delete
  el('mrs-save-btn').onclick = doSaveRoom;
  el('mrs-delete-btn').onclick = doDeleteRoom;

  // Invite submit
  el('invite-submit-btn').onclick = doInviteUser;

  // Lightbox close
  el('modal-lightbox').querySelector('.lightbox-close').onclick = () => {
    el('modal-lightbox').style.display = 'none';
    // Only hide overlay if no other modal open
    if (!document.querySelector('.modal[style*="display"][style*="block"]')) closeAllModals();
  };

  // Friend requests open
  el('sidebar-friend-req-btn').onclick = openFriendReqsModal;

  // Manage room tabs
  document.querySelectorAll('.modal-tab').forEach(tab => {
    tab.onclick = () => {
      const container = tab.closest('.modal-body') || tab.closest('.modal');
      container.querySelectorAll('.modal-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      container.querySelectorAll('.modal-tab-content').forEach(c => c.style.display = 'none');
      const target = el(tab.dataset.mtab);
      if (target) target.style.display = '';
    };
  });

  // User profile DM btn
  el('up-dm').onclick = () => {
    const uid = parseInt(el('modal-user-profile').dataset.uid);
    const username = el('up-username').textContent;
    closeAllModals();
    openDM(uid, username);
  };
}

function openModal(id) {
  el('modal-overlay').style.display = '';
  el(`modal-${id}`).style.display = '';
}

function closeModal(id) {
  const m = el(`modal-${id}`);
  if (m) m.style.display = 'none';
  let hasVisible = false;
  document.querySelectorAll('#modal-overlay > .modal, #modal-overlay > .lightbox').forEach(m => {
    if (m.style.display !== 'none' && m.style.display !== '') hasVisible = true;
  });
  if (!hasVisible) el('modal-overlay').style.display = 'none';
}

function closeAllModals() {
  document.querySelectorAll('#modal-overlay > .modal, #modal-overlay > .lightbox').forEach(m => {
    m.style.display = 'none';
  });
  el('modal-overlay').style.display = 'none';
}

async function doCreateRoom() {
  const name = el('cr-name').value.trim();
  const desc = el('cr-desc').value.trim();
  const priv = el('cr-private').checked;
  const errEl = el('cr-error');
  errEl.style.display = 'none';

  if (!name) { errEl.textContent = 'Room name is required'; errEl.style.display = ''; return; }

  try {
    const room = await api('/api/rooms', {
      method: 'POST',
      body: JSON.stringify({ name, description: desc || null, visibility: priv ? 'private' : 'public' }),
    });
    toast('Room created!', 'success');
    el('cr-name').value = '';
    el('cr-desc').value = '';
    el('cr-private').checked = false;
    closeModal('create-room');
    await loadMyRooms();
    renderSidebar();
    openRoom(room.id);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

async function doChangePassword() {
  const current = el('cpwd-current').value;
  const newPwd = el('cpwd-new').value;
  const confirm = el('cpwd-confirm').value;
  const errEl = el('cpwd-error');
  const sucEl = el('cpwd-success');
  errEl.style.display = 'none'; sucEl.style.display = 'none';

  if (!current || !newPwd) { errEl.textContent = 'All fields are required'; errEl.style.display = ''; return; }
  if (newPwd !== confirm) { errEl.textContent = 'New passwords do not match'; errEl.style.display = ''; return; }

  try {
    await api('/api/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: current, new_password: newPwd }),
    });
    sucEl.textContent = 'Password changed!';
    sucEl.style.display = '';
    el('cpwd-current').value = '';
    el('cpwd-new').value = '';
    el('cpwd-confirm').value = '';
    setTimeout(() => closeModal('change-pwd'), 1500);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

async function doAddFriend() {
  const username = el('af-username').value.trim();
  const message = el('af-message').value.trim();
  const errEl = el('af-error');
  const sucEl = el('af-success');
  errEl.style.display = 'none'; sucEl.style.display = 'none';

  if (!username) { errEl.textContent = 'Username is required'; errEl.style.display = ''; return; }

  try {
    await api('/api/friends/request', {
      method: 'POST',
      body: JSON.stringify({ username, message: message || null }),
    });
    sucEl.textContent = 'Friend request sent!';
    sucEl.style.display = '';
    el('af-username').value = '';
    el('af-message').value = '';
    setTimeout(() => { sucEl.style.display = 'none'; }, 3000);
    await loadOutgoingReqs();
    if (S.view === 'contacts') renderRequestsTab();
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

async function openFriendReqsModal() {
  await Promise.all([loadFriendReqs(), loadOutgoingReqs()]);
  renderIncomingRequests();
  renderOutgoingRequests();
  openModal('friend-reqs');
}

function renderIncomingRequests() {
  const list = el('freq-incoming-list');
  if (!list) return;
  if (S.friendReqs.length === 0) {
    list.innerHTML = '<div class="empty-list">No incoming requests</div>';
  } else {
    list.innerHTML = S.friendReqs.map(r => `
      <div class="freq-row">
        ${avatarHtml(r.username)}
        <div class="freq-info">
          <div class="freq-username">${escapeHtml(r.username)}</div>
          ${r.message ? `<div class="freq-msg">${escapeHtml(r.message)}</div>` : ''}
        </div>
        <div class="freq-actions">
          <button class="btn btn-primary btn-sm" onclick="acceptFriendReqModal(${r.id})">Accept</button>
          <button class="btn btn-sm btn-danger" onclick="rejectFriendReqModal(${r.id})">Decline</button>
          <button class="btn btn-sm" onclick="ignoreFriendReqModal(${r.id}, ${r.requester_id})">Ignore</button>
        </div>
      </div>`).join('');
  }
}

function renderOutgoingRequests() {
  const list = el('freq-outgoing-list');
  if (!list) return;
  if (!S.outgoingReqs || S.outgoingReqs.length === 0) {
    list.innerHTML = '<div class="empty-list">No outgoing requests</div>';
  } else {
    list.innerHTML = S.outgoingReqs.map(r => `
      <div class="freq-row">
        ${avatarHtml(r.username)}
        <div class="freq-info">
          <div class="freq-username">${escapeHtml(r.username)}</div>
        </div>
        <div class="freq-actions">
          <button class="btn btn-sm btn-danger" onclick="cancelFriendReq(${r.id})">Cancel</button>
        </div>
      </div>`).join('');
  }
}

async function cancelFriendReq(reqId) {
  try {
    await api(`/api/friends/requests/${reqId}`, { method: 'DELETE' });
    toast('Request cancelled');
    await loadOutgoingReqs();
    renderOutgoingRequests();
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function acceptFriendReqModal(id) {
  await acceptFriendReq(id);
  renderIncomingRequests();
}

async function rejectFriendReqModal(id) {
  await rejectFriendReq(id);
  renderIncomingRequests();
}

async function ignoreFriendReq(reqId, userId) {
  try {
    await api(`/api/users/${userId}/ban`, { method: 'POST' });
    toast('User ignored');
    await Promise.all([loadFriendReqs(), loadIgnoredUsers()]);
    renderRequestsTab();
    updateFriendReqBadge();
    renderSidebar();
  } catch (e) { toast(e.message, 'error'); }
}

async function ignoreFriendReqModal(reqId, userId) {
  try {
    await api(`/api/users/${userId}/ban`, { method: 'POST' });
    toast('User ignored');
    await Promise.all([loadFriendReqs(), loadIgnoredUsers()]);
    renderIncomingRequests();
    updateFriendReqBadge();
    renderSidebar();
  } catch (e) { toast(e.message, 'error'); }
}

/* ================================================================
   MANAGE ROOM MODAL
================================================================ */
async function openManageRoomModal(activeTab = 'mr-members') {
  if (!S.room) return;

  el('mr-title').textContent = 'Manage: ' + S.room.name;

  // Fill settings tab
  el('mrs-name').value = S.room.name;
  el('mrs-desc').value = S.room.description || '';
  el('mrs-private').checked = S.room.visibility === 'private';

  // Switch to active tab
  document.querySelectorAll('.modal-tab').forEach(t => {
    t.classList.toggle('active', t.dataset.mtab === activeTab);
  });
  document.querySelectorAll('.modal-tab-content').forEach(c => {
    c.style.display = c.id === activeTab ? '' : 'none';
  });

  openModal('manage-room');

  // Load members/admins/bans in parallel
  await loadManageRoomTabs();
}

async function loadManageRoomTabs() {
  if (!S.room) return;
  try {
    const [members, bans] = await Promise.all([
      api(`/api/rooms/${S.room.id}/members`),
      api(`/api/rooms/${S.room.id}/bans`),
    ]);

    const allMembers = members || [];
    const admins = allMembers.filter(m => m.role === 'admin' || m.role === 'owner');
    const regularMembers = allMembers.filter(m => m.role === 'member');

    el('mr-members').innerHTML = renderMemberRows(regularMembers, bans || [], false);
    el('mr-admins').innerHTML = renderMemberRows(admins, bans || [], true);
    el('mr-banned').innerHTML = renderBannedRows(bans || []);

    attachManageRoomActions();
  } catch (e) {
    toast(e.message, 'error');
  }
}

function renderMemberRows(members, bans, isAdmins) {
  if (members.length === 0) return '<div class="empty-list">None</div>';
  return members.map(m => {
    const isSelf = m.id === S.user.id;
    const isOwner_ = S.room.owner_id === S.user.id;
    const isAdmin_ = S.room.is_admin || isOwner_;
    return `<div class="member-row">
      ${avatarHtml(m.username, 'avatar-sm')}
      <span class="member-row-name">${escapeHtml(m.username)}</span>
      <span class="member-role">${escapeHtml(m.role)}</span>
      ${!isSelf ? `
        ${isOwner_ ? (isAdmins
          ? `<button class="btn btn-sm" data-action="remove-admin" data-uid="${m.id}">Remove admin</button>`
          : `<button class="btn btn-sm" data-action="make-admin" data-uid="${m.id}">Make admin</button>`)
        : ''}
        ${isAdmin_ ? `<button class="btn btn-sm btn-danger" data-action="ban" data-uid="${m.id}">Ban from room</button>` : ''}
      ` : ''}
    </div>`;
  }).join('');
}

function renderBannedRows(bans) {
  if (bans.length === 0) return '<div class="empty-list">No banned users</div>';
  return bans.map(b => `
    <div class="member-row">
      ${avatarHtml(b.username, 'avatar-sm')}
      <span class="member-row-name">${escapeHtml(b.username)}</span>
      <button class="btn btn-sm" data-action="unban" data-uid="${b.user_id}">Unban</button>
    </div>`).join('');
}

function attachManageRoomActions() {
  document.querySelectorAll('[data-action]').forEach(btn => {
    btn.onclick = async () => {
      const action = btn.dataset.action;
      const uid = parseInt(btn.dataset.uid);
      try {
        if (action === 'ban') {
          await api(`/api/rooms/${S.room.id}/members/${uid}/ban`, { method: 'POST' });
          S.removedMembers.add(uid);
          delete S.members[uid];
          renderMembers();
          const cnt = Object.keys(S.members).length;
          const cntEl = el('chat-member-count');
          if (cntEl) cntEl.textContent = `${cnt} member${cnt !== 1 ? 's' : ''}`;
          toast('User banned');
        } else if (action === 'unban') {
          await api(`/api/rooms/${S.room.id}/members/${uid}/ban`, { method: 'DELETE' });
          toast('User unbanned');
        } else if (action === 'make-admin') {
          await api(`/api/rooms/${S.room.id}/members/${uid}/make-admin`, { method: 'POST' });
          toast('Admin added');
        } else if (action === 'remove-admin') {
          await api(`/api/rooms/${S.room.id}/members/${uid}/make-admin`, { method: 'DELETE' });
          toast('Admin removed');
        }
        await loadManageRoomTabs();
      } catch (e) {
        toast(e.message, 'error');
      }
    };
  });
}

async function doSaveRoom() {
  if (!S.room) return;
  const name = el('mrs-name').value.trim();
  const desc = el('mrs-desc').value.trim();
  const priv = el('mrs-private').checked;
  const errEl = el('mrs-error');
  errEl.style.display = 'none';

  if (!name) { errEl.textContent = 'Name required'; errEl.style.display = ''; return; }

  try {
    const updated = await api(`/api/rooms/${S.room.id}`, {
      method: 'PUT',
      body: JSON.stringify({ name, description: desc || null, visibility: priv ? 'private' : 'public' }),
    });
    S.room = { ...S.room, ...updated };
    toast('Room updated!', 'success');
    el('chat-room-name').textContent = name;
    el('rp-room-name').textContent = name;
    await loadMyRooms();
    renderSidebar();
    closeModal('manage-room');
  } catch (e) {
    errEl.textContent = e.message;
    errEl.style.display = '';
  }
}

async function doDeleteRoom() {
  if (!S.room) return;
  if (!confirm(`Delete room "${S.room.name}"? This cannot be undone.`)) return;
  try {
    await api(`/api/rooms/${S.room.id}`, { method: 'DELETE' });
    toast('Room deleted');
    S.room = null;
    disconnectWS();
    await loadMyRooms();
    renderSidebar();
    closeModal('manage-room');
    switchView('empty');
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function doInviteUser() {
  if (!S.room) return;
  const username = el('invite-username-input').value.trim();
  if (!username) return;
  const msgEl = el('invite-msg');
  msgEl.style.display = 'none';

  try {
    await api(`/api/rooms/${S.room.id}/invite`, {
      method: 'POST',
      body: JSON.stringify({ username }),
    });
    msgEl.className = 'form-success';
    msgEl.textContent = `Invitation sent to ${username}`;
    msgEl.style.display = '';
    el('invite-username-input').value = '';
    setTimeout(() => { msgEl.style.display = 'none'; }, 3000);
  } catch (e) {
    msgEl.className = 'form-error';
    msgEl.textContent = e.message;
    msgEl.style.display = '';
  }
}

/* ================================================================
   USER PROFILE MODAL
================================================================ */
async function openUserProfileModal(userId) {
  const modal = el('modal-user-profile');
  modal.dataset.uid = userId;

  // Find username from members or friends
  let username = (S.members[userId]?.username) ||
    (S.friends.find(f => f.user_id === userId)?.username) || `User #${userId}`;

  el('up-username').textContent = username;
  el('up-avatar').style.background = avatarColor(username);
  el('up-avatar').textContent = avatarLetter(username);

  const status = presenceStatus(userId);
  el('up-status').textContent = presenceLabel(status);

  const isFriend = S.friends.some(f => f.user_id === userId);
  const isIgnored = (S.ignoredUsers || []).some(u => u.id === userId);

  el('up-add-friend').style.display = isFriend ? 'none' : '';
  el('up-remove-friend').style.display = isFriend ? '' : 'none';
  el('up-ban').style.display = isIgnored ? 'none' : '';
  el('up-unban').style.display = isIgnored ? '' : 'none';

  el('up-add-friend').onclick = async () => {
    try {
      await api('/api/friends/request', { method: 'POST', body: JSON.stringify({ username }) });
      toast('Friend request sent!', 'success');
    } catch (e) { toast(e.message, 'error'); }
  };

  el('up-remove-friend').onclick = async () => {
    const friend = S.friends.find(f => f.user_id === userId);
    if (friend && confirm('Remove friend?')) {
      try {
        await api(`/api/friends/${friend.user_id}`, { method: 'DELETE' });
        toast('Friend removed');
        await loadFriends();
        renderSidebar();
        closeModal('user-profile');
      } catch (e) { toast(e.message, 'error'); }
    }
  };

  el('up-ban').onclick = async () => {
    try {
      await api(`/api/users/${userId}/ban`, { method: 'POST' });
      toast('User ignored');
      await Promise.all([loadIgnoredUsers(), loadFriends()]);
      renderSidebar();
      el('up-ban').style.display = 'none';
      el('up-unban').style.display = '';
    } catch (e) { toast(e.message, 'error'); }
  };

  el('up-unban').onclick = async () => {
    try {
      await api(`/api/users/${userId}/ban`, { method: 'DELETE' });
      toast('User unignored');
      await loadIgnoredUsers();
      renderSidebar();
      el('up-unban').style.display = 'none';
      el('up-ban').style.display = '';
    } catch (e) { toast(e.message, 'error'); }
  };

  openModal('user-profile');
}
