// Telegram WebApp SDK
const tg = window.Telegram ? window.Telegram.WebApp : null;
const BOT_USERNAME = "TheRocketPocketBot";

// Backend API URL (zero bot tokens in frontend JS)
const urlParams = new URLSearchParams(window.location.search);
const BACKEND_API_URL = urlParams.get('api') || (
  ['localhost', '127.0.0.1'].includes(window.location.hostname)
    ? window.location.origin
    : 'https://rp.nwtr.net'
);

// Game State with Persistent Local Storage + Server Authority Sync
const DEFAULT_STATE = {
  score: 100,
  energy: 500,
  maxEnergy: 500,
  multitapLvl: 1,
  energyLvl: 1,
  passiveLvl: 0,
  tapsCount: 0,
  invitedCount: 0,
  refEarnedTotal: 0,
  hasGoldSkin: false,
  rank: null,
  lastSync: Date.now(),
  claimedTasks: {
    task1: true,
    task2: false,
    task3: false,
    task4: false
  }
};

let state = loadState();
let pendingTaps = 0;
let isSyncing = false;
let isPurchasingStars = false;
let energyCarry = 0;
let lastRegenTick = Date.now();

// DOM Elements
const scoreCounter = document.getElementById('score-counter');
const energyBar = document.getElementById('energy-bar');
const energyVal = document.getElementById('energy-val');
const energyMaxVal = document.getElementById('energy-max-val');
const multitapDisplay = document.getElementById('multitap-display');
const maxEnergyDisplay = document.getElementById('max-energy-display');
const passiveRateDisplay = document.getElementById('passive-rate-display');
const tapBtn = document.getElementById('tap-button');
const userNameEl = document.getElementById('user-name');
const userUsernameEl = document.getElementById('user-username');
const userAvatarEl = document.getElementById('user-avatar');
const tabButtons = document.querySelectorAll('.tab-btn');
const tabContents = document.querySelectorAll('.tab-content');

// Upgrades DOM
const multitapLvlEl = document.getElementById('multitap-lvl');
const multitapCostEl = document.getElementById('multitap-cost');
const buyMultitapBtn = document.getElementById('buy-multitap');

const energyLvlEl = document.getElementById('energy-lvl');
const energyCostEl = document.getElementById('energy-cost');
const buyEnergyBtn = document.getElementById('buy-energy');

const passiveLvlEl = document.getElementById('passive-lvl');
const passiveCostEl = document.getElementById('passive-cost');
const buyPassiveBtn = document.getElementById('buy-passive');
const goldSkinStatusEl = document.getElementById('gold-skin-status');
const starsButtons = document.querySelectorAll('[data-stars-item]');

// Crew / Referrals DOM
const refLinkInput = document.getElementById('ref-link-input');
const copyRefBtn = document.getElementById('copy-ref-btn');
const shareRefBtn = document.getElementById('share-ref-btn');
const invitedCountEl = document.getElementById('invited-count');
const refEarnedTotalEl = document.getElementById('ref-earned-total');

// Boosts & Quick Actions
const btnAdBoost = document.getElementById('btn-ad-boost');
const btnOpenShop = document.getElementById('btn-open-shop');
const btnOpenTop = document.getElementById('btn-open-top');
const btnSaveScore = document.getElementById('btn-save-score');
const myRankPill = document.getElementById('my-rank-pill');

// Quests DOM
const claimTask2Btn = document.getElementById('claim-task-2');
const claimTask3Btn = document.getElementById('claim-task-3');
const claimTask4Btn = document.getElementById('claim-task-4');

// Leaderboard Modal DOM
const leaderboardModal = document.getElementById('leaderboard-modal');
const closeLeaderboardBtn = document.getElementById('close-leaderboard-btn');
const leaderboardListEl = document.getElementById('leaderboard-list');
const lbMyRankValEl = document.getElementById('lb-my-rank-val');

function normalizeState(s) {
  if (!s || typeof s !== 'object') s = {};
  s.score = (typeof s.score === 'number' && !isNaN(s.score)) ? s.score : 100;
  s.energy = (typeof s.energy === 'number' && !isNaN(s.energy)) ? s.energy : 500;
  s.maxEnergy = (typeof s.maxEnergy === 'number' && !isNaN(s.maxEnergy)) ? s.maxEnergy : 500;
  s.multitapLvl = Math.max(1, (typeof s.multitapLvl === 'number' && !isNaN(s.multitapLvl)) ? s.multitapLvl : 1);
  s.energyLvl = Math.max(1, (typeof s.energyLvl === 'number' && !isNaN(s.energyLvl)) ? s.energyLvl : 1);
  s.passiveLvl = Math.max(0, (typeof s.passiveLvl === 'number' && !isNaN(s.passiveLvl)) ? s.passiveLvl : 0);
  s.tapsCount = Math.max(0, (typeof s.tapsCount === 'number' && !isNaN(s.tapsCount)) ? s.tapsCount : 0);
  s.invitedCount = Math.max(0, (typeof s.invitedCount === 'number' && !isNaN(s.invitedCount)) ? s.invitedCount : 0);
  s.refEarnedTotal = Math.max(0, (typeof s.refEarnedTotal === 'number' && !isNaN(s.refEarnedTotal)) ? s.refEarnedTotal : 0);
  s.hasGoldSkin = Boolean(s.hasGoldSkin);
  s.claimedTasks = (s.claimedTasks && typeof s.claimedTasks === 'object') ? s.claimedTasks : {};
  s.claimedTasks.task1 = true;
  return s;
}

function applyServerUser(serverUser, rank, keepPendingDelta = false) {
  if (!serverUser) return;
  const tapPower = serverUser.multitap_level || state.multitapLvl || 1;
  const pendingScore = keepPendingDelta ? (pendingTaps * tapPower) : 0;
  const pendingCount = keepPendingDelta ? pendingTaps : 0;

  state.score = (typeof serverUser.balance === 'number' ? serverUser.balance : state.score) + pendingScore;
  state.maxEnergy = typeof serverUser.max_energy === 'number' ? serverUser.max_energy : state.maxEnergy;
  const baseEnergy = typeof serverUser.energy === 'number' ? serverUser.energy : state.energy;
  state.energy = Math.max(0, Math.min(state.maxEnergy, baseEnergy - pendingScore));
  state.multitapLvl = tapPower;
  state.energyLvl = serverUser.energy_level || state.energyLvl;
  state.passiveLvl = typeof serverUser.passive_level === 'number' ? serverUser.passive_level : state.passiveLvl;
  state.tapsCount = (typeof serverUser.taps_count === 'number' ? serverUser.taps_count : state.tapsCount) + pendingCount;
  state.invitedCount = typeof serverUser.referrals_count === 'number' ? serverUser.referrals_count : state.invitedCount;
  state.refEarnedTotal = typeof serverUser.ref_earned_total === 'number' ? serverUser.ref_earned_total : state.refEarnedTotal;
  state.hasGoldSkin = Boolean(serverUser.has_gold_skin);
  if (serverUser.claimed_tasks) {
    state.claimedTasks = { ...state.claimedTasks, ...serverUser.claimed_tasks };
  }
  if (typeof rank === 'number') {
    state.rank = rank;
  }
  lastRegenTick = Date.now();
  normalizeState(state);
  saveState();
  updateUI();
}

function loadState() {
  try {
    const raw = localStorage.getItem('rocket_pocket_save');
    if (raw) {
      const parsed = JSON.parse(raw);
      return normalizeState({ ...DEFAULT_STATE, ...parsed });
    }
  } catch (e) {
    console.error(e);
  }
  return normalizeState({ ...DEFAULT_STATE });
}

function saveState() {
  state.lastSync = Date.now();
  try {
    localStorage.setItem('rocket_pocket_save', JSON.stringify(state));
  } catch (e) {
    console.error(e);
  }
}

// Calculate costs
function getMultitapCost() {
  return Math.floor(100 * Math.pow(1.6, state.multitapLvl - 1));
}

function getEnergyCost() {
  return Math.floor(150 * Math.pow(1.7, state.energyLvl - 1));
}

function getPassiveCost() {
  return Math.floor(250 * Math.pow(2.0, state.passiveLvl));
}

// Haptic feedback
function triggerHaptic(type) {
  if (tg && tg.HapticFeedback) {
    if (type === 'light' || type === 'medium' || type === 'heavy') {
      tg.HapticFeedback.impactOccurred(type);
    } else if (type === 'success' || type === 'error' || type === 'warning') {
      tg.HapticFeedback.notificationOccurred(type);
    }
  }
}

function showNotice(message) {
  if (tg && tg.showAlert) tg.showAlert(message);
  else alert(message);
}

// Backend API Helper
async function apiPost(path, body) {
  if (!BACKEND_API_URL || !tg || !tg.initData) return null;
  const res = await fetch(`${BACKEND_API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ initData: tg.initData, ...body })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

async function fetchUserProfile() {
  if (!BACKEND_API_URL || !tg || !tg.initData) return;
  try {
    const data = await apiPost('/api/user-profile', {});
    if (data && data.ok) {
      applyServerUser(data.user, data.rank, pendingTaps > 0);
      if (data.user && data.user.passive_earned_last_session > 0) {
        showNotice(`🚀 ИИ-Автопилот собрал пока тебя не было: +${data.user.passive_earned_last_session.toLocaleString()} ⚡`);
      }
    }
  } catch (e) {
    console.warn('Profile sync skipped:', e.message);
  }
}

async function flushPendingTaps(showAlertOnDone = false) {
  if (isSyncing) return;
  if (!BACKEND_API_URL || !tg || !tg.initData) {
    if (showAlertOnDone) showNotice("🚀 Прогресс сохранён локально!");
    return;
  }
  const tapsToSync = pendingTaps;
  if (tapsToSync <= 0 && !showAlertOnDone) return;

  isSyncing = true;
  pendingTaps = 0;
  try {
    const data = await apiPost('/api/sync', { tapsDelta: tapsToSync });
    if (data && data.ok) {
      applyServerUser(data.user, data.rank, true);
      if (showAlertOnDone) showNotice("🚀 Бортовой журнал синхронизирован с сервером!");
    }
  } catch (e) {
    pendingTaps += tapsToSync;
    console.warn('Tap sync deferred:', e.message);
    if (showAlertOnDone) showNotice("⚠️ Сервер временно недоступен, данные сохранены на устройстве.");
  } finally {
    isSyncing = false;
  }
}

// Telegram Initialization
function initTelegram() {
  if (tg) {
    tg.expand();
    tg.ready();

    if (tg.themeParams) {
      if (tg.themeParams.bg_color) document.documentElement.style.setProperty('--bg-color', tg.themeParams.bg_color);
      if (tg.themeParams.text_color) document.documentElement.style.setProperty('--text-color', tg.themeParams.text_color);
      if (tg.themeParams.button_color) document.documentElement.style.setProperty('--button-color', tg.themeParams.button_color);
      if (tg.themeParams.button_text_color) document.documentElement.style.setProperty('--button-text-color', tg.themeParams.button_text_color);
    }

    const user = tg.initDataUnsafe && tg.initDataUnsafe.user;
    if (user) {
      userNameEl.innerText = `${user.first_name || ''} ${user.last_name || ''}`.trim() || 'Пилот';
      userUsernameEl.innerText = user.username ? `@${user.username}` : `ID: ${user.id}`;
      userAvatarEl.innerText = (user.first_name ? user.first_name[0] : '🚀').toUpperCase();
      refLinkInput.value = `https://t.me/${BOT_USERNAME}?start=ref_${user.id}`;
    }

    tg.BackButton.onClick(() => {
      if (!leaderboardModal.classList.contains('hidden')) {
        closeLeaderboard();
      } else {
        switchTab('tab-tap');
      }
    });

    fetchUserProfile();
  } else {
    refLinkInput.value = `https://t.me/${BOT_USERNAME}?start=ref_preview`;
    checkLocalPassiveEarnings();
  }
}

function checkLocalPassiveEarnings() {
  if (state.passiveLvl > 0 && state.lastSync) {
    const now = Date.now();
    const secPassed = Math.min(Math.floor((now - state.lastSync) / 1000), 3 * 3600);
    const earned = Math.floor(secPassed * (state.passiveLvl * (120 / 3600)));
    if (earned > 0) {
      state.score += earned;
      saveState();
      setTimeout(() => showNotice(`🚀 ИИ-Автопилот собрал: +${earned} ⚡`), 500);
    }
  }
}

// UI Refresh
function updateUI() {
  scoreCounter.innerText = state.score.toLocaleString();
  energyVal.innerText = state.energy;
  energyMaxVal.innerText = state.maxEnergy;
  maxEnergyDisplay.innerText = state.maxEnergy;
  multitapDisplay.innerText = `+${state.multitapLvl}`;
  passiveRateDisplay.innerText = `${state.passiveLvl * 120}`;

  const energyPercent = (state.energy / Math.max(1, state.maxEnergy)) * 100;
  energyBar.style.width = `${Math.min(100, Math.max(0, energyPercent))}%`;

  if (tapBtn) {
    tapBtn.classList.toggle('gold-skin', Boolean(state.hasGoldSkin));
  }
  if (goldSkinStatusEl) {
    goldSkinStatusEl.innerText = state.hasGoldSkin ? '✅ Активна (x2 тап)' : 'Telegram Stars';
  }
  if (myRankPill) {
    myRankPill.innerText = state.rank ? `#${state.rank}` : '#—';
  }
  if (lbMyRankValEl) {
    lbMyRankValEl.innerText = state.rank ? `#${state.rank}` : '#—';
  }

  // Upgrades
  multitapLvlEl.innerText = state.multitapLvl;
  multitapCostEl.innerText = getMultitapCost().toLocaleString();
  buyMultitapBtn.disabled = state.score < getMultitapCost();
  buyMultitapBtn.style.opacity = state.score < getMultitapCost() ? '0.5' : '1';

  energyLvlEl.innerText = state.energyLvl;
  energyCostEl.innerText = getEnergyCost().toLocaleString();
  buyEnergyBtn.disabled = state.score < getEnergyCost();
  buyEnergyBtn.style.opacity = state.score < getEnergyCost() ? '0.5' : '1';

  passiveLvlEl.innerText = state.passiveLvl;
  passiveCostEl.innerText = getPassiveCost().toLocaleString();
  buyPassiveBtn.disabled = state.score < getPassiveCost();
  buyPassiveBtn.style.opacity = state.score < getPassiveCost() ? '0.5' : '1';

  // Crew
  invitedCountEl.innerText = state.invitedCount;
  refEarnedTotalEl.innerText = state.refEarnedTotal.toLocaleString();

  // Tasks UI update
  if (state.claimedTasks.task2) {
    claimTask2Btn.className = 'task-btn completed';
    claimTask2Btn.innerText = 'Выполнено ✓';
    claimTask2Btn.disabled = true;
  } else if (state.tapsCount >= 50) {
    claimTask2Btn.className = 'task-btn claim-ready';
    claimTask2Btn.innerText = '🎁 Забрать +300 ⚡';
    claimTask2Btn.disabled = false;
  } else {
    claimTask2Btn.className = 'task-btn in-progress';
    claimTask2Btn.innerText = `${state.tapsCount} / 50`;
    claimTask2Btn.disabled = false;
  }

  const hasUpgrade = (state.multitapLvl > 1 || state.energyLvl > 1 || state.passiveLvl > 0);
  if (state.claimedTasks.task3) {
    claimTask3Btn.className = 'task-btn completed';
    claimTask3Btn.innerText = 'Выполнено ✓';
    claimTask3Btn.disabled = true;
  } else if (hasUpgrade) {
    claimTask3Btn.className = 'task-btn claim-ready';
    claimTask3Btn.innerText = '🎁 Забрать +500 ⚡';
    claimTask3Btn.disabled = false;
  } else {
    claimTask3Btn.className = 'task-btn in-progress';
    claimTask3Btn.innerText = 'Купить модуль';
    claimTask3Btn.disabled = false;
  }

  if (state.claimedTasks.task4) {
    claimTask4Btn.className = 'task-btn completed';
    claimTask4Btn.innerText = 'Выполнено ✓';
    claimTask4Btn.disabled = true;
  } else if (state.invitedCount >= 1) {
    claimTask4Btn.className = 'task-btn claim-ready';
    claimTask4Btn.innerText = '🎁 Забрать +1,000 ⚡';
    claimTask4Btn.disabled = false;
  } else {
    claimTask4Btn.className = 'task-btn in-progress';
    claimTask4Btn.innerText = 'Пригласить';
    claimTask4Btn.disabled = false;
  }
}

// Switch tabs
function switchTab(targetId) {
  if (leaderboardModal && !leaderboardModal.classList.contains('hidden')) {
    leaderboardModal.classList.add('hidden');
  }
  tabButtons.forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tab === targetId);
  });
  tabContents.forEach(tab => {
    tab.classList.toggle('active', tab.id === targetId);
  });

  if (tg) {
    if (targetId === 'tab-tap') tg.BackButton.hide();
    else tg.BackButton.show();
  }
}

tabButtons.forEach(btn => {
  btn.addEventListener('click', () => {
    triggerHaptic('light');
    switchTab(btn.dataset.tab);
  });
});

// Anti-Cheat: Tap Throttling (Rate Limiting: max 12 taps/sec)
let lastTapTimestamp = 0;
const MIN_TAP_INTERVAL_MS = 75;

function handleTap(e) {
  const now = Date.now();
  if (now - lastTapTimestamp < MIN_TAP_INTERVAL_MS) {
    return;
  }
  lastTapTimestamp = now;

  const tapPower = state.multitapLvl;
  if (state.energy < tapPower) {
    triggerHaptic('error');
    return;
  }

  state.score += tapPower;
  state.energy = Math.max(0, state.energy - tapPower);
  state.tapsCount += 1;
  pendingTaps += 1;

  updateUI();
  triggerHaptic('medium');
  spawnFloatingNumber(e, `+${tapPower}`);
  saveState();
}

function spawnFloatingNumber(e, text) {
  const rect = tapBtn.getBoundingClientRect();
  const floatEl = document.createElement('div');
  floatEl.className = 'floating-number';
  floatEl.innerText = text;

  let clientX = e.clientX;
  let clientY = e.clientY;

  if (e.touches && e.touches.length > 0) {
    clientX = e.touches[0].clientX;
    clientY = e.touches[0].clientY;
  }

  if (!clientX || !clientY) {
    clientX = rect.left + rect.width / 2;
    clientY = rect.top + rect.height / 2;
  }

  floatEl.style.left = `${clientX}px`;
  floatEl.style.top = `${clientY}px`;
  document.body.appendChild(floatEl);

  setTimeout(() => floatEl.remove(), 750);
}

tapBtn.addEventListener('pointerdown', (e) => {
  e.preventDefault();
  handleTap(e);
});

// Energy Regen (synced with server formula: 1.7 + 0.3/lvl per sec, real elapsed time) + Periodic Sync
function tickEnergyRegen() {
  const now = Date.now();
  const dtSec = Math.max(0, (now - lastRegenTick) / 1000);
  lastRegenTick = now;

  if (state.energy < state.maxEnergy && dtSec > 0) {
    const ratePerSec = 1.7 + Math.max(0, state.energyLvl - 1) * 0.3;
    energyCarry += dtSec * ratePerSec;
    const whole = Math.floor(energyCarry);
    if (whole >= 1) {
      energyCarry -= whole;
      state.energy = Math.min(state.maxEnergy, state.energy + whole);
      updateUI();
    }
  } else {
    energyCarry = 0;
  }
}

setInterval(tickEnergyRegen, 1000);

setInterval(() => {
  if (pendingTaps > 0) {
    flushPendingTaps(false);
  }
}, 3000);

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') {
    if (pendingTaps > 0) flushPendingTaps(false);
  } else if (document.visibilityState === 'visible') {
    tickEnergyRegen();
    if (tg && tg.initData) fetchUserProfile();
  }
});

// Server-Authoritative Upgrades
async function handleUpgrade(upgradeType, localApplyFn) {
  if (BACKEND_API_URL && tg && tg.initData) {
    try {
      await flushPendingTaps(false);
      const data = await apiPost('/api/buy-upgrade', { upgradeType });
      if (data && data.ok) {
        applyServerUser(data.user, data.rank);
        triggerHaptic('success');
        return;
      }
    } catch (e) {
      triggerHaptic('error');
      showNotice(`⚠️ ${e.message}`);
      return;
    }
  }
  localApplyFn();
}

buyMultitapBtn.addEventListener('click', () => {
  handleUpgrade('multitap', () => {
    const cost = getMultitapCost();
    if (state.score >= cost) {
      state.score -= cost;
      state.multitapLvl += 1;
      triggerHaptic('success');
      saveState();
      updateUI();
    } else {
      triggerHaptic('error');
    }
  });
});

buyEnergyBtn.addEventListener('click', () => {
  handleUpgrade('energy', () => {
    const cost = getEnergyCost();
    if (state.score >= cost) {
      state.score -= cost;
      state.energyLvl += 1;
      state.maxEnergy += 100;
      state.energy = state.maxEnergy;
      triggerHaptic('success');
      saveState();
      updateUI();
    } else {
      triggerHaptic('error');
    }
  });
});

buyPassiveBtn.addEventListener('click', () => {
  handleUpgrade('passive', () => {
    const cost = getPassiveCost();
    if (state.score >= cost) {
      state.score -= cost;
      state.passiveLvl += 1;
      triggerHaptic('success');
      saveState();
      updateUI();
    } else {
      triggerHaptic('error');
    }
  });
});

// In-App Telegram Stars Purchases
starsButtons.forEach((btn) => {
  btn.addEventListener('click', async () => {
    if (isPurchasingStars) return;
    const itemId = btn.dataset.starsItem;
    triggerHaptic('medium');

    if (!BACKEND_API_URL || !tg || !tg.initData) {
      showNotice("⭐️ Покупка за Telegram Stars доступна внутри Telegram Mini App (@" + BOT_USERNAME + ").");
      return;
    }

    isPurchasingStars = true;
    btn.disabled = true;
    try {
      const data = await apiPost('/api/create-stars-invoice', { itemId });
      if (!data || !data.invoiceLink) {
        showNotice("❌ Не удалось создать счёт оплаты.");
        return;
      }

      if (typeof tg.openInvoice === 'function') {
        tg.openInvoice(data.invoiceLink, async (status) => {
          if (status === 'paid') {
            triggerHaptic('success');
            await fetchUserProfile();
            showNotice(`🌟 Успешно оплачено! Бонусы «${data.item.title}» уже активированы на корабле!`);
          } else if (status === 'failed') {
            triggerHaptic('error');
            showNotice("❌ Оплата не прошла. Попробуй ещё раз.");
          }
        });
      } else {
        tg.openTelegramLink(data.invoiceLink);
      }
    } catch (e) {
      triggerHaptic('error');
      showNotice(`❌ Ошибка оплаты: ${e.message}`);
    } finally {
      isPurchasingStars = false;
      btn.disabled = false;
    }
  });
});

// Quick Shortcuts: Open Stars Shop & Open Leaderboard
if (btnOpenShop) {
  btnOpenShop.addEventListener('click', () => {
    triggerHaptic('light');
    switchTab('tab-upgrades');
    const hangar = document.getElementById('stars-hangar-section');
    if (hangar) {
      setTimeout(() => hangar.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
    }
  });
}

function closeLeaderboard() {
  leaderboardModal.classList.add('hidden');
  if (tg) {
    const activeTab = document.querySelector('.tab-btn.active');
    if (activeTab && activeTab.dataset.tab === 'tab-tap') tg.BackButton.hide();
  }
}

async function openLeaderboard() {
  triggerHaptic('light');
  leaderboardModal.classList.remove('hidden');
  if (tg) tg.BackButton.show();
  leaderboardListEl.innerHTML = '<div class="lb-loading">Загрузка галактического рейтинга...</div>';

  await flushPendingTaps(false);

  try {
    let res;
    if (tg && tg.initData) {
      res = await fetch(`${BACKEND_API_URL}/api/leaderboard`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ initData: tg.initData })
      });
    } else {
      res = await fetch(`${BACKEND_API_URL}/api/leaderboard`);
    }
    const data = await res.json();
    const list = (data && data.leaderboard) || [];

    if (!list.length) {
      leaderboardListEl.innerHTML = '<div class="lb-loading">Рейтинг пока пуст — стань первым пилотом!</div>';
      return;
    }

    const medals = ['🥇', '🥈', '🥉'];
    leaderboardListEl.innerHTML = '';

    list.forEach((pilot) => {
      const row = document.createElement('div');
      const isMe = Boolean(pilot.is_me);
      row.className = 'lb-row' + (isMe ? ' is-me' : '');

      const left = document.createElement('div');
      left.className = 'lb-left';

      const rankSpan = document.createElement('span');
      rankSpan.className = 'lb-rank';
      rankSpan.innerText = pilot.rank <= 3 ? medals[pilot.rank - 1] : `#${pilot.rank}`;

      const nameSpan = document.createElement('span');
      nameSpan.className = 'lb-name';
      nameSpan.innerText = (pilot.has_gold_skin ? '👑 ' : '') + pilot.display_name + (isMe ? ' (Вы)' : '');

      left.appendChild(rankSpan);
      left.appendChild(nameSpan);

      const scoreSpan = document.createElement('span');
      scoreSpan.className = 'lb-score';
      scoreSpan.innerText = `${Number(pilot.balance).toLocaleString()} ⚡`;

      row.appendChild(left);
      row.appendChild(scoreSpan);
      leaderboardListEl.appendChild(row);
    });
  } catch (e) {
    leaderboardListEl.innerHTML = '<div class="lb-loading">⚠️ Не удалось загрузить рейтинг с сервера.</div>';
  }
}

if (btnOpenTop) btnOpenTop.addEventListener('click', openLeaderboard);
if (closeLeaderboardBtn) closeLeaderboardBtn.addEventListener('click', closeLeaderboard);
if (leaderboardModal) {
  leaderboardModal.addEventListener('click', (e) => {
    if (e.target === leaderboardModal) closeLeaderboard();
  });
}

// Adsgram / Boost (No free exploit on ad failure/block)
btnAdBoost.addEventListener('click', () => {
  triggerHaptic('medium');
  const completeBoost = async () => {
    if (BACKEND_API_URL && tg && tg.initData) {
      try {
        const data = await apiPost('/api/ad-boost', {});
        if (data && data.ok) {
          applyServerUser(data.user);
          triggerHaptic('success');
          showNotice("📺 Реклама просмотрена! Плазменный бак заправлен на 100%!");
          return;
        }
      } catch (e) {
        triggerHaptic('warning');
        showNotice(`⏳ ${e.message}`);
        return;
      }
    }
    state.energy = state.maxEnergy;
    saveState();
    updateUI();
    triggerHaptic('success');
    showNotice("⚡ Бак мгновенно заправлен на 100%!");
  };

  if (window.Adsgram) {
    const AdController = window.Adsgram.init({ blockId: "int-test" });
    AdController.show()
      .then(() => completeBoost())
      .catch(() => {
        triggerHaptic('error');
        showNotice("📺 Просмотр рекламы не завершён или заблокирован. Попробуй снова.");
      });
  } else {
    triggerHaptic('error');
    showNotice("📺 Рекламный модуль Adsgram сейчас недоступен.");
  }
});

// Referrals
copyRefBtn.addEventListener('click', () => {
  refLinkInput.select();
  navigator.clipboard.writeText(refLinkInput.value).then(() => {
    triggerHaptic('success');
    copyRefBtn.innerText = "Скопировано!";
    setTimeout(() => { copyRefBtn.innerText = "Копия"; }, 2000);
  });
});

shareRefBtn.addEventListener('click', () => {
  triggerHaptic('medium');
  const shareUrl = refLinkInput.value;
  const shareText = "🚀 Летим со мной в RocketPocket! Залетай в экипаж и забирай стартовый бонус 250 ⚡ энергии!";
  const tgShareUrl = `https://t.me/share/url?url=${encodeURIComponent(shareUrl)}&text=${encodeURIComponent(shareText)}`;
  if (tg) tg.openTelegramLink(tgShareUrl);
  else window.open(tgShareUrl, '_blank');
});

// Tasks
async function handleQuestClaim(taskId, reward, localCheckFn) {
  if (BACKEND_API_URL && tg && tg.initData) {
    try {
      await flushPendingTaps(false);
      const data = await apiPost('/api/claim-quest', { taskId });
      if (data && data.ok) {
        applyServerUser(data.user, data.rank);
        triggerHaptic('success');
        showNotice(`🎁 Награда +${data.reward} ⚡ получена!`);
        return;
      }
    } catch (e) {
      triggerHaptic('warning');
      showNotice(`⚠️ ${e.message}`);
      return;
    }
  }
  localCheckFn();
}

claimTask2Btn.addEventListener('click', () => {
  if (state.tapsCount < 50 && !state.claimedTasks.task2) {
    showNotice(`Сделай ещё ${50 - state.tapsCount} тапов по ракете!`);
    return;
  }
  handleQuestClaim('task2', 300, () => {
    if (state.tapsCount >= 50 && !state.claimedTasks.task2) {
      state.score += 300;
      state.claimedTasks.task2 = true;
      triggerHaptic('success');
      saveState();
      updateUI();
    }
  });
});

claimTask3Btn.addEventListener('click', () => {
  const hasUpgrade = (state.multitapLvl > 1 || state.energyLvl > 1 || state.passiveLvl > 0);
  if (!hasUpgrade && !state.claimedTasks.task3) {
    showNotice("Купи хотя бы одно улучшение во вкладке 'Цех'!");
    return;
  }
  handleQuestClaim('task3', 500, () => {
    if (hasUpgrade && !state.claimedTasks.task3) {
      state.score += 500;
      state.claimedTasks.task3 = true;
      triggerHaptic('success');
      saveState();
      updateUI();
    }
  });
});

claimTask4Btn.addEventListener('click', () => {
  if (state.invitedCount >= 1 && !state.claimedTasks.task4) {
    handleQuestClaim('task4', 1000, () => {
      state.score += 1000;
      state.claimedTasks.task4 = true;
      triggerHaptic('success');
      saveState();
      updateUI();
    });
  } else {
    switchTab('tab-crew');
  }
});

// Sync Button
btnSaveScore.addEventListener('click', () => {
  triggerHaptic('success');
  flushPendingTaps(true);
});

// -------------------------------------------------------------
// Idea Terminal / CUP Module (100% Legal & Safe - Plain Text)
// -------------------------------------------------------------
let selectedTag = "Геймплей";
const ideaTextarea = document.getElementById('idea-textarea');
const charCounter = document.getElementById('char-counter');
const dictateBtn = document.getElementById('dictate-btn');
const dictateIcon = document.getElementById('dictate-icon');
const dictateText = document.getElementById('dictate-text');
const submitIdeaBtn = document.getElementById('submit-idea-btn');
const tagChips = document.querySelectorAll('.tag-chip');

if (tagChips) {
  tagChips.forEach(chip => {
    chip.addEventListener('click', () => {
      triggerHaptic('light');
      tagChips.forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      selectedTag = chip.dataset.tag || "Идея";
    });
  });
}

if (ideaTextarea) {
  ideaTextarea.addEventListener('input', () => {
    charCounter.innerText = `${ideaTextarea.value.length} / 350`;
  });
}

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let isDictating = false;

if (SpeechRecognition) {
  try {
    recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = 'ru-RU';

    recognition.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; ++i) {
        if (event.results[i].isFinal) {
          const phrase = event.results[i][0].transcript.trim();
          if (phrase) {
            ideaTextarea.value += (ideaTextarea.value ? ' ' : '') + phrase;
          }
        }
      }
      charCounter.innerText = `${ideaTextarea.value.length} / 350`;
    };

    recognition.onerror = () => stopDictation();
    recognition.onend = () => { if (isDictating) stopDictation(); };
  } catch (e) {
    console.error('Speech recognition init error:', e);
  }
}

function startDictation() {
  if (!recognition) {
    showNotice("Голосовой ввод не поддерживается данным браузером. Ты можешь напечатать идею текстом!");
    return;
  }
  try {
    isDictating = true;
    recognition.start();
    dictateBtn.classList.add('is-recording');
    dictateIcon.innerText = "⏹";
    dictateText.innerText = "Слушаю...";
    triggerHaptic('heavy');
  } catch (e) {
    stopDictation();
  }
}

function stopDictation() {
  isDictating = false;
  if (recognition) {
    try { recognition.stop(); } catch (e) {}
  }
  dictateBtn.classList.remove('is-recording');
  dictateIcon.innerText = "🎙";
  dictateText.innerText = "Голосовой ввод";
  triggerHaptic('light');
}

if (dictateBtn) {
  dictateBtn.addEventListener('click', () => {
    if (!isDictating) startDictation();
    else stopDictation();
  });
}

let lastFeedbackSubmit = 0;

if (submitIdeaBtn) {
  submitIdeaBtn.addEventListener('click', async () => {
    const rawText = ideaTextarea.value.trim();
    if (!rawText) {
      triggerHaptic('error');
      showNotice("Сначала напиши или надиктуй свою идею!");
      return;
    }

    const now = Date.now();
    if (now - lastFeedbackSubmit < 5000) {
      showNotice("Подожди несколько секунд перед отправкой следующего донесения!");
      return;
    }
    lastFeedbackSubmit = now;

    if (isDictating) stopDictation();

    let sentToBackend = false;
    if (BACKEND_API_URL && tg && tg.initData) {
      try {
        const formData = new FormData();
        formData.append('initData', tg.initData);
        formData.append('tag', selectedTag);
        formData.append('text', rawText);
        const resp = await fetch(`${BACKEND_API_URL}/api/submit-feedback`, {
          method: 'POST',
          body: formData
        });
        sentToBackend = resp.ok;
      } catch (e) {
        console.warn('Backend feedback dispatch failed:', e);
      }
    }

    ideaTextarea.value = '';
    charCounter.innerText = '0 / 350';
    triggerHaptic('success');

    if (sentToBackend) {
      showNotice("🛰 Донесение доставлено в Штаб! Спасибо за идею для RocketPocket.");
    } else {
      showNotice("🛰 Донесение сохранено в бортовой журнал ЦУП!");
    }
  });
}

// Start app
window.addEventListener('DOMContentLoaded', () => {
  initTelegram();
  updateUI();
});
