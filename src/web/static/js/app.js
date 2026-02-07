/**
 * Calendar Bot Dashboard - JavaScript Application
 * With authentication, themes, calendar views, and Trello board functionality
 */

// =============================================================================
// CONFIGURATION & STATE
// =============================================================================

const CONFIG = {
    apiBase: '/api',
    authBase: '/api/auth',
    defaultTimezone: 'Europe/Amsterdam',
    refreshInterval: 60000,
    sessionCheckInterval: 300000, // 5 minutes
};

const STATE = {
    // Authentication
    isAuthenticated: false,
    currentUser: null,
    sessionToken: localStorage.getItem('sessionToken') || null,
    
    // Views
    currentView: 'dashboard',
    currentDate: new Date(),
    calendarView: 'month',
    miniCalendarDate: new Date(),
    events: [],
    allEvents: [],
    settings: {
        apiToken: localStorage.getItem('apiToken') || '',
        timezone: localStorage.getItem('timezone') || CONFIG.defaultTimezone,
        theme: localStorage.getItem('theme') || 'dark',
        weekStartMonday: localStorage.getItem('weekStartMonday') !== 'false',
        show24Hour: localStorage.getItem('show24Hour') !== 'false',
    },
    trello: {
        boardId: localStorage.getItem('trelloBoardId') || generateId(),
        boardTitle: localStorage.getItem('trelloBoardTitle') || 'Mijn Board',
        lists: JSON.parse(localStorage.getItem('trelloLists') || '[]'),
        currentCard: null,
        draggedCard: null,
        draggedList: null,
    },
    sharing: {
        peerId: generateId(),
        connections: new Map(),
        onlineUsers: [{ id: 'local', name: 'Jij', ip: 'Lokaal' }],
    }
};

const MONTHS_NL = [
    'Januari', 'Februari', 'Maart', 'April', 'Mei', 'Juni',
    'Juli', 'Augustus', 'September', 'Oktober', 'November', 'December'
];

const WEEKDAYS_FULL = ['Zondag', 'Maandag', 'Dinsdag', 'Woensdag', 'Donderdag', 'Vrijdag', 'Zaterdag'];
const WEEKDAYS_SHORT = ['Zo', 'Ma', 'Di', 'Wo', 'Do', 'Vr', 'Za'];

// =============================================================================
// SECURITY UTILITIES
// =============================================================================

/**
 * Escape HTML to prevent XSS attacks
 * @param {string} str - String to escape
 * @returns {string} Escaped string
 */
function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

/**
 * Escape HTML attribute value
 * @param {string} str - String to escape
 * @returns {string} Escaped string safe for attribute use
 */
function escapeAttr(str) {
    if (str === null || str === undefined) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

/**
 * Sanitize URL to prevent javascript: protocol
 * @param {string} url - URL to sanitize
 * @returns {string} Safe URL or empty string
 */
function sanitizeUrl(url) {
    if (!url) return '';
    const trimmed = url.trim().toLowerCase();
    if (trimmed.startsWith('javascript:') || trimmed.startsWith('data:') || trimmed.startsWith('vbscript:')) {
        return '';
    }
    return url;
}

// =============================================================================
// UTILITY FUNCTIONS
// =============================================================================

function generateId() {
    return 'id_' + Math.random().toString(36).substr(2, 9) + Date.now().toString(36);
}

/**
 * Get the Discord ID of the current user (used as owner_id for calendar API calls).
 * @returns {string} Discord ID or empty string
 */
function getDiscordId() {
    return STATE.currentUser?.discord_id || '';
}

/**
 * Check if the current user has a linked Discord account (calendar access).
 * @returns {boolean}
 */
function hasCalendarAccess() {
    return !!getDiscordId();
}

/**
 * Update the sidebar navigation to gray out calendar-related items
 * when the user has no Discord ID linked.
 */
function updateNavAvailability() {
    const calendarViews = ['dashboard', 'calendar', 'events'];
    const hasAccess = hasCalendarAccess();
    
    document.querySelectorAll('.nav-item').forEach(item => {
        const view = item.dataset.view;
        if (calendarViews.includes(view)) {
            item.classList.toggle('nav-disabled', !hasAccess);
            item.title = hasAccess ? '' : 'Koppel je Discord ID in Instellingen om de kalender te gebruiken';
        }
    });
    
    // Also toggle the "Nieuw Event" button
    const addEventBtn = document.getElementById('addEventBtn');
    if (addEventBtn) {
        addEventBtn.style.display = hasAccess ? 'flex' : 'none';
    }
}

function formatDate(date, options = {}) {
    const d = new Date(date);
    if (options.full) {
        return `${WEEKDAYS_FULL[d.getDay()]} ${d.getDate()} ${MONTHS_NL[d.getMonth()]} ${d.getFullYear()}`;
    }
    if (options.short) {
        return `${d.getDate()} ${MONTHS_NL[d.getMonth()].substring(0, 3)}`;
    }
    return `${d.getDate()}-${(d.getMonth() + 1).toString().padStart(2, '0')}-${d.getFullYear()}`;
}

function formatTime(date) {
    const d = new Date(date);
    if (STATE.settings.show24Hour) {
        return `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}`;
    }
    const hours = d.getHours();
    const ampm = hours >= 12 ? 'PM' : 'AM';
    const h = hours % 12 || 12;
    return `${h}:${d.getMinutes().toString().padStart(2, '0')} ${ampm}`;
}

function formatDateTime(date) {
    return `${formatDate(date, { short: true })} ${formatTime(date)}`;
}

/**
 * Format a local Date as an ISO string WITHOUT converting to UTC.
 * e.g. new Date(2026, 1, 9, 13, 30) -> "2026-02-09T13:30:00"
 * This is what the backend expects (it will localize to Europe/Amsterdam).
 */
function toLocalISOString(date) {
    const y = date.getFullYear();
    const m = (date.getMonth() + 1).toString().padStart(2, '0');
    const d = date.getDate().toString().padStart(2, '0');
    const h = date.getHours().toString().padStart(2, '0');
    const min = date.getMinutes().toString().padStart(2, '0');
    const s = date.getSeconds().toString().padStart(2, '0');
    return `${y}-${m}-${d}T${h}:${min}:${s}`;
}

/**
 * Parse a datetime string from the API (naive UTC) into a local Date.
 * The backend returns naive UTC strings like "2026-02-09T11:30:00" without Z.
 * We append Z to tell the browser it's UTC, so it converts to local time.
 */
function parseEventTime(dateStr) {
    if (!dateStr) return new Date();
    // If it already has timezone info, parse as-is
    if (dateStr.endsWith('Z') || dateStr.includes('+') || dateStr.includes('-', 10)) {
        return new Date(dateStr);
    }
    // Append Z to interpret as UTC, browser will convert to local display
    return new Date(dateStr + 'Z');
}

function getEventColor(event) {
    return event.color || '#6366f1';
}

function getStartOfWeek(date) {
    const d = new Date(date);
    const day = d.getDay();
    const diff = d.getDate() - day + (STATE.settings.weekStartMonday ? (day === 0 ? -6 : 1) : 0);
    d.setDate(diff);
    d.setHours(0, 0, 0, 0);
    return d;
}

function isSameDay(date1, date2) {
    const d1 = new Date(date1);
    const d2 = new Date(date2);
    return d1.getFullYear() === d2.getFullYear() &&
           d1.getMonth() === d2.getMonth() &&
           d1.getDate() === d2.getDate();
}

function saveTrelloState() {
    localStorage.setItem('trelloBoardId', STATE.trello.boardId);
    localStorage.setItem('trelloBoardTitle', STATE.trello.boardTitle);
    localStorage.setItem('trelloLists', JSON.stringify(STATE.trello.lists));
    broadcastTrelloUpdate();
}

// =============================================================================
// AUTHENTICATION FUNCTIONS
// =============================================================================

async function authRequest(endpoint, options = {}) {
    const headers = { 'Content-Type': 'application/json' };
    if (STATE.sessionToken) {
        headers['Authorization'] = `Bearer ${STATE.sessionToken}`;
    }

    try {
        const response = await fetch(`${CONFIG.authBase}${endpoint}`, {
            ...options,
            headers: { ...headers, ...options.headers },
        });

        // Try to parse JSON, but handle cases where response is not JSON
        let data;
        const contentType = response.headers.get('content-type');
        if (contentType && contentType.includes('application/json')) {
            data = await response.json();
        } else {
            const text = await response.text();
            data = { detail: text || `HTTP ${response.status}` };
        }
        
        if (!response.ok) {
            throw new Error(data.detail || data.message || `HTTP ${response.status}`);
        }
        
        return data;
    } catch (error) {
        console.error('Auth Error:', error);
        // If it's a network error, provide a friendly message
        if (error.message === 'Failed to fetch') {
            throw new Error('Kan geen verbinding maken met de server. Controleer of de API actief is.');
        }
        throw error;
    }
}

async function login(emailOrUsername, password, remember = false) {
    try {
        console.log('Attempting login for:', emailOrUsername);
        const data = await authRequest('/login', {
            method: 'POST',
            body: JSON.stringify({ 
                email_or_username: emailOrUsername, 
                password: password 
            }),
        });

        console.log('Login response:', data);

        if (data.token) {
            STATE.sessionToken = data.token;
            STATE.currentUser = data.user;
            STATE.isAuthenticated = true;
            
            if (remember) {
                localStorage.setItem('sessionToken', data.token);
            } else {
                sessionStorage.setItem('sessionToken', data.token);
            }
            
            // Apply user preferences
            if (data.user.theme) {
                STATE.settings.theme = data.user.theme;
                applyTheme();
            }
            if (data.user.timezone) {
                STATE.settings.timezone = data.user.timezone;
            }
            
            showMainApp();
            updateUserDisplay();
            updateNavAvailability();
            initEventListeners();
            initSharing();
            initWebSocket();
            
            // If no Discord ID linked, go straight to Trello
            if (!data.user.discord_id) {
                switchView('trello');
            }
            
            showToast('Succesvol ingelogd!', 'success');
            return true;
        }
        
        return false;
    } catch (error) {
        console.error('Login error:', error);
        showToast(error.message, 'error');
        return false;
    }
}

async function register(email, username, password, displayName = null, discordId = null) {
    try {
        console.log('Attempting registration for:', username);
        const body = { email, username, password, display_name: displayName };
        if (discordId && discordId.trim()) {
            body.discord_id = discordId.trim();
        }
        const data = await authRequest('/register', {
            method: 'POST',
            body: JSON.stringify(body),
        });

        console.log('Register response:', data);

        if (data.user) {
            showToast('Account aangemaakt! Je kunt nu inloggen.', 'success');
            showLoginForm();
            return true;
        }
        
        return false;
    } catch (error) {
        console.error('Registration error:', error);
        showToast(error.message, 'error');
        return false;
    }
}

async function logout() {
    try {
        if (STATE.sessionToken) {
            await authRequest('/logout', {
                method: 'POST',
            });
        }
    } catch (error) {
        console.error('Logout error:', error);
    } finally {
        STATE.sessionToken = null;
        STATE.currentUser = null;
        STATE.isAuthenticated = false;
        localStorage.removeItem('sessionToken');
        sessionStorage.removeItem('sessionToken');
        showAuthScreen();
        showToast('Uitgelogd', 'success');
    }
}

async function validateSession() {
    const token = STATE.sessionToken || localStorage.getItem('sessionToken') || sessionStorage.getItem('sessionToken');
    
    if (!token) {
        return false;
    }
    
    STATE.sessionToken = token;
    
    try {
        const data = await authRequest('/validate', {
            method: 'POST',
        });

        if (data.valid && data.user) {
            STATE.currentUser = data.user;
            STATE.isAuthenticated = true;
            
            // Apply user preferences
            if (data.user.theme) {
                STATE.settings.theme = data.user.theme;
                applyTheme();
            }
            
            return true;
        }
        
        return false;
    } catch (error) {
        console.error('Session validation failed:', error);
        STATE.sessionToken = null;
        localStorage.removeItem('sessionToken');
        sessionStorage.removeItem('sessionToken');
        return false;
    }
}

async function changePassword(currentPassword, newPassword) {
    try {
        const data = await authRequest('/change-password', {
            method: 'POST',
            body: JSON.stringify({
                current_password: currentPassword,
                new_password: newPassword,
            }),
        });

        if (data.success) {
            showToast('Wachtwoord gewijzigd!', 'success');
            document.getElementById('changePasswordModal').classList.remove('active');
            return true;
        }
        
        return false;
    } catch (error) {
        showToast(error.message, 'error');
        return false;
    }
}

async function requestPasswordReset(email) {
    try {
        const data = await authRequest('/forgot-password', {
            method: 'POST',
            body: JSON.stringify({ email }),
        });

        showToast(data.message || 'Als dit email bekend is, ontvang je een reset link.', 'success');
        showLoginForm();
        return true;
    } catch (error) {
        showToast(error.message, 'error');
        return false;
    }
}

async function updateProfile(updates) {
    try {
        const data = await authRequest('/profile', {
            method: 'PUT',
            body: JSON.stringify(updates),
        });

        if (data.user) {
            STATE.currentUser = data.user;
            updateUserDisplay();
            showToast('Profiel bijgewerkt!', 'success');
            return true;
        }
        
        return false;
    } catch (error) {
        showToast(error.message, 'error');
        return false;
    }
}

async function getUserSessions() {
    try {
        const data = await authRequest('/sessions', {
            method: 'GET',
        });
        return data.sessions || [];
    } catch (error) {
        console.error('Failed to get sessions:', error);
        return [];
    }
}

async function revokeSession(sessionId) {
    try {
        await authRequest(`/sessions/${sessionId}`, {
            method: 'DELETE',
        });
        showToast('Sessie beëindigd', 'success');
        await renderSessions();
        return true;
    } catch (error) {
        showToast(error.message, 'error');
        return false;
    }
}

async function logoutAllSessions() {
    try {
        await authRequest('/sessions/all', {
            method: 'DELETE',
        });
        showToast('Alle sessies beëindigd', 'success');
        logout();
        return true;
    } catch (error) {
        showToast(error.message, 'error');
        return false;
    }
}

// Password strength checker
function checkPasswordStrength(password) {
    let strength = 0;
    
    if (password.length >= 8) strength++;
    if (password.length >= 12) strength++;
    if (/[a-z]/.test(password)) strength++;
    if (/[A-Z]/.test(password)) strength++;
    if (/[0-9]/.test(password)) strength++;
    if (/[^a-zA-Z0-9]/.test(password)) strength++;
    
    if (strength <= 2) return { level: 'weak', text: 'Zwak' };
    if (strength <= 3) return { level: 'fair', text: 'Redelijk' };
    if (strength <= 4) return { level: 'good', text: 'Goed' };
    return { level: 'strong', text: 'Sterk' };
}

function updatePasswordStrength(inputId, strengthId) {
    const password = document.getElementById(inputId).value;
    const strengthEl = document.getElementById(strengthId);
    
    if (!strengthEl) return;
    
    if (password.length === 0) {
        strengthEl.removeAttribute('data-strength');
        strengthEl.querySelector('.strength-text').textContent = '';
        return;
    }
    
    const { level, text } = checkPasswordStrength(password);
    strengthEl.setAttribute('data-strength', level);
    strengthEl.querySelector('.strength-text').textContent = text;
}

// UI State functions
function showAuthScreen() {
    document.getElementById('authContainer').classList.remove('hidden');
    document.getElementById('mainApp').classList.add('hidden');
    // Reset to login form and clear all fields
    showLoginForm();
    document.querySelectorAll('.auth-form input').forEach(input => {
        if (input.type !== 'checkbox') input.value = '';
        else input.checked = false;
    });
}

function showMainApp() {
    document.getElementById('authContainer').classList.add('hidden');
    document.getElementById('mainApp').classList.remove('hidden');
    refreshCurrentView();
}

function showLoginForm() {
    document.getElementById('loginForm').classList.remove('hidden');
    document.getElementById('registerForm').classList.add('hidden');
    document.getElementById('forgotPasswordForm').classList.add('hidden');
}

function showRegisterForm() {
    document.getElementById('loginForm').classList.add('hidden');
    document.getElementById('registerForm').classList.remove('hidden');
    document.getElementById('forgotPasswordForm').classList.add('hidden');
}

function showForgotPasswordForm() {
    document.getElementById('loginForm').classList.add('hidden');
    document.getElementById('registerForm').classList.add('hidden');
    document.getElementById('forgotPasswordForm').classList.remove('hidden');
}

async function renderSessions() {
    const container = document.getElementById('sessionsList');
    if (!container) return;
    
    const sessions = await getUserSessions();
    
    if (sessions.length === 0) {
        container.innerHTML = '<p class="empty-state">Geen actieve sessies</p>';
        return;
    }
    
    container.innerHTML = sessions.map(session => {
        const isCurrent = session.is_current;
        const lastActivity = session.last_activity ? new Date(session.last_activity).toLocaleString('nl-NL') : 'Onbekend';
        
        return `
            <div class="session-item">
                <div class="session-info">
                    <span class="session-device">${session.user_agent || 'Onbekend apparaat'}</span>
                    <div class="session-details">
                        <span>IP: ${session.ip_address || 'Onbekend'}</span>
                        <span>Laatst actief: ${lastActivity}</span>
                        ${isCurrent ? '<span class="session-current">• Huidige sessie</span>' : ''}
                    </div>
                </div>
                ${!isCurrent ? `<button class="btn btn-sm btn-outline" onclick="revokeSession('${session.id}')">Beëindigen</button>` : ''}
            </div>
        `;
    }).join('');
}

// =============================================================================
// API FUNCTIONS
// =============================================================================

async function apiRequest(endpoint, options = {}) {
    const headers = { 'Content-Type': 'application/json' };
    if (STATE.settings.apiToken) {
        headers['X-API-Token'] = STATE.settings.apiToken;
    }

    const url = new URL(endpoint, window.location.origin);
    if (options.params) {
        Object.entries(options.params).forEach(([key, value]) => {
            if (value !== undefined && value !== null) {
                url.searchParams.append(key, value);
            }
        });
    }

    try {
        const response = await fetch(url, {
            ...options,
            headers: { ...headers, ...options.headers },
        });

        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.detail || `HTTP ${response.status}`);
        }
        return await response.json();
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

async function fetchEvents(start, end) {
    if (!getDiscordId()) return [];
    try {
        const result = await apiRequest(`${CONFIG.apiBase}/events`, {
            params: {
                owner_id: getDiscordId(),
                start: toLocalISOString(start),
                end: toLocalISOString(end),
                limit: 500,
            }
        });
        return result.events || [];
    } catch (error) {
        showToast('Kon events niet laden: ' + error.message, 'error');
        return [];
    }
}

async function fetchAllEvents() {
    const now = new Date();
    const start = new Date(now.getFullYear(), 0, 1);
    const end = new Date(now.getFullYear() + 1, 11, 31);
    STATE.allEvents = await fetchEvents(start, end);
    return STATE.allEvents;
}

async function createEvent(eventData) {
    return await apiRequest(`${CONFIG.apiBase}/events`, {
        method: 'POST',
        body: JSON.stringify(eventData),
        params: { owner_id: getDiscordId() }
    });
}

async function updateEvent(eventId, eventData) {
    return await apiRequest(`${CONFIG.apiBase}/events/${eventId}`, {
        method: 'PUT',
        body: JSON.stringify(eventData),
        params: { owner_id: getDiscordId() }
    });
}

async function deleteEventApi(eventId) {
    return await apiRequest(`${CONFIG.apiBase}/events/${eventId}`, {
        method: 'DELETE',
        params: { owner_id: getDiscordId() }
    });
}

// =============================================================================
// UI COMPONENTS
// =============================================================================

function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;

    const icons = {
        success: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>',
        error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
        warning: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    };

    toast.innerHTML = `
        <span class="toast-icon">${icons[type] || icons.success}</span>
        <span class="toast-message">${message}</span>
        <button class="btn-icon toast-close">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
            </svg>
        </button>
    `;

    toast.querySelector('.toast-close').addEventListener('click', () => toast.remove());
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 5000);
}

function renderEventItem(event) {
    const startDate = parseEventTime(event.start_time);
    const color = getEventColor(event);
    
    // Escape user-provided content
    const title = escapeHtml(event.title);
    const location = event.location ? escapeHtml(event.location) : '';
    const safeId = escapeAttr(event.id);

    return `
        <div class="event-item" data-event-id="${safeId}">
            <div class="event-color" style="background: ${escapeAttr(color)}"></div>
            <div class="event-content">
                <div class="event-title">${title}</div>
                <div class="event-meta">
                    <span class="event-date">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/>
                        </svg>
                        ${formatDateTime(startDate)}
                    </span>
                    ${location ? `<span class="event-location"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0118 0z"/><circle cx="12" cy="10" r="3"/></svg>${location}</span>` : ''}
                </div>
            </div>
        </div>
    `;
}

function renderEventCard(event) {
    const startDate = parseEventTime(event.start_time);
    const endDate = parseEventTime(event.end_time);
    const color = getEventColor(event);
    
    // Escape user-provided content
    const title = escapeHtml(event.title);
    const location = event.location ? escapeHtml(event.location) : '';
    const safeId = escapeAttr(event.id);
    const tags = (event.tags || []).map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('');

    return `
        <div class="event-card" data-event-id="${safeId}">
            <div class="event-card-header">
                <div class="event-card-color" style="background: ${escapeAttr(color)}"></div>
                <div class="event-card-title">${title}</div>
            </div>
            <div class="event-card-body">
                <div class="event-card-info"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/></svg>${formatDate(startDate, { short: true })}</div>
                <div class="event-card-info"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>${formatTime(startDate)} - ${formatTime(endDate)}</div>
                ${location ? `<div class="event-card-info"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0118 0z"/><circle cx="12" cy="10" r="3"/></svg>${location}</div>` : ''}
                ${tags ? `<div class="event-card-tags">${tags}</div>` : ''}
            </div>
        </div>
    `;
}

// =============================================================================
// DASHBOARD RENDERER
// =============================================================================

async function renderDashboard() {
    const now = new Date();
    const startOfMonth = new Date(now.getFullYear(), now.getMonth(), 1);
    const endOfMonth = new Date(now.getFullYear(), now.getMonth() + 1, 0, 23, 59, 59);

    // Fetch events for the current month (for "this month" stat)
    const monthEvents = await fetchEvents(startOfMonth, endOfMonth);
    STATE.events = monthEvents;

    // Fetch all events for mini calendar and upcoming count
    await fetchAllEvents();

    // "Events deze maand" = all events in the current month
    document.getElementById('statEvents').textContent = monthEvents.length;
    
    // "Komende events" = all future events from allEvents (not just this month)
    const allUpcoming = STATE.allEvents.filter(e => parseEventTime(e.start_time) > now);
    document.getElementById('statUpcoming').textContent = allUpcoming.length;
    document.getElementById('statReminders').textContent = '-';
    document.getElementById('statShared').textContent = '-';

    // Upcoming events list (from all events, not just this month)
    const upcomingList = document.getElementById('upcomingEventsList');
    const upcoming = allUpcoming.sort((a, b) => new Date(a.start_time) - new Date(b.start_time)).slice(0, 10);

    if (upcoming.length === 0) {
        upcomingList.innerHTML = `<div class="empty-state"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg><p>Geen komende events</p></div>`;
    } else {
        upcomingList.innerHTML = upcoming.map(renderEventItem).join('');
    }

    renderMiniCalendar();
    renderTodayTimeline(STATE.allEvents);
    document.getElementById('todayDate').textContent = formatDate(now, { full: true });
}

function renderMiniCalendar() {
    const date = STATE.miniCalendarDate;
    const year = date.getFullYear();
    const month = date.getMonth();

    document.getElementById('miniCalendarMonth').textContent = `${MONTHS_NL[month]} ${year}`;

    const grid = document.getElementById('miniCalendarGrid');
    const firstDay = new Date(year, month, 1);
    const lastDay = new Date(year, month + 1, 0);
    const startDay = (firstDay.getDay() + 6) % 7;

    let html = ['Ma', 'Di', 'Wo', 'Do', 'Vr', 'Za', 'Zo'].map(d => `<span class="day-header">${d}</span>`).join('');

    const prevMonth = new Date(year, month, 0);
    for (let i = startDay - 1; i >= 0; i--) {
        const day = prevMonth.getDate() - i;
        const pm = prevMonth.getMonth() + 1;
        const py = prevMonth.getFullYear();
        const dateStr = `${py}-${pm.toString().padStart(2,'0')}-${day.toString().padStart(2,'0')}`;
        html += `<span class="day other-month" data-date="${dateStr}">${day}</span>`;
    }

    const today = new Date();
    
    // Check events from allEvents (all months) not just current month
    const eventDays = new Set(STATE.allEvents.filter(e => { 
        const d = parseEventTime(e.start_time); 
        return d.getMonth() === month && d.getFullYear() === year; 
    }).map(e => parseEventTime(e.start_time).getDate()));

    for (let day = 1; day <= lastDay.getDate(); day++) {
        const isToday = day === today.getDate() && month === today.getMonth() && year === today.getFullYear();
        const hasEvents = eventDays.has(day);
        const classes = ['day'];
        if (isToday) classes.push('today');
        if (hasEvents) classes.push('has-events');
        html += `<span class="${classes.join(' ')}" data-date="${year}-${(month+1).toString().padStart(2,'0')}-${day.toString().padStart(2,'0')}">${day}</span>`;
    }

    const totalCells = startDay + lastDay.getDate();
    const remaining = totalCells % 7 === 0 ? 0 : 7 - (totalCells % 7);
    for (let i = 1; i <= remaining; i++) {
        html += `<span class="day other-month">${i}</span>`;
    }

    grid.innerHTML = html;
}

function renderTodayTimeline(events) {
    const timeline = document.getElementById('todayTimeline');
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const tomorrow = new Date(today);
    tomorrow.setDate(tomorrow.getDate() + 1);

    const todayEvents = events.filter(e => { const start = parseEventTime(e.start_time); return start >= today && start < tomorrow; }).sort((a, b) => new Date(a.start_time) - new Date(b.start_time));

    if (todayEvents.length === 0) {
        timeline.innerHTML = `<div class="empty-state"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg><p>Geen events vandaag</p></div>`;
        return;
    }

    timeline.innerHTML = todayEvents.map(event => `
        <div class="timeline-item" data-event-id="${event.id}">
            <span class="timeline-time">${formatTime(event.start_time)}</span>
            <div class="timeline-content" style="border-color: ${getEventColor(event)}">
                <div class="timeline-title">${event.title}</div>
                ${event.location ? `<div class="timeline-desc">${event.location}</div>` : ''}
            </div>
        </div>
    `).join('');
}

// =============================================================================
// CALENDAR RENDERERS (Fixed Month/Week/Day views)
// =============================================================================

async function renderCalendar() {
    const view = STATE.calendarView;
    
    // Hide all views first
    document.getElementById('calendarMonthView').style.display = 'none';
    document.getElementById('calendarWeekView').style.display = 'none';
    document.getElementById('calendarDayView').style.display = 'none';
    
    switch(view) {
        case 'month':
            document.getElementById('calendarMonthView').style.display = 'block';
            await renderMonthView();
            break;
        case 'week':
            document.getElementById('calendarWeekView').style.display = 'block';
            await renderWeekView();
            break;
        case 'day':
            document.getElementById('calendarDayView').style.display = 'block';
            await renderDayView();
            break;
    }
}

async function renderMonthView() {
    const date = STATE.currentDate;
    const year = date.getFullYear();
    const month = date.getMonth();

    document.getElementById('calendarTitle').textContent = `${MONTHS_NL[month]} ${year}`;

    const events = await fetchEvents(new Date(year, month - 1, 1), new Date(year, month + 2, 0));

    const eventsByDate = {};
    events.forEach(event => {
        const dateKey = parseEventTime(event.start_time).toDateString();
        if (!eventsByDate[dateKey]) eventsByDate[dateKey] = [];
        eventsByDate[dateKey].push(event);
    });

    const grid = document.getElementById('calendarDays');
    const firstDay = new Date(year, month, 1);
    const lastDay = new Date(year, month + 1, 0);
    const startDay = (firstDay.getDay() + 6) % 7;

    let html = '';

    const prevMonth = new Date(year, month, 0);
    for (let i = startDay - 1; i >= 0; i--) {
        const day = prevMonth.getDate() - i;
        const dateKey = new Date(year, month - 1, day).toDateString();
        html += renderCalendarDay(day, true, false, eventsByDate[dateKey] || [], new Date(year, month - 1, day));
    }

    const today = new Date();
    for (let day = 1; day <= lastDay.getDate(); day++) {
        const dateKey = new Date(year, month, day).toDateString();
        const isToday = day === today.getDate() && month === today.getMonth() && year === today.getFullYear();
        html += renderCalendarDay(day, false, isToday, eventsByDate[dateKey] || [], new Date(year, month, day));
    }

    const totalCells = startDay + lastDay.getDate();
    const rows = Math.ceil(totalCells / 7);
    const remaining = rows * 7 - totalCells;
    for (let i = 1; i <= remaining; i++) {
        const dateKey = new Date(year, month + 1, i).toDateString();
        html += renderCalendarDay(i, true, false, eventsByDate[dateKey] || [], new Date(year, month + 1, i));
    }

    grid.innerHTML = html;
}

function renderCalendarDay(day, isOtherMonth, isToday, events, date) {
    const classes = ['calendar-day'];
    if (isOtherMonth) classes.push('other-month');
    if (isToday) classes.push('today');

    const eventsHtml = events.slice(0, 3).map(event => {
        const safeId = escapeAttr(event.id);
        const safeTitle = escapeHtml(event.title || 'Zonder titel');
        const safeColor = escapeAttr(getEventColor(event));
        return `<div class="day-event" style="background: ${safeColor}" data-event-id="${safeId}">${safeTitle}</div>`;
    }).join('');
    const moreCount = events.length - 3;

    return `
        <div class="${classes.join(' ')}" data-date="${date.toISOString().split('T')[0]}">
            <span class="day-number">${day}</span>
            <div class="day-events">${eventsHtml}${moreCount > 0 ? `<span class="day-event-more">+${moreCount} meer</span>` : ''}</div>
        </div>
    `;
}

async function renderWeekView() {
    const date = STATE.currentDate;
    const startOfWeek = getStartOfWeek(date);
    const endOfWeek = new Date(startOfWeek);
    endOfWeek.setDate(endOfWeek.getDate() + 7);

    // Update title
    const weekNum = Math.ceil((((date - new Date(date.getFullYear(), 0, 1)) / 86400000) + 1) / 7);
    document.getElementById('calendarTitle').textContent = `Week ${weekNum} - ${MONTHS_NL[date.getMonth()]} ${date.getFullYear()}`;

    const events = await fetchEvents(startOfWeek, endOfWeek);

    // Render week header
    const weekHeader = document.getElementById('weekHeader');
    let headerHtml = '<div class="week-time-header"></div>';
    const today = new Date();
    
    for (let i = 0; i < 7; i++) {
        const dayDate = new Date(startOfWeek);
        dayDate.setDate(dayDate.getDate() + i);
        const isToday = isSameDay(dayDate, today);
        const dayIndex = STATE.settings.weekStartMonday ? (i + 1) % 7 : i;
        headerHtml += `
            <div class="week-day-header ${isToday ? 'today' : ''}">
                <span class="week-day-name">${WEEKDAYS_SHORT[dayDate.getDay()]}</span>
                <span class="week-day-number">${dayDate.getDate()}</span>
            </div>
        `;
    }
    weekHeader.innerHTML = headerHtml;

    // Render time column
    const timeColumn = document.getElementById('weekTimeColumn');
    let timeHtml = '';
    for (let hour = 0; hour < 24; hour++) {
        timeHtml += `<div class="time-slot">${hour.toString().padStart(2, '0')}:00</div>`;
    }
    timeColumn.innerHTML = timeHtml;

    // Render week grid
    const weekGrid = document.getElementById('weekGrid');
    let gridHtml = '';
    
    for (let i = 0; i < 7; i++) {
        const dayDate = new Date(startOfWeek);
        dayDate.setDate(dayDate.getDate() + i);
        const isToday = isSameDay(dayDate, today);
        
        const dayEvents = events.filter(e => isSameDay(parseEventTime(e.start_time), dayDate));
        
        gridHtml += `<div class="week-day-column ${isToday ? 'today' : ''}" data-date="${dayDate.toISOString().split('T')[0]}">`;
        
        for (let hour = 0; hour < 24; hour++) {
            gridHtml += `<div class="week-hour-cell" data-hour="${hour}"></div>`;
        }
        
        // Add events
        dayEvents.forEach(event => {
            const startTime = parseEventTime(event.start_time);
            const endTime = parseEventTime(event.end_time);
            const startHour = startTime.getHours() + startTime.getMinutes() / 60;
            const duration = (endTime - startTime) / (1000 * 60 * 60);
            const top = startHour * 60;
            const height = Math.max(duration * 60, 20);
            
            gridHtml += `
                <div class="week-event" style="top: ${top}px; height: ${height}px; background: ${escapeAttr(getEventColor(event))}" data-event-id="${escapeAttr(event.id)}">
                    <div class="week-event-title">${escapeHtml(event.title || 'Zonder titel')}</div>
                    <div class="week-event-time">${formatTime(startTime)}</div>
                </div>
            `;
        });
        
        gridHtml += '</div>';
    }
    
    weekGrid.innerHTML = gridHtml;
}

async function renderDayView() {
    const date = STATE.currentDate;
    const startOfDay = new Date(date);
    startOfDay.setHours(0, 0, 0, 0);
    const endOfDay = new Date(date);
    endOfDay.setHours(23, 59, 59, 999);

    document.getElementById('calendarTitle').textContent = formatDate(date, { full: true });

    const events = await fetchEvents(startOfDay, endOfDay);

    // Render day header
    const dayHeader = document.getElementById('dayHeader');
    const today = new Date();
    const isToday = isSameDay(date, today);
    dayHeader.innerHTML = `
        <div class="day-header-content ${isToday ? 'today' : ''}">
            <span class="day-header-name">${WEEKDAYS_FULL[date.getDay()]}</span>
            <span class="day-header-date">${date.getDate()} ${MONTHS_NL[date.getMonth()]}</span>
        </div>
    `;

    // Render time column
    const timeColumn = document.getElementById('dayTimeColumn');
    let timeHtml = '';
    for (let hour = 0; hour < 24; hour++) {
        timeHtml += `<div class="time-slot">${hour.toString().padStart(2, '0')}:00</div>`;
    }
    timeColumn.innerHTML = timeHtml;

    // Render day grid
    const dayGrid = document.getElementById('dayGrid');
    let gridHtml = `<div class="day-column" data-date="${date.toISOString().split('T')[0]}">`;
    
    for (let hour = 0; hour < 24; hour++) {
        gridHtml += `<div class="day-hour-cell" data-hour="${hour}"></div>`;
    }
    
    // Add events
    events.forEach(event => {
        const startTime = parseEventTime(event.start_time);
        const endTime = parseEventTime(event.end_time);
        const startHour = startTime.getHours() + startTime.getMinutes() / 60;
        const duration = (endTime - startTime) / (1000 * 60 * 60);
        const top = startHour * 60;
        const height = Math.max(duration * 60, 30);
        
        gridHtml += `
            <div class="day-event" style="top: ${top}px; height: ${height}px; background: ${escapeAttr(getEventColor(event))}" data-event-id="${escapeAttr(event.id)}">
                <div class="day-event-title">${escapeHtml(event.title || 'Zonder titel')}</div>
                <div class="day-event-time">${formatTime(startTime)} - ${formatTime(endTime)}</div>
                ${event.location ? `<div class="day-event-location">${escapeHtml(event.location)}</div>` : ''}
            </div>
        `;
    });
    
    gridHtml += '</div>';
    dayGrid.innerHTML = gridHtml;
}

// =============================================================================
// EVENTS VIEW RENDERER
// =============================================================================

async function renderEvents() {
    const container = document.getElementById('eventsContainer');
    container.innerHTML = '<div class="loading-spinner"></div>';

    const now = new Date();
    const events = await fetchEvents(new Date(now.getFullYear() - 1, 0, 1), new Date(now.getFullYear() + 1, 11, 31));

    const filter = document.getElementById('eventFilter').value;
    let filtered = events;

    if (filter === 'upcoming') filtered = events.filter(e => parseEventTime(e.start_time) > now);
    else if (filter === 'past') filtered = events.filter(e => parseEventTime(e.start_time) < now);
    else if (filter === 'recurring') filtered = events.filter(e => e.rrule);

    filtered.sort((a, b) => new Date(a.start_time) - new Date(b.start_time));

    if (filtered.length === 0) {
        container.innerHTML = `<div class="empty-state"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg><p>Geen events gevonden</p></div>`;
        return;
    }

    container.innerHTML = filtered.map(renderEventCard).join('');
}

// =============================================================================
// TRELLO BOARD
// =============================================================================

function renderTrelloBoard() {
    const board = document.getElementById('trelloBoard');
    document.getElementById('boardTitle').textContent = STATE.trello.boardTitle;
    document.getElementById('onlineCount').textContent = `${STATE.sharing.onlineUsers.length} online`;
    
    if (STATE.trello.lists.length === 0) {
        // Add default lists
        STATE.trello.lists = [
            { id: generateId(), title: 'Te Doen', cards: [] },
            { id: generateId(), title: 'Bezig', cards: [] },
            { id: generateId(), title: 'Klaar', cards: [] }
        ];
        saveTrelloState();
    }
    
    let html = '';
    STATE.trello.lists.forEach((list, listIndex) => {
        html += renderTrelloList(list, listIndex);
    });
    
    // Add "Add List" placeholder
    html += `
        <div class="trello-list-add" id="addListPlaceholder">
            <button class="add-list-btn" id="showAddListForm">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="12" y1="5" x2="12" y2="19"/>
                    <line x1="5" y1="12" x2="19" y2="12"/>
                </svg>
                Lijst toevoegen
            </button>
            <div class="add-list-form" id="addListForm" style="display: none;">
                <input type="text" id="newListTitle" placeholder="Lijst naam...">
                <div class="add-list-actions">
                    <button class="btn btn-primary btn-sm" id="confirmAddList">Toevoegen</button>
                    <button class="btn btn-ghost btn-sm" id="cancelAddList">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
                        </svg>
                    </button>
                </div>
            </div>
        </div>
    `;
    
    board.innerHTML = html;
    initTrelloDragDrop();
    initTrelloEventListeners();
}

function renderTrelloList(list, listIndex) {
    const cardsHtml = list.cards.map((card, cardIndex) => renderTrelloCard(card, listIndex, cardIndex)).join('');
    
    return `
        <div class="trello-list" data-list-id="${list.id}" data-list-index="${listIndex}" draggable="true">
            <div class="trello-list-header">
                <h3 class="trello-list-title" contenteditable="true" data-list-index="${listIndex}">${list.title}</h3>
                <button class="btn-icon trello-list-menu" data-list-index="${listIndex}">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <circle cx="12" cy="12" r="1"/><circle cx="12" cy="5" r="1"/><circle cx="12" cy="19" r="1"/>
                    </svg>
                </button>
            </div>
            <div class="trello-list-cards" data-list-index="${listIndex}">
                ${cardsHtml}
            </div>
            <div class="trello-list-footer">
                <button class="add-card-btn" data-list-index="${listIndex}">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <line x1="12" y1="5" x2="12" y2="19"/>
                        <line x1="5" y1="12" x2="19" y2="12"/>
                    </svg>
                    Kaart toevoegen
                </button>
                <div class="add-card-form" data-list-index="${listIndex}" style="display: none;">
                    <textarea class="add-card-input" placeholder="Voer een titel in voor deze kaart..."></textarea>
                    <div class="add-card-actions">
                        <button class="btn btn-primary btn-sm confirm-add-card">Toevoegen</button>
                        <button class="btn btn-ghost btn-sm cancel-add-card">
                            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
                            </svg>
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `;
}

function renderTrelloCard(card, listIndex, cardIndex) {
    const labelsHtml = (card.labels || []).map(color => `<span class="card-label" style="background: ${color}"></span>`).join('');
    const hasChecklist = card.checklist && card.checklist.length > 0;
    const checklistDone = hasChecklist ? card.checklist.filter(item => item.done).length : 0;
    const checklistTotal = hasChecklist ? card.checklist.length : 0;
    
    let badgesHtml = '';
    if (hasChecklist) {
        badgesHtml += `<span class="card-badge"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 11-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>${checklistDone}/${checklistTotal}</span>`;
    }
    if (card.description) {
        badgesHtml += `<span class="card-badge"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="21" y1="10" x2="3" y2="10"/><line x1="21" y1="6" x2="3" y2="6"/><line x1="21" y1="14" x2="3" y2="14"/><line x1="21" y1="18" x2="3" y2="18"/></svg></span>`;
    }
    if (card.comments && card.comments.length > 0) {
        badgesHtml += `<span class="card-badge"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>${card.comments.length}</span>`;
    }
    if (card.deadline) {
        const deadline = new Date(card.deadline);
        const isOverdue = deadline < new Date();
        badgesHtml += `<span class="card-badge ${isOverdue ? 'overdue' : ''}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>${formatDate(deadline, { short: true })}</span>`;
    }
    
    return `
        <div class="trello-card" data-card-id="${card.id}" data-list-index="${listIndex}" data-card-index="${cardIndex}" draggable="true">
            ${labelsHtml ? `<div class="card-labels">${labelsHtml}</div>` : ''}
            <div class="card-title">${card.title}</div>
            ${badgesHtml ? `<div class="card-badges">${badgesHtml}</div>` : ''}
        </div>
    `;
}

function initTrelloDragDrop() {
    // Card drag and drop
    document.querySelectorAll('.trello-card').forEach(card => {
        card.addEventListener('dragstart', handleCardDragStart);
        card.addEventListener('dragend', handleCardDragEnd);
    });
    
    document.querySelectorAll('.trello-list-cards').forEach(list => {
        list.addEventListener('dragover', handleCardDragOver);
        list.addEventListener('drop', handleCardDrop);
        list.addEventListener('dragenter', handleCardDragEnter);
        list.addEventListener('dragleave', handleCardDragLeave);
    });
    
    // List drag and drop
    document.querySelectorAll('.trello-list').forEach(list => {
        list.addEventListener('dragstart', handleListDragStart);
        list.addEventListener('dragend', handleListDragEnd);
    });
    
    const board = document.getElementById('trelloBoard');
    board.addEventListener('dragover', handleListDragOver);
    board.addEventListener('drop', handleListDrop);
}

function handleCardDragStart(e) {
    STATE.trello.draggedCard = e.target;
    e.target.classList.add('dragging');
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', e.target.dataset.cardId);
}

function handleCardDragEnd(e) {
    e.target.classList.remove('dragging');
    document.querySelectorAll('.trello-list-cards').forEach(list => {
        list.classList.remove('drag-over');
    });
    STATE.trello.draggedCard = null;
}

function handleCardDragOver(e) {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
}

function handleCardDragEnter(e) {
    e.currentTarget.classList.add('drag-over');
}

function handleCardDragLeave(e) {
    e.currentTarget.classList.remove('drag-over');
}

function handleCardDrop(e) {
    e.preventDefault();
    e.currentTarget.classList.remove('drag-over');
    
    const draggedCard = STATE.trello.draggedCard;
    if (!draggedCard) return;
    
    const sourceListIndex = parseInt(draggedCard.dataset.listIndex);
    const sourceCardIndex = parseInt(draggedCard.dataset.cardIndex);
    const targetListIndex = parseInt(e.currentTarget.dataset.listIndex);
    
    // Get the card data
    const card = STATE.trello.lists[sourceListIndex].cards[sourceCardIndex];
    
    // Remove from source
    STATE.trello.lists[sourceListIndex].cards.splice(sourceCardIndex, 1);
    
    // Add to target
    const targetCards = e.currentTarget.children;
    let insertIndex = STATE.trello.lists[targetListIndex].cards.length;
    
    // Find insert position based on mouse position
    for (let i = 0; i < targetCards.length; i++) {
        const rect = targetCards[i].getBoundingClientRect();
        if (e.clientY < rect.top + rect.height / 2) {
            insertIndex = i;
            break;
        }
    }
    
    STATE.trello.lists[targetListIndex].cards.splice(insertIndex, 0, card);
    
    saveTrelloState();
    renderTrelloBoard();
}

function handleListDragStart(e) {
    if (e.target.classList.contains('trello-card')) return;
    STATE.trello.draggedList = e.target;
    e.target.classList.add('list-dragging');
    e.dataTransfer.effectAllowed = 'move';
}

function handleListDragEnd(e) {
    e.target.classList.remove('list-dragging');
    STATE.trello.draggedList = null;
}

function handleListDragOver(e) {
    e.preventDefault();
    if (!STATE.trello.draggedList) return;
    
    const lists = [...document.querySelectorAll('.trello-list')];
    const draggedIndex = lists.indexOf(STATE.trello.draggedList);
    
    lists.forEach((list, index) => {
        if (list === STATE.trello.draggedList) return;
        const rect = list.getBoundingClientRect();
        if (e.clientX < rect.left + rect.width / 2 && index < draggedIndex) {
            list.style.transform = 'translateX(310px)';
        } else if (e.clientX > rect.left + rect.width / 2 && index > draggedIndex) {
            list.style.transform = 'translateX(-310px)';
        } else {
            list.style.transform = '';
        }
    });
}

function handleListDrop(e) {
    e.preventDefault();
    if (!STATE.trello.draggedList) return;
    
    document.querySelectorAll('.trello-list').forEach(list => {
        list.style.transform = '';
    });
    
    const sourceIndex = parseInt(STATE.trello.draggedList.dataset.listIndex);
    const lists = [...document.querySelectorAll('.trello-list')];
    let targetIndex = lists.length - 1;
    
    lists.forEach((list, index) => {
        const rect = list.getBoundingClientRect();
        if (e.clientX < rect.left + rect.width / 2) {
            targetIndex = Math.min(targetIndex, index);
        }
    });
    
    if (sourceIndex !== targetIndex) {
        const [removed] = STATE.trello.lists.splice(sourceIndex, 1);
        STATE.trello.lists.splice(targetIndex, 0, removed);
        saveTrelloState();
        renderTrelloBoard();
    }
}

function initTrelloEventListeners() {
    // Add card buttons
    document.querySelectorAll('.add-card-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const listIndex = e.currentTarget.dataset.listIndex;
            const form = document.querySelector(`.add-card-form[data-list-index="${listIndex}"]`);
            btn.style.display = 'none';
            form.style.display = 'block';
            form.querySelector('textarea').focus();
        });
    });
    
    document.querySelectorAll('.confirm-add-card').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const form = e.target.closest('.add-card-form');
            const listIndex = parseInt(form.dataset.listIndex);
            const input = form.querySelector('textarea');
            const title = input.value.trim();
            
            if (title) {
                STATE.trello.lists[listIndex].cards.push({
                    id: generateId(),
                    title: title,
                    description: '',
                    labels: [],
                    checklist: [],
                    comments: [],
                    deadline: null,
                    createdAt: new Date().toISOString()
                });
                saveTrelloState();
                renderTrelloBoard();
                showToast('Kaart toegevoegd!');
            }
        });
    });
    
    document.querySelectorAll('.cancel-add-card').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const form = e.target.closest('.add-card-form');
            const listIndex = form.dataset.listIndex;
            form.style.display = 'none';
            form.querySelector('textarea').value = '';
            document.querySelector(`.add-card-btn[data-list-index="${listIndex}"]`).style.display = 'flex';
        });
    });
    
    // Card click to open detail
    document.querySelectorAll('.trello-card').forEach(card => {
        card.addEventListener('click', (e) => {
            if (e.target.closest('.dragging')) return;
            const listIndex = parseInt(card.dataset.listIndex);
            const cardIndex = parseInt(card.dataset.cardIndex);
            openCardModal(listIndex, cardIndex);
        });
    });
    
    // List title edit
    document.querySelectorAll('.trello-list-title').forEach(title => {
        title.addEventListener('blur', (e) => {
            const listIndex = parseInt(e.target.dataset.listIndex);
            const newTitle = e.target.textContent.trim();
            if (newTitle && newTitle !== STATE.trello.lists[listIndex].title) {
                STATE.trello.lists[listIndex].title = newTitle;
                saveTrelloState();
            }
        });
        title.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                e.target.blur();
            }
        });
    });
    
    // List menu (delete)
    document.querySelectorAll('.trello-list-menu').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const listIndex = parseInt(e.currentTarget.dataset.listIndex);
            if (confirm('Weet je zeker dat je deze lijst wilt verwijderen?')) {
                STATE.trello.lists.splice(listIndex, 1);
                saveTrelloState();
                renderTrelloBoard();
                showToast('Lijst verwijderd');
            }
        });
    });
    
    // Add list form
    const showAddListBtn = document.getElementById('showAddListForm');
    const addListForm = document.getElementById('addListForm');
    
    if (showAddListBtn) {
        showAddListBtn.addEventListener('click', () => {
            showAddListBtn.style.display = 'none';
            addListForm.style.display = 'block';
            document.getElementById('newListTitle').focus();
        });
    }
    
    const confirmAddList = document.getElementById('confirmAddList');
    if (confirmAddList) {
        confirmAddList.addEventListener('click', () => {
            const title = document.getElementById('newListTitle').value.trim();
            if (title) {
                STATE.trello.lists.push({
                    id: generateId(),
                    title: title,
                    cards: []
                });
                saveTrelloState();
                renderTrelloBoard();
                showToast('Lijst toegevoegd!');
            }
        });
    }
    
    const cancelAddList = document.getElementById('cancelAddList');
    if (cancelAddList) {
        cancelAddList.addEventListener('click', () => {
            addListForm.style.display = 'none';
            showAddListBtn.style.display = 'flex';
            document.getElementById('newListTitle').value = '';
        });
    }
}

function openCardModal(listIndex, cardIndex) {
    const card = STATE.trello.lists[listIndex].cards[cardIndex];
    STATE.trello.currentCard = { listIndex, cardIndex };
    
    document.getElementById('cardTitleInput').value = card.title;
    document.getElementById('cardDescription').value = card.description || '';
    document.getElementById('cardDeadline').value = card.deadline ? card.deadline.slice(0, 16) : '';
    
    // Render checklist
    renderCardChecklist(card);
    
    // Render comments
    renderCardComments(card);
    
    // Render labels
    renderCardLabels(card);
    
    document.getElementById('cardModal').classList.add('active');
}

function renderCardChecklist(card) {
    const container = document.getElementById('cardChecklist');
    if (!card.checklist || card.checklist.length === 0) {
        container.innerHTML = '<p class="checklist-empty">Geen items in checklist</p>';
        return;
    }
    
    container.innerHTML = card.checklist.map((item, index) => `
        <div class="checklist-item">
            <input type="checkbox" ${item.done ? 'checked' : ''} data-index="${index}">
            <span class="${item.done ? 'done' : ''}">${item.text}</span>
            <button class="btn-icon btn-sm checklist-delete" data-index="${index}">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
                </svg>
            </button>
        </div>
    `).join('');
    
    // Add event listeners
    container.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
        checkbox.addEventListener('change', (e) => {
            const index = parseInt(e.target.dataset.index);
            const { listIndex, cardIndex } = STATE.trello.currentCard;
            STATE.trello.lists[listIndex].cards[cardIndex].checklist[index].done = e.target.checked;
            saveTrelloState();
            renderCardChecklist(STATE.trello.lists[listIndex].cards[cardIndex]);
        });
    });
    
    container.querySelectorAll('.checklist-delete').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const index = parseInt(e.currentTarget.dataset.index);
            const { listIndex, cardIndex } = STATE.trello.currentCard;
            STATE.trello.lists[listIndex].cards[cardIndex].checklist.splice(index, 1);
            saveTrelloState();
            renderCardChecklist(STATE.trello.lists[listIndex].cards[cardIndex]);
        });
    });
}

function renderCardComments(card) {
    const container = document.getElementById('cardComments');
    if (!card.comments || card.comments.length === 0) {
        container.innerHTML = '<p class="comments-empty">Geen opmerkingen</p>';
        return;
    }
    
    container.innerHTML = card.comments.map((comment, index) => `
        <div class="comment-item">
            <div class="comment-header">
                <span class="comment-author">${comment.author || 'Anoniem'}</span>
                <span class="comment-date">${formatDateTime(comment.createdAt)}</span>
            </div>
            <div class="comment-text">${comment.text}</div>
        </div>
    `).join('');
}

function renderCardLabels(card) {
    const selectedLabels = document.getElementById('selectedLabels');
    selectedLabels.innerHTML = (card.labels || []).map(color => 
        `<span class="selected-label" style="background: ${color}" data-color="${color}"></span>`
    ).join('');
    
    // Update label picker selection
    document.querySelectorAll('.label-option').forEach(btn => {
        btn.classList.toggle('selected', (card.labels || []).includes(btn.dataset.color));
    });
}

// =============================================================================
// SHARING FUNCTIONALITY
// =============================================================================

function broadcastTrelloUpdate() {
    // In a real implementation, this would use WebSocket or similar
    // For now, we'll use localStorage events for same-browser sharing
    const data = {
        type: 'trello_update',
        boardId: STATE.trello.boardId,
        lists: STATE.trello.lists,
        boardTitle: STATE.trello.boardTitle,
        timestamp: Date.now()
    };
    localStorage.setItem('trello_broadcast', JSON.stringify(data));
}

function initSharing() {
    // Listen for storage events (cross-tab communication)
    window.addEventListener('storage', (e) => {
        if (e.key === 'trello_broadcast') {
            const data = JSON.parse(e.newValue);
            if (data && data.boardId === STATE.trello.boardId) {
                STATE.trello.lists = data.lists;
                STATE.trello.boardTitle = data.boardTitle;
                if (STATE.currentView === 'trello') {
                    renderTrelloBoard();
                }
            }
        }
    });
    
    // Generate share URL
    const shareUrl = `${window.location.origin}${window.location.pathname}?board=${STATE.trello.boardId}`;
    document.getElementById('shareUrl').value = shareUrl;
    
    // Check if we're joining a shared board
    const urlParams = new URLSearchParams(window.location.search);
    const sharedBoardId = urlParams.get('board');
    if (sharedBoardId && sharedBoardId !== STATE.trello.boardId) {
        STATE.trello.boardId = sharedBoardId;
        localStorage.setItem('trelloBoardId', sharedBoardId);
        // In a real implementation, we'd fetch the board data from a server
    }
}

function updateOnlineUsers() {
    const list = document.getElementById('activeUsersList');
    list.innerHTML = STATE.sharing.onlineUsers.map(user => `
        <div class="active-user">
            <div class="user-avatar-small">${user.name.charAt(0)}</div>
            <div class="user-info-small">
                <span class="user-name-small">${user.name}</span>
                <span class="user-ip">${user.ip}</span>
            </div>
        </div>
    `).join('');
}

// =============================================================================
// MODAL HANDLING
// =============================================================================

function openEventModal(event = null) {
    const modal = document.getElementById('eventModal');
    const form = document.getElementById('eventForm');
    const title = document.getElementById('modalTitle');
    const deleteBtn = document.getElementById('deleteEvent');

    form.reset();

    if (event) {
        title.textContent = 'Event Bewerken';
        deleteBtn.style.display = 'block';
        document.getElementById('eventId').value = event.id;
        document.getElementById('eventTitle').value = event.title;
        
        // Convert UTC time from API to local time for form fields
        const localStart = parseEventTime(event.start_time);
        const localY = localStart.getFullYear();
        const localM = (localStart.getMonth() + 1).toString().padStart(2, '0');
        const localD = localStart.getDate().toString().padStart(2, '0');
        const localH = localStart.getHours().toString().padStart(2, '0');
        const localMin = localStart.getMinutes().toString().padStart(2, '0');
        document.getElementById('eventDate').value = `${localY}-${localM}-${localD}`;
        document.getElementById('eventTime').value = `${localH}:${localMin}`;
        
        document.getElementById('eventLocation').value = event.location || '';
        document.getElementById('eventDescription').value = event.description || '';
        document.getElementById('eventColor').value = event.color || '#6366f1';
        document.getElementById('eventRecurrence').value = event.rrule || '';
        document.getElementById('eventTags').value = (event.tags || []).join(', ');

        const start = parseEventTime(event.start_time);
        const end = parseEventTime(event.end_time);
        const duration = Math.round((end - start) / 60000);
        const durationSelect = document.getElementById('eventDuration');
        const durationOption = Array.from(durationSelect.options).find(o => parseInt(o.value) === duration);
        if (durationOption) durationSelect.value = durationOption.value;
    } else {
        title.textContent = 'Nieuw Event';
        deleteBtn.style.display = 'none';
        document.getElementById('eventDate').value = new Date().toISOString().split('T')[0];
    }

    modal.classList.add('active');
}

function closeEventModal() {
    document.getElementById('eventModal').classList.remove('active');
}

async function saveEvent() {
    const eventId = document.getElementById('eventId').value;
    const title = document.getElementById('eventTitle').value;
    const date = document.getElementById('eventDate').value;
    const time = document.getElementById('eventTime').value || '00:00';
    const duration = parseInt(document.getElementById('eventDuration').value);
    const location = document.getElementById('eventLocation').value;
    const description = document.getElementById('eventDescription').value;
    const color = document.getElementById('eventColor').value;
    const rrule = document.getElementById('eventRecurrence').value;
    const tagsInput = document.getElementById('eventTags').value;

    const startTime = new Date(`${date}T${time}:00`);
    const endTime = new Date(startTime.getTime() + duration * 60000);
    const tags = tagsInput ? tagsInput.split(',').map(t => t.trim()).filter(t => t) : [];

    const eventData = {
        title,
        start_time: toLocalISOString(startTime),
        end_time: toLocalISOString(endTime),
        duration_minutes: duration,
        location: location || null,
        description: description || null,
        color,
        rrule: rrule || null,
        tags,
        timezone: STATE.settings.timezone,
        all_day: duration === 1440,
    };

    try {
        if (eventId) {
            await updateEvent(eventId, eventData);
            showToast('Event bijgewerkt!', 'success');
        } else {
            await createEvent(eventData);
            showToast('Event aangemaakt!', 'success');
        }
        closeEventModal();
        refreshCurrentView();
    } catch (error) {
        showToast('Fout bij opslaan: ' + error.message, 'error');
    }
}

async function handleDeleteEvent() {
    const eventId = document.getElementById('eventId').value;
    if (!eventId || !confirm('Weet je zeker dat je dit event wilt verwijderen?')) return;

    try {
        await deleteEventApi(eventId);
        showToast('Event verwijderd!', 'success');
        closeEventModal();
        refreshCurrentView();
    } catch (error) {
        showToast('Fout bij verwijderen: ' + error.message, 'error');
    }
}

// =============================================================================
// NAVIGATION
// =============================================================================

function switchView(viewName) {
    // Block calendar-related views if no Discord ID linked
    const calendarViews = ['dashboard', 'calendar', 'events'];
    if (calendarViews.includes(viewName) && !hasCalendarAccess()) {
        showToast('Koppel eerst je Discord ID in Instellingen om de kalender te gebruiken.', 'warning');
        // Redirect to settings if they tried a calendar view
        if (STATE.currentView !== 'settings' && STATE.currentView !== 'trello') {
            switchView('trello');
        }
        return;
    }
    
    STATE.currentView = viewName;
    document.querySelectorAll('.nav-item').forEach(item => item.classList.toggle('active', item.dataset.view === viewName));
    document.querySelectorAll('.view').forEach(view => view.classList.toggle('active', view.id === `${viewName}View`));

    const titles = { dashboard: 'Dashboard', calendar: 'Kalender', events: 'Events', trello: 'Trello Board', settings: 'Instellingen' };
    document.getElementById('pageTitle').textContent = titles[viewName] || viewName;
    
    // Show/hide add event button based on view and calendar access
    const addEventBtn = document.getElementById('addEventBtn');
    if (viewName === 'trello' || viewName === 'settings' || !hasCalendarAccess()) {
        addEventBtn.style.display = 'none';
    } else {
        addEventBtn.style.display = 'flex';
    }
    
    refreshCurrentView();
    
    // Close mobile sidebar
    closeMobileSidebar();
}

function refreshCurrentView() {
    switch (STATE.currentView) {
        case 'dashboard': renderDashboard(); break;
        case 'calendar': renderCalendar(); break;
        case 'events': renderEvents(); break;
        case 'trello': renderTrelloBoard(); break;
        case 'settings': loadSettings(); break;
    }
}

function navigateCalendar(direction) {
    switch (STATE.calendarView) {
        case 'month':
            STATE.currentDate.setMonth(STATE.currentDate.getMonth() + direction);
            break;
        case 'week':
            STATE.currentDate.setDate(STATE.currentDate.getDate() + (direction * 7));
            break;
        case 'day':
            STATE.currentDate.setDate(STATE.currentDate.getDate() + direction);
            break;
    }
    renderCalendar();
}

function goToToday() {
    STATE.currentDate = new Date();
    renderCalendar();
    renderMiniCalendar();
}

// =============================================================================
// SETTINGS
// =============================================================================

function loadSettings() {
    const discordIdInput = document.getElementById('settingsDiscordId');
    if (discordIdInput) {
        discordIdInput.value = getDiscordId();
    }
    document.getElementById('apiTokenInput').value = STATE.settings.apiToken;
    document.getElementById('timezoneSelect').value = STATE.settings.timezone;
    document.getElementById('themeSelect').value = STATE.settings.theme;
    document.getElementById('weekStartMonday').checked = STATE.settings.weekStartMonday;
    document.getElementById('show24Hour').checked = STATE.settings.show24Hour;
}

function saveSettings() {
    STATE.settings.apiToken = document.getElementById('apiTokenInput').value;
    STATE.settings.timezone = document.getElementById('timezoneSelect').value;
    STATE.settings.theme = document.getElementById('themeSelect').value;
    STATE.settings.weekStartMonday = document.getElementById('weekStartMonday').checked;
    STATE.settings.show24Hour = document.getElementById('show24Hour').checked;

    localStorage.setItem('apiToken', STATE.settings.apiToken);
    localStorage.setItem('timezone', STATE.settings.timezone);
    localStorage.setItem('theme', STATE.settings.theme);
    localStorage.setItem('weekStartMonday', STATE.settings.weekStartMonday);
    localStorage.setItem('show24Hour', STATE.settings.show24Hour);

    applyTheme();
    updateUserDisplay();
    updateNavAvailability();
    
    // Update user preferences on server if logged in
    if (STATE.isAuthenticated) {
        updateProfile({
            theme: STATE.settings.theme,
            timezone: STATE.settings.timezone,
        }).catch(console.error);
    }
    
    showToast('Instellingen opgeslagen!', 'success');
}

function applyTheme() {
    const theme = STATE.settings.theme;
    if (theme === 'auto') {
        document.documentElement.setAttribute('data-theme', window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
    } else {
        document.documentElement.setAttribute('data-theme', theme);
    }
}

function updateUserDisplay() {
    const userNameEl = document.getElementById('userName');
    const userAvatarEl = document.getElementById('userAvatar');
    const connectionStatusEl = document.getElementById('connectionStatus');
    
    if (!userNameEl || !userAvatarEl || !connectionStatusEl) return;
    
    if (STATE.isAuthenticated && STATE.currentUser) {
        const user = STATE.currentUser;
        const displayName = user.display_name || user.username;
        userNameEl.textContent = displayName;
        userAvatarEl.textContent = displayName.substring(0, 2).toUpperCase();
        connectionStatusEl.textContent = user.discord_id ? 'Online' : 'Alleen Trello';
        
        // Update settings form if visible
        const settingsEmail = document.getElementById('settingsEmail');
        const settingsUsername = document.getElementById('settingsUsername');
        const settingsDisplayName = document.getElementById('settingsDisplayName');
        const settingsDiscordId = document.getElementById('settingsDiscordId');
        
        if (settingsEmail) settingsEmail.value = user.email || '';
        if (settingsUsername) settingsUsername.value = user.username || '';
        if (settingsDisplayName) settingsDisplayName.value = user.display_name || '';
        if (settingsDiscordId) settingsDiscordId.value = user.discord_id || '';
        
        // Render sessions list
        renderSessions();
    } else {
        userNameEl.textContent = 'Niet ingelogd';
        userAvatarEl.textContent = '?';
        connectionStatusEl.textContent = 'Niet verbonden';
    }
}

// =============================================================================
// SEARCH
// =============================================================================

let searchTimeout;
function handleSearch(query) {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(async () => {
        if (!query.trim()) { refreshCurrentView(); return; }

        const now = new Date();
        const events = await fetchEvents(new Date(now.getFullYear() - 1, 0, 1), new Date(now.getFullYear() + 1, 11, 31));
        const filtered = events.filter(e => e.title.toLowerCase().includes(query.toLowerCase()) || (e.description && e.description.toLowerCase().includes(query.toLowerCase())) || (e.location && e.location.toLowerCase().includes(query.toLowerCase())));

        switchView('events');
        const container = document.getElementById('eventsContainer');
        const safeQuery = escapeHtml(query);
        container.innerHTML = filtered.length === 0 ? `<div class="empty-state"><p>Geen events gevonden voor "${safeQuery}"</p></div>` : filtered.map(renderEventCard).join('');
    }, 300);
}

// =============================================================================
// MOBILE MENU
// =============================================================================

function openMobileSidebar() {
    document.getElementById('sidebar').classList.add('open');
    document.getElementById('sidebarOverlay').classList.add('active');
}

function closeMobileSidebar() {
    document.getElementById('sidebar').classList.remove('open');
    document.getElementById('sidebarOverlay').classList.remove('active');
}

// =============================================================================
// EVENT LISTENERS
// =============================================================================

function initEventListeners() {
    // Navigation
    document.querySelectorAll('.nav-item').forEach(item => item.addEventListener('click', () => switchView(item.dataset.view)));
    
    // Mobile menu
    document.getElementById('mobileMenuToggle').addEventListener('click', openMobileSidebar);
    document.getElementById('sidebarOverlay').addEventListener('click', closeMobileSidebar);
    
    // Event modal
    document.getElementById('addEventBtn').addEventListener('click', () => openEventModal());
    document.getElementById('eventForm').addEventListener('submit', (e) => { e.preventDefault(); saveEvent(); });
    document.getElementById('closeModal').addEventListener('click', closeEventModal);
    document.getElementById('cancelEvent').addEventListener('click', closeEventModal);
    document.getElementById('deleteEvent').addEventListener('click', handleDeleteEvent);
    document.querySelector('#eventModal .modal-backdrop').addEventListener('click', closeEventModal);
    
    // Calendar navigation
    document.getElementById('calPrev').addEventListener('click', () => navigateCalendar(-1));
    document.getElementById('calNext').addEventListener('click', () => navigateCalendar(1));
    document.getElementById('calToday').addEventListener('click', goToToday);
    
    // Mini calendar navigation
    document.getElementById('prevMonth').addEventListener('click', async () => { 
        STATE.miniCalendarDate.setMonth(STATE.miniCalendarDate.getMonth() - 1); 
        await fetchAllEvents();
        renderMiniCalendar(); 
    });
    document.getElementById('nextMonth').addEventListener('click', async () => { 
        STATE.miniCalendarDate.setMonth(STATE.miniCalendarDate.getMonth() + 1); 
        await fetchAllEvents();
        renderMiniCalendar(); 
    });

    // Calendar view toggle
    document.querySelectorAll('[data-cal-view]').forEach(btn => btn.addEventListener('click', () => {
        document.querySelectorAll('[data-cal-view]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        STATE.calendarView = btn.dataset.calView;
        renderCalendar();
    }));

    // Events view toggle
    document.querySelectorAll('[data-events-view]').forEach(btn => btn.addEventListener('click', () => {
        document.querySelectorAll('[data-events-view]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById('eventsContainer').classList.toggle('grid-view', btn.dataset.eventsView === 'grid');
    }));

    document.getElementById('eventFilter').addEventListener('change', renderEvents);
    document.getElementById('saveSettings').addEventListener('click', saveSettings);
    
    // Save Discord ID button
    const saveDiscordIdBtn = document.getElementById('saveDiscordId');
    if (saveDiscordIdBtn) {
        saveDiscordIdBtn.addEventListener('click', async () => {
            if (!STATE.isAuthenticated) {
                showToast('Je moet ingelogd zijn om je Discord ID te wijzigen.', 'error');
                return;
            }
            const discordId = document.getElementById('settingsDiscordId').value.trim();
            try {
                const data = await authRequest('/profile', {
                    method: 'PUT',
                    body: JSON.stringify({ discord_id: discordId || '' }),
                });
                if (data.success && data.user) {
                    STATE.currentUser = data.user;
                    updateUserDisplay();
                    updateNavAvailability();
                    if (discordId) {
                        showToast('Discord ID gekoppeld! Kalender is nu beschikbaar.', 'success');
                    } else {
                        showToast('Discord ID ontkoppeld. Alleen Trello is nu beschikbaar.', 'success');
                        if (['dashboard', 'calendar', 'events'].includes(STATE.currentView)) {
                            switchView('trello');
                        }
                    }
                }
            } catch (error) {
                showToast(error.message || 'Kon Discord ID niet opslaan', 'error');
            }
        });
    }
    document.getElementById('resetSettings').addEventListener('click', () => { if (confirm('Weet je zeker dat je alle instellingen wilt resetten?')) { localStorage.clear(); location.reload(); } });
    document.getElementById('searchInput').addEventListener('input', (e) => handleSearch(e.target.value));
    document.getElementById('refreshEvents').addEventListener('click', () => { refreshCurrentView(); showToast('Vernieuwd!', 'success'); });

    // Click handlers for events
    document.addEventListener('click', async (e) => {
        const eventItem = e.target.closest('[data-event-id]');
        if (eventItem && !e.target.closest('.trello-card')) {
            try {
                const event = await apiRequest(`${CONFIG.apiBase}/events/${eventItem.dataset.eventId}`);
                openEventModal(event);
            } catch (error) { showToast('Kon event niet laden', 'error'); }
        }

        const calDay = e.target.closest('.calendar-day[data-date]');
        if (calDay && !e.target.closest('.day-event')) {
            document.getElementById('eventDate').value = calDay.dataset.date;
            openEventModal();
        }

        const miniDay = e.target.closest('.mini-calendar-grid .day[data-date]');
        if (miniDay) {
            const date = miniDay.dataset.date;
            STATE.currentDate = new Date(date);
            switchView('calendar');
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeEventModal();
            document.getElementById('shareModal').classList.remove('active');
            document.getElementById('cardModal').classList.remove('active');
        }
        if (e.key === 'n' && e.ctrlKey) { e.preventDefault(); openEventModal(); }
    });

    document.getElementById('themeSelect').addEventListener('change', () => { STATE.settings.theme = document.getElementById('themeSelect').value; applyTheme(); });
    
    // Trello specific
    document.getElementById('addListBtn').addEventListener('click', () => {
        const showAddListBtn = document.getElementById('showAddListForm');
        const addListForm = document.getElementById('addListForm');
        if (showAddListBtn && addListForm) {
            showAddListBtn.style.display = 'none';
            addListForm.style.display = 'block';
            document.getElementById('newListTitle').focus();
        }
    });
    
    // Share modal
    document.getElementById('shareBoard').addEventListener('click', () => {
        document.getElementById('shareModal').classList.add('active');
        updateOnlineUsers();
    });
    document.getElementById('closeShareModal').addEventListener('click', () => {
        document.getElementById('shareModal').classList.remove('active');
    });
    document.querySelector('#shareModal .modal-backdrop').addEventListener('click', () => {
        document.getElementById('shareModal').classList.remove('active');
    });
    document.getElementById('copyShareUrl').addEventListener('click', () => {
        const url = document.getElementById('shareUrl').value;
        navigator.clipboard.writeText(url);
        showToast('Link gekopieerd!');
    });
    
    // Card modal
    document.getElementById('closeCardModal').addEventListener('click', () => {
        saveCardChanges();
        document.getElementById('cardModal').classList.remove('active');
    });
    document.querySelector('#cardModal .modal-backdrop').addEventListener('click', () => {
        saveCardChanges();
        document.getElementById('cardModal').classList.remove('active');
    });
    
    document.getElementById('addChecklistItem').addEventListener('click', () => {
        const input = document.getElementById('newChecklistItem');
        const text = input.value.trim();
        if (text && STATE.trello.currentCard) {
            const { listIndex, cardIndex } = STATE.trello.currentCard;
            if (!STATE.trello.lists[listIndex].cards[cardIndex].checklist) {
                STATE.trello.lists[listIndex].cards[cardIndex].checklist = [];
            }
            STATE.trello.lists[listIndex].cards[cardIndex].checklist.push({ text, done: false });
            input.value = '';
            saveTrelloState();
            renderCardChecklist(STATE.trello.lists[listIndex].cards[cardIndex]);
        }
    });
    
    document.getElementById('newChecklistItem').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            document.getElementById('addChecklistItem').click();
        }
    });
    
    document.getElementById('addComment').addEventListener('click', () => {
        const input = document.getElementById('newComment');
        const text = input.value.trim();
        if (text && STATE.trello.currentCard) {
            const { listIndex, cardIndex } = STATE.trello.currentCard;
            if (!STATE.trello.lists[listIndex].cards[cardIndex].comments) {
                STATE.trello.lists[listIndex].cards[cardIndex].comments = [];
            }
            STATE.trello.lists[listIndex].cards[cardIndex].comments.push({
                text,
                author: 'Jij',
                createdAt: new Date().toISOString()
            });
            input.value = '';
            saveTrelloState();
            renderCardComments(STATE.trello.lists[listIndex].cards[cardIndex]);
        }
    });
    
    // Label picker
    document.querySelectorAll('.label-option').forEach(btn => {
        btn.addEventListener('click', () => {
            if (!STATE.trello.currentCard) return;
            const { listIndex, cardIndex } = STATE.trello.currentCard;
            const card = STATE.trello.lists[listIndex].cards[cardIndex];
            const color = btn.dataset.color;
            
            if (!card.labels) card.labels = [];
            const index = card.labels.indexOf(color);
            if (index > -1) {
                card.labels.splice(index, 1);
            } else {
                card.labels.push(color);
            }
            
            saveTrelloState();
            renderCardLabels(card);
        });
    });
    
    document.getElementById('deleteCard').addEventListener('click', () => {
        if (!STATE.trello.currentCard) return;
        if (!confirm('Weet je zeker dat je deze kaart wilt verwijderen?')) return;
        
        const { listIndex, cardIndex } = STATE.trello.currentCard;
        STATE.trello.lists[listIndex].cards.splice(cardIndex, 1);
        saveTrelloState();
        document.getElementById('cardModal').classList.remove('active');
        renderTrelloBoard();
        showToast('Kaart verwijderd');
    });
    
    // Board title edit
    document.getElementById('editBoardTitle').addEventListener('click', () => {
        const newTitle = prompt('Nieuwe board naam:', STATE.trello.boardTitle);
        if (newTitle && newTitle.trim()) {
            STATE.trello.boardTitle = newTitle.trim();
            saveTrelloState();
            document.getElementById('boardTitle').textContent = STATE.trello.boardTitle;
        }
    });
}

function saveCardChanges() {
    if (!STATE.trello.currentCard) return;
    
    const { listIndex, cardIndex } = STATE.trello.currentCard;
    const card = STATE.trello.lists[listIndex].cards[cardIndex];
    
    card.title = document.getElementById('cardTitleInput').value.trim() || card.title;
    card.description = document.getElementById('cardDescription').value.trim();
    card.deadline = document.getElementById('cardDeadline').value || null;
    
    saveTrelloState();
    renderTrelloBoard();
}

// =============================================================================
// AUTHENTICATION EVENT LISTENERS
// =============================================================================

function initAuthEventListeners() {
    // Login form
    const loginForm = document.getElementById('loginForm');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const emailOrUsername = document.getElementById('loginEmail').value;
            const password = document.getElementById('loginPassword').value;
            const remember = document.getElementById('rememberMe')?.checked || false;
            
            const btn = loginForm.querySelector('button[type="submit"]');
            const originalText = btn.innerHTML;
            btn.innerHTML = '<span>Inloggen...</span>';
            btn.disabled = true;
            
            try {
                await login(emailOrUsername, password, remember);
            } finally {
                btn.innerHTML = originalText;
                btn.disabled = false;
            }
        });
    }
    
    // Register form
    const registerForm = document.getElementById('registerForm');
    if (registerForm) {
        registerForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const email = document.getElementById('registerEmail').value;
            const username = document.getElementById('registerUsername').value;
            const displayName = document.getElementById('registerDisplayName').value;
            const discordId = document.getElementById('registerDiscordId')?.value || '';
            const password = document.getElementById('registerPassword').value;
            const confirmPassword = document.getElementById('registerPasswordConfirm').value;
            
            if (password !== confirmPassword) {
                showToast('Wachtwoorden komen niet overeen', 'error');
                return;
            }
            
            const btn = registerForm.querySelector('button[type="submit"]');
            const originalText = btn.innerHTML;
            btn.innerHTML = '<span>Registreren...</span>';
            btn.disabled = true;
            
            try {
                await register(email, username, password, displayName, discordId);
            } finally {
                btn.innerHTML = originalText;
                btn.disabled = false;
            }
        });
    }
    
    // Forgot password form
    const forgotForm = document.getElementById('forgotPasswordForm');
    if (forgotForm) {
        forgotForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const email = document.getElementById('forgotEmail').value;
            
            const btn = forgotForm.querySelector('button[type="submit"]');
            const originalText = btn.innerHTML;
            btn.innerHTML = '<span>Versturen...</span>';
            btn.disabled = true;
            
            try {
                await requestPasswordReset(email);
            } finally {
                btn.innerHTML = originalText;
                btn.disabled = false;
            }
        });
    }
    
    // Form switching links
    document.getElementById('showRegister')?.addEventListener('click', (e) => {
        e.preventDefault();
        showRegisterForm();
    });
    
    document.getElementById('showLogin')?.addEventListener('click', (e) => {
        e.preventDefault();
        showLoginForm();
    });
    
    document.getElementById('showForgotPassword')?.addEventListener('click', (e) => {
        e.preventDefault();
        showForgotPasswordForm();
    });
    
    document.getElementById('showLoginFromForgot')?.addEventListener('click', (e) => {
        e.preventDefault();
        showLoginForm();
    });
    
    // Password visibility toggle
    document.querySelectorAll('.password-toggle').forEach(btn => {
        btn.addEventListener('click', () => {
            const targetId = btn.dataset.target;
            const input = document.getElementById(targetId);
            if (input) {
                const isPassword = input.type === 'password';
                input.type = isPassword ? 'text' : 'password';
                btn.classList.toggle('showing', !isPassword);
            }
        });
    });
    
    // Password strength indicator for register
    document.getElementById('registerPassword')?.addEventListener('input', (e) => {
        updatePasswordStrength('registerPassword', 'registerPasswordStrength');
    });
    
    // Logout button
    document.getElementById('logoutBtn')?.addEventListener('click', () => {
        if (confirm('Weet je zeker dat je wilt uitloggen?')) {
            logout();
        }
    });
    
    // Theme toggle in auth screen
    document.getElementById('authThemeToggle')?.addEventListener('click', toggleTheme);
    
    // Change password modal
    document.getElementById('changePasswordBtn')?.addEventListener('click', () => {
        document.getElementById('changePasswordModal')?.classList.add('active');
    });
    
    document.getElementById('closeChangePasswordModal')?.addEventListener('click', () => {
        document.getElementById('changePasswordModal')?.classList.remove('active');
    });
    
    document.getElementById('cancelChangePassword')?.addEventListener('click', () => {
        document.getElementById('changePasswordModal')?.classList.remove('active');
    });
    
    const changePasswordForm = document.getElementById('changePasswordForm');
    if (changePasswordForm) {
        changePasswordForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const currentPassword = document.getElementById('currentPassword').value;
            const newPassword = document.getElementById('newPassword').value;
            const confirmPassword = document.getElementById('confirmNewPassword').value;
            
            if (newPassword !== confirmPassword) {
                showToast('Wachtwoorden komen niet overeen', 'error');
                return;
            }
            
            await changePassword(currentPassword, newPassword);
        });
    }
    
    // Logout all sessions
    document.getElementById('logoutAllSessionsBtn')?.addEventListener('click', async () => {
        if (confirm('Weet je zeker dat je alle sessies wilt beëindigen? Je wordt ook uitgelogd.')) {
            await logoutAllSessions();
        }
    });
    
    // Delete account button (placeholder)
    document.getElementById('deleteAccountBtn')?.addEventListener('click', () => {
        showToast('Neem contact op met support om je account te verwijderen', 'warning');
    });
}

// =============================================================================
// THEME FUNCTIONS
// =============================================================================

function toggleTheme() {
    const currentTheme = STATE.settings.theme;
    const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
    STATE.settings.theme = newTheme;
    localStorage.setItem('theme', newTheme);
    applyTheme();
    
    // Update user preference if logged in
    if (STATE.isAuthenticated) {
        updateProfile({ theme: newTheme }).catch(console.error);
    }
}

// =============================================================================
// INITIALIZATION
// =============================================================================

// WebSocket connection for real-time sync
let wsConnection = null;
let wsReconnectAttempts = 0;
const MAX_RECONNECT_ATTEMPTS = 5;

function initWebSocket() {
    if (wsConnection && wsConnection.readyState === WebSocket.OPEN) return;
    
    const clientId = STATE.sharing.peerId;
    const userId = STATE.currentUser?.id || 'anonymous';
    const username = STATE.currentUser?.display_name || STATE.currentUser?.username || 'Anonymous';
    
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/${clientId}?user_id=${userId}&username=${encodeURIComponent(username)}`;
    
    try {
        wsConnection = new WebSocket(wsUrl);
        
        wsConnection.onopen = () => {
            console.log('WebSocket connected');
            wsReconnectAttempts = 0;
            updateSyncStatus('synced');
            
            // Join relevant rooms
            if (getDiscordId()) {
                sendWSMessage('join_room', {}, `calendar_${getDiscordId()}`);
            }
            sendWSMessage('join_room', {}, `board_${STATE.trello.boardId}`);
        };
        
        wsConnection.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                handleWSMessage(data);
            } catch (e) {
                console.error('Failed to parse WS message:', e);
            }
        };
        
        wsConnection.onclose = () => {
            console.log('WebSocket disconnected');
            updateSyncStatus('offline');
            
            // Attempt reconnection
            if (wsReconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
                wsReconnectAttempts++;
                const delay = Math.min(1000 * Math.pow(2, wsReconnectAttempts), 30000);
                console.log(`Reconnecting in ${delay}ms (attempt ${wsReconnectAttempts})`);
                setTimeout(initWebSocket, delay);
            }
        };
        
        wsConnection.onerror = (error) => {
            console.error('WebSocket error:', error);
            updateSyncStatus('offline');
        };
    } catch (e) {
        console.error('Failed to initialize WebSocket:', e);
    }
}

function sendWSMessage(type, payload = {}, room = null) {
    if (!wsConnection || wsConnection.readyState !== WebSocket.OPEN) return;
    
    updateSyncStatus('syncing');
    wsConnection.send(JSON.stringify({ type, payload, room }));
    
    // Reset sync status after short delay
    setTimeout(() => updateSyncStatus('synced'), 500);
}

function handleWSMessage(data) {
    const { type, payload, room, sender_id } = data;
    
    // Ignore own messages
    if (sender_id === STATE.sharing.peerId) return;
    
    switch (type) {
        case 'connect':
            console.log('Connected as:', payload.client_id);
            break;
            
        case 'room_users':
            // Update online users list
            STATE.sharing.onlineUsers = payload.users || [];
            updateOnlineUsersDisplay();
            break;
            
        case 'user_joined':
            showToast(`${payload.username} is online`, 'success');
            break;
            
        case 'user_left':
            showToast(`${payload.username} ging offline`, 'warning');
            break;
            
        case 'event_created':
        case 'event_updated':
        case 'event_deleted':
            // Refresh events
            if (STATE.currentView === 'dashboard' || STATE.currentView === 'calendar' || STATE.currentView === 'events') {
                fetchEvents();
            }
            break;
            
        case 'card_created':
        case 'card_updated':
        case 'card_deleted':
        case 'card_moved':
        case 'list_created':
        case 'list_updated':
        case 'list_deleted':
        case 'list_reordered':
            // Merge Trello state
            if (payload.lists) {
                STATE.trello.lists = payload.lists;
                localStorage.setItem('trelloLists', JSON.stringify(STATE.trello.lists));
                if (STATE.currentView === 'trello') {
                    renderTrelloBoard();
                }
            }
            break;
            
        case 'cursor_move':
            // Update remote cursor position
            updateRemoteCursor(payload.user_id, payload.username, payload.position);
            break;
    }
}

function updateSyncStatus(status) {
    const indicator = document.getElementById('syncIndicator');
    if (!indicator) return;
    
    indicator.className = `sync-indicator ${status}`;
    const texts = { syncing: 'Synchroniseren...', synced: 'Gesynchroniseerd', offline: 'Offline' };
    const syncText = indicator.querySelector('.sync-text');
    if (syncText) syncText.textContent = texts[status] || status;
}

function updateOnlineUsersDisplay() {
    const container = document.getElementById('activeUsersList');
    if (!container) return;
    
    container.innerHTML = STATE.sharing.onlineUsers.map(user => `
        <div class="active-user">
            <div class="user-avatar-small">${(user.username || 'A').substring(0, 2).toUpperCase()}</div>
            <div class="user-info-small">
                <span class="user-name-small">${user.username || 'Anonymous'}</span>
            </div>
        </div>
    `).join('');
    
    document.getElementById('onlineCount').textContent = `${STATE.sharing.onlineUsers.length} online`;
}

function updateRemoteCursor(userId, username, position) {
    // Sanitize userId for use in element ID
    const safeUserId = escapeAttr(userId).replace(/[^a-zA-Z0-9_-]/g, '');
    let cursor = document.getElementById(`cursor-${safeUserId}`);
    
    if (!cursor) {
        cursor = document.createElement('div');
        cursor.id = `cursor-${safeUserId}`;
        cursor.className = 'remote-cursor';
        const nameSpan = document.createElement('span');
        nameSpan.className = 'remote-cursor-name';
        nameSpan.textContent = username;  // Safe: textContent doesn't parse HTML
        cursor.innerHTML = '<div class="remote-cursor-pointer"></div>';
        cursor.appendChild(nameSpan);
        document.body.appendChild(cursor);
    }
    
    cursor.style.transform = `translate(${position.x}px, ${position.y}px)`;
    
    // Remove cursor after 10 seconds of inactivity
    clearTimeout(cursor._timeout);
    cursor._timeout = setTimeout(() => cursor.remove(), 10000);
}

// Broadcast Trello updates via WebSocket
function broadcastTrelloUpdateWS() {
    sendWSMessage('card_updated', { lists: STATE.trello.lists }, `board_${STATE.trello.boardId}`);
}

// Analytics functions
async function fetchAnalytics() {
    if (!getDiscordId()) return null;
    
    try {
        const response = await fetch(`/api/analytics/summary?owner_id=${getDiscordId()}`);
        if (response.ok) {
            return await response.json();
        }
    } catch (e) {
        console.error('Failed to fetch analytics:', e);
    }
    return null;
}

async function renderAnalyticsDashboard() {
    const analytics = await fetchAnalytics();
    if (!analytics) return;
    
    // Update stats cards with analytics
    if (analytics.stats) {
        document.getElementById('statEvents').textContent = analytics.stats.total_events || 0;
    }
    
    // Render productivity score if we have a container
    const scoreContainer = document.getElementById('productivityScore');
    if (scoreContainer && analytics.productivity) {
        const { score, trend, trend_percentage } = analytics.productivity;
        scoreContainer.innerHTML = `
            <div class="productivity-score">
                <div class="score-circle" style="--score: ${score}">
                    <span class="score-value">${score}</span>
                </div>
                <div class="score-trend ${trend}">
                    ${trend === 'up' ? '↑' : trend === 'down' ? '↓' : '→'}
                    ${Math.abs(trend_percentage).toFixed(1)}%
                </div>
            </div>
        `;
    }
    
    // Render insights
    const insightsContainer = document.getElementById('insightsList');
    if (insightsContainer && analytics.insights) {
        insightsContainer.innerHTML = analytics.insights.map((insight, i) => `
            <div class="insight-card" data-type="${insight.type}" style="animation-delay: ${i * 0.1}s">
                <span class="insight-icon">${insight.icon}</span>
                <div class="insight-content">
                    <div class="insight-title">${insight.title}</div>
                    <div class="insight-description">${insight.description}</div>
                </div>
            </div>
        `).join('');
    }
}

async function init() {
    // Apply theme immediately
    applyTheme();
    
    // Initialize auth event listeners first
    initAuthEventListeners();
    
    // Check for existing session
    const hasValidSession = await validateSession();
    
    if (hasValidSession) {
        showMainApp();
        updateUserDisplay();
        updateNavAvailability();
        initEventListeners();
        initSharing();
        initWebSocket();
        
        // Start on Trello if no Discord ID, otherwise Dashboard
        switchView(hasCalendarAccess() ? 'dashboard' : 'trello');
        
        // Fetch analytics after a short delay (only if calendar access)
        if (hasCalendarAccess()) {
            setTimeout(renderAnalyticsDashboard, 1000);
        }
        
        // Start session refresh interval
        setInterval(validateSession, CONFIG.sessionCheckInterval);
    } else {
        showAuthScreen();
        // Still allow full app without auth for demo mode
        document.getElementById('authContainer').addEventListener('dblclick', (e) => {
            if (e.target.closest('.auth-card')) return;
            // Demo mode - skip auth (Trello only)
            STATE.isAuthenticated = true;
            STATE.currentUser = { username: 'demo', display_name: 'Demo Gebruiker', discord_id: null };
            showMainApp();
            updateUserDisplay();
            updateNavAvailability();
            initEventListeners();
            initSharing();
            initWebSocket();
            switchView('trello');
        });
    }
    
    document.getElementById('pageSubtitle').textContent = formatDate(new Date(), { full: true });
    setInterval(() => { if (STATE.currentView === 'dashboard' && STATE.isAuthenticated) renderDashboard(); }, CONFIG.refreshInterval);
    
    // Theme toggle in main app
    document.getElementById('themeToggle')?.addEventListener('click', toggleTheme);
    
    // Track cursor for collaboration (throttled)
    let lastCursorUpdate = 0;
    document.addEventListener('mousemove', (e) => {
        const now = Date.now();
        if (now - lastCursorUpdate > 100) {  // Max 10 updates per second
            lastCursorUpdate = now;
            sendWSMessage('cursor_move', { position: { x: e.clientX, y: e.clientY } }, `board_${STATE.trello.boardId}`);
        }
    });
    
    console.log('Calendar Dashboard v2.0 initialized with real-time sync');
}

document.addEventListener('DOMContentLoaded', init);
