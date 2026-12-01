// Telegram WebApp SDK
const tg = window.Telegram ? window.Telegram.WebApp : null;
const BOT_USERNAME = "TheRocketPocketBot";

// Optional backend URL (used when served locally/via tunnel or ?api= param; zero bot tokens in client JS)
const urlParams = new URLSearchParams(window.location.search);
const BACKEND_API_URL = urlParams.get('api') || (
  ['localhost', '127.0.0.1'].includes(window.location.hostname) || window.location.hostname.endsWith('.pinggy.net')
    ? window.location.origin
    : ''
);

// Game State with Persistent Local Storage
const DEFAULT_STATE = {
  score: 100,
  energy: 100,
  maxEnergy: 100,
  multitapLvl: 1,
  energyLvl: 1,
  passiveLvl: 0,
  tapsCount: 0,
  invitedCount: 0,
  refEarnedTotal: 0,
  lastSync: Date.now(),
  claimedTasks: {
    task1: true,
    task2: false,
    task3: false,
    task4: false
  }
};

let state = loadState();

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
const buyStarsBtn = document.getElementById('buy-stars');

// Crew / Referrals DOM
const refLinkInput = document.getElementById('ref-link-input');
const copyRefBtn = document.getElementById('copy-ref-btn');
const shareRefBtn = document.getElementById('share-ref-btn');
const invitedCountEl = document.getElementById('invited-count');
const refEarnedTotalEl = document.getElementById('ref-earned-total');

// Boosts & Actions
const btnAdBoost = document.getElementById('btn-ad-boost');
const btnSaveScore = document.getElementById('btn-save-score');

// Quests DOM
const claimTask2Btn = document.getElementById('claim-task-2');
const claimTask3Btn = document.getElementById('claim-task-3');
const claimTask4Btn = document.getElementById('claim-task-4');

// Voice / CUP DOM






function normalizeState(s) {
  if (!s || typeof s !== 'object') s = {};
  s.score = (typeof s.score === 'number' && !isNaN(s.score)) ? s.score : 100;
  s.energy = (typeof s.energy === 'number' && !isNaN(s.energy)) ? s.energy : 100;
  s.maxEnergy = (typeof s.maxEnergy === 'number' && !isNaN(s.maxEnergy)) ? s.maxEnergy : 100;
  s.multitapLvl = Math.max(1, (typeof s.multitapLvl === 'number' && !isNaN(s.multitapLvl)) ? s.multitapLvl : 1);
  s.energyLvl = Math.max(1, (typeof s.energyLvl === 'number' && !isNaN(s.energyLvl)) ? s.energyLvl : 1);
  s.passiveLvl = Math.max(0, (typeof s.passiveLvl === 'number' && !isNaN(s.passiveLvl)) ? s.passiveLvl : 0);
  s.tapsCount = Math.max(0, (typeof s.tapsCount === 'number' && !isNaN(s.tapsCount)) ? s.tapsCount : 0);
  s.invitedCount = Math.max(0, (typeof s.invitedCount === 'number' && !isNaN(s.invitedCount)) ? s.invitedCount : 0);
  s.refEarnedTotal = Math.max(0, (typeof s.refEarnedTotal === 'number' && !isNaN(s.refEarnedTotal)) ? s.refEarnedTotal : 0);
  s.claimedTasks = (s.claimedTasks && typeof s.claimedTasks === 'object') ? s.claimedTasks : {};
  s.claimedTasks.task1 = true;
  return s;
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

      const myRefLink = `https://t.me/${BOT_USERNAME}?start=ref_${user.id}`;
      refLinkInput.value = myRefLink;
    }

    tg.BackButton.onClick(() => {
      switchTab('tab-tap');
    });
  } else {
    refLinkInput.value = `https://t.me/${BOT_USERNAME}?start=ref_preview`;
  }

  checkPassiveEarnings();
}

function checkPassiveEarnings() {
  if (state.passiveLvl > 0 && state.lastSync) {
    const now = Date.now();
    const secPassed = Math.min(Math.floor((now - state.lastSync) / 1000), 3 * 3600);
    const earned = Math.floor(secPassed * (state.passiveLvl * 0.033));
    if (earned > 0) {
      state.score += earned;
      saveState();
      setTimeout(() => {
        if (tg) tg.showAlert(`🚀 ИИ-Автопилот собрал пока ты отдыхал: +${earned} ⚡`);
        else alert(`🚀 ИИ-Автопилот собрал: +${earned} ⚡`);
      }, 500);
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

  const energyPercent = (state.energy / state.maxEnergy) * 100;
  energyBar.style.width = `${Math.min(100, Math.max(0, energyPercent))}%`;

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

// Tap handling
function handleTap(e) {
  const now = Date.now();
  if (now - lastTapTimestamp < MIN_TAP_INTERVAL_MS) {
    return; // Drop autoclicker bursts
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

  setTimeout(() => {
    floatEl.remove();
  }, 750);
}

tapBtn.addEventListener('pointerdown', (e) => {
  e.preventDefault();
  handleTap(e);
});

// Energy Regen
setInterval(() => {
  if (state.energy < state.maxEnergy) {
    state.energy = Math.min(state.maxEnergy, state.energy + 2);
    updateUI();
  }
}, 1200);

// Upgrades
buyMultitapBtn.addEventListener('click', () => {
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

buyEnergyBtn.addEventListener('click', () => {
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

buyPassiveBtn.addEventListener('click', () => {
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

// Stars Demo
buyStarsBtn.addEventListener('click', () => {
  triggerHaptic('medium');
  if (tg) {
    tg.showConfirm("Купить 'Золотую обшивку' за 50 Telegram Stars?", (confirmed) => {
      if (confirmed) {
        state.multitapLvl *= 2;
        triggerHaptic('success');
        saveState();
        updateUI();
        tg.showAlert("🌟 Золотая обшивка активирована! Сила тапа удвоена!");
      }
    });
  } else {
    if (confirm("Купить Золотую обшивку за 50 Telegram Stars?")) {
      state.multitapLvl *= 2;
      saveState();
      updateUI();
      alert("🌟 Золотая обшивка активирована!");
    }
  }
});

// Adsgram / Boost
btnAdBoost.addEventListener('click', () => {
  triggerHaptic('medium');
  if (window.Adsgram) {
    const AdController = window.Adsgram.init({ blockId: "int-test" });
    AdController.show().then(() => {
      state.energy = state.maxEnergy;
      state.score += 150;
      saveState();
      updateUI();
      triggerHaptic('success');
      if (tg) tg.showAlert("📺 Реклама просмотрена! Бак на 100% полон +150 ⚡!");
    }).catch(() => {
      state.energy = state.maxEnergy;
      saveState();
      updateUI();
      if (tg) tg.showAlert("⚡ Бак мгновенно заправлен на 100%!");
    });
  } else {
    state.energy = state.maxEnergy;
    saveState();
    updateUI();
    if (tg) tg.showAlert("⚡ Бак мгновенно заправлен на 100%!");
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
claimTask2Btn.addEventListener('click', () => {
  if (state.tapsCount >= 50 && !state.claimedTasks.task2) {
    state.score += 300;
    state.claimedTasks.task2 = true;
    claimTask2Btn.innerText = "Выполнено ✓";
    claimTask2Btn.classList.add('completed');
    claimTask2Btn.disabled = true;
    triggerHaptic('success');
    saveState();
    updateUI();
  } else if (!state.claimedTasks.task2) {
    const rem = 50 - state.tapsCount;
    if (tg) tg.showAlert(`Сделай ещё ${rem} тапов по ракете!`);
  }
});

claimTask3Btn.addEventListener('click', () => {
  if ((state.multitapLvl > 1 || state.energyLvl > 1 || state.passiveLvl > 0) && !state.claimedTasks.task3) {
    state.score += 500;
    state.claimedTasks.task3 = true;
    claimTask3Btn.innerText = "Выполнено ✓";
    claimTask3Btn.classList.add('completed');
    claimTask3Btn.disabled = true;
    triggerHaptic('success');
    saveState();
    updateUI();
  } else if (!state.claimedTasks.task3) {
    if (tg) tg.showAlert("Купи хотя бы одно улучшение во вкладке 'Цех'!");
  }
});

claimTask4Btn.addEventListener('click', () => {
  switchTab('tab-crew');
});

// Send Log to Backend / Save locally (Zero Bot Tokens in frontend)
async function sendDataToBot() {
  triggerHaptic('success');
  saveState();

  if (BACKEND_API_URL && tg && tg.initData) {
    try {
      const res = await fetch(`${BACKEND_API_URL}/api/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          initData: tg.initData,
          score: state.score,
          multitapLvl: state.multitapLvl,
          energyLvl: state.energyLvl,
          passiveLvl: state.passiveLvl
        })
      });
      if (res.ok) {
        if (tg) tg.showAlert("🚀 Бортовой журнал синхронизирован с сервером!");
        return;
      }
    } catch (e) {
      console.warn('Backend sync unavailable, saved locally:', e);
    }
  }

  if (tg && tg.showAlert) {
    tg.showAlert("🚀 Прогресс сохранён на устройстве! Рейтинг и покупки Stars доступны в меню бота @" + BOT_USERNAME);
  } else {
    alert("🚀 Прогресс сохранён!");
  }
}

btnSaveScore.addEventListener('click', sendDataToBot);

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

// Tag chip selection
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

// Live character counter
if (ideaTextarea) {
  ideaTextarea.addEventListener('input', () => {
    const len = ideaTextarea.value.length;
    charCounter.innerText = len + " / 350";
  });
}

// Voice-to-Text Dictation (Directly into textarea, NO audio stored or sent)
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
      charCounter.innerText = ideaTextarea.value.length + " / 350";
    };

    recognition.onerror = (e) => {
      console.warn('Speech recognition status:', e.error);
      stopDictation();
    };

    recognition.onend = () => {
      if (isDictating) stopDictation();
    };
  } catch (e) {
    console.error('Speech recognition init error:', e);
  }
}

function startDictation() {
  if (!recognition) {
    if (tg) tg.showAlert("Голосовой ввод не поддерживается данным браузером. Ты можешь напечатать идею текстом!");
    else alert("Голосовой ввод не поддерживается. Введи текст вручную!");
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
    console.error(e);
    stopDictation();
  }
}

function stopDictation() {
  isDictating = false;
  if (recognition) {
    try { recognition.stop(); } catch(e) {}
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

// Submit Idea (Clean, anonymized text payload)
let lastFeedbackSubmit = 0;

if (submitIdeaBtn) {
  submitIdeaBtn.addEventListener('click', async () => {
    const rawText = ideaTextarea.value.trim();
    if (!rawText) {
      triggerHaptic('error');
      if (tg) tg.showAlert("Сначала напиши или надиктуй свою идею!");
      else alert("Сначала напиши или надиктуй свою идею!");
      return;
    }

    const now = Date.now();
    if (now - lastFeedbackSubmit < 5000) {
      if (tg) tg.showAlert("Подожди несколько секунд перед отправкой следующего донесения!");
      return;
    }
    lastFeedbackSubmit = now;

    if (isDictating) stopDictation();

    // Reward player +100 energy
    state.score += 100;
    saveState();
    updateUI();
    triggerHaptic('success');

    // Clean, escaped content
    const sanitizedText = rawText.replace(/[<>&]/g, (c) => {
      return {'<': '&lt;', '>': '&gt;', '&': '&amp;'}[c];
    });

    try {
      const savedIdeas = JSON.parse(localStorage.getItem('rp_ideas') || '[]');
      savedIdeas.push({ tag: selectedTag, text: sanitizedText, createdAt: Date.now() });
      localStorage.setItem('rp_ideas', JSON.stringify(savedIdeas.slice(-20)));
    } catch (e) {
      console.warn(e);
    }

    let sentToBackend = false;
    if (BACKEND_API_URL && tg && tg.initData) {
      try {
        const formData = new FormData();
        formData.append('initData', tg.initData);
        formData.append('text', `[#${selectedTag}] ${sanitizedText}`);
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
    const msg = sentToBackend
      ? "🛰 Донесение доставлено в Штаб! Тебе начислено +100 ⚡ энергии на баланс."
      : "🛰 Донесение записано в бортовой журнал ЦУП! Тебе начислено +100 ⚡ энергии на баланс.";
    if (tg) tg.showAlert(msg);
    else alert(msg);
  });
}

// Start app
window.addEventListener('DOMContentLoaded', () => {
  initTelegram();
  updateUI();
});
