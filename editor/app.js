/**
 * AI-Rover Studio — Main Application Controller.
 *
 * Includes:
 *   - Scratch-style Blockly workspace (Zelos renderer + circular category dots)
 *   - Live WebSocket telemetry + AI X-Ray (live confidence slider & probability bars)
 *   - Built-in Sound & Voice synthesizer (Web Audio API + Web Speech API, 100% offline)
 *   - Live Code Bridge drawer (shows readable real code behind Scratch blocks)
 *   - Built-in "Teach My Rover AI" modal (Capture / Burst x5 / Upload Photos / 1s CPU Train)
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'ai_rover_studio_workspace_v2';
  const KEYBINDS_STORAGE_KEY = 'ai_rover_studio_keybinds_v1';
  const PANEL_WIDTH_STORAGE_KEY = 'ai_rover_studio_panel_w_v1';
  const GAMEPAD_MAP_STORAGE_KEY = 'ai_rover_studio_gamepad_map_v3';
  const AUDIO_ROUTE_STORAGE_KEY = 'ai_rover_studio_audio_route_v1';
  const PALETTE_MODE_STORAGE_KEY = 'ai_rover_studio_palette_mode_v1';

  const uiIcon = (id) => `<svg class="ui-ico" aria-hidden="true"><use href="#ico-${id}"></use></svg>`;

  const GAMEPAD_ACTIONS = [
    { id: 'forward', label: 'Drive Forward' },
    { id: 'backward', label: 'Drive Backward' },
    { id: 'left', label: 'Turn Left' },
    { id: 'right', label: 'Turn Right' },
    { id: 'stop', label: 'Emergency Stop' },
    { id: 'turbo', label: 'Turbo Boost (100%)' },
    { id: 'speed_down', label: 'Speed Down (-15%)' },
    { id: 'speed_up', label: 'Speed Up (+15%)' },
    { id: 'sound_1', label: 'Sound Slot 1', hasSound: true },
    { id: 'sound_2', label: 'Sound Slot 2', hasSound: true },
    { id: 'sound_3', label: 'Sound Slot 3', hasSound: true },
    { id: 'sound_4', label: 'Sound Slot 4', hasSound: true },
    { id: 'led_cycle', label: 'Cycle Hub LED', hasSound: true },
    { id: 'take_photo', label: 'Take Evidence Photo' },
    { id: 'run_toggle', label: 'Run / Stop Scratch' },
    { id: 'r2_a_fwd', label: 'Robot 2: Motor A + (Crane Up)' },
    { id: 'r2_a_rev', label: 'Robot 2: Motor A - (Crane Down)' },
    { id: 'r2_b_fwd', label: 'Robot 2: Motor B + (Claw/Turret +)' },
    { id: 'r2_b_rev', label: 'Robot 2: Motor B - (Claw/Turret -)' }
  ];

  const DEFAULT_GAMEPAD_MAP = {
    forward: 'dpad_up',
    backward: 'dpad_down',
    left: 'dpad_left',
    right: 'dpad_right',
    stop: 'b',
    turbo: '',
    speed_down: 'lb',
    speed_up: 'rb',
    sound_1: 'a',
    sound_2: 'x',
    sound_3: '',
    sound_4: '',
    led_cycle: 'y',
    take_photo: '',
    run_toggle: 'start',
    r2_a_fwd: '',
    r2_a_rev: '',
    r2_b_fwd: '',
    r2_b_rev: ''
  };

  const DEFAULT_GAMEPAD_SOUNDS = {
    sound_1: 'horn',
    sound_2: 'siren',
    sound_3: 'owl',
    sound_4: 'fart',
    led_cycle: ''
  };

  function formatGpBtnLabel(btnId) {
    const m = {
      a: 'A', b: 'B', x: 'X', y: 'Y',
      lb: 'LB', rb: 'RB', lt_btn: 'LT', rt_btn: 'RT',
      back: 'BACK', start: 'START', guide: 'XBOX',
      ls: 'L-CLICK', rs: 'R-CLICK',
      dpad_up: 'D-UP', dpad_down: 'D-DOWN', dpad_left: 'D-LEFT', dpad_right: 'D-RIGHT',
      ls_up: 'L-STICK ↑', ls_down: 'L-STICK ↓', ls_left: 'L-STICK ←', ls_right: 'L-STICK →',
      rs_up: 'R-STICK ↑', rs_down: 'R-STICK ↓', rs_left: 'R-STICK ←', rs_right: 'R-STICK →'
    };
    const key = String(btnId || '').trim().toLowerCase();
    if (!key) return '—';
    return m[key] || key.toUpperCase();
  }

  let gamepadMap = { ...DEFAULT_GAMEPAD_MAP };
  let gamepadSounds = { ...DEFAULT_GAMEPAD_SOUNDS };
  let audioRoute = 'pc'; // 'pc' | 'phone' | 'both'
  let speakerCount = 0;
  let walkieActive = false;
  let walkieStream = null;
  let walkieCtx = null;
  let walkieProc = null;
  let gamepadStickDrive = true;
  let gamepadRightStickR2 = true;
  let gpListeningAction = null;
  let activeHwSlot = 'robot1';
  let manualRobotTarget = 'all';
  let activeFsCam = null;
  const parallelRunTokens = new Set();

  const CYR_TRANSLIT = {
    а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'yo',
    ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm',
    н: 'n', о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u',
    ф: 'f', х: 'h', ц: 'ts', ч: 'ch', ш: 'sh', щ: 'sch',
    ъ: '', ы: 'y', ь: '', э: 'e', ю: 'yu', я: 'ya'
  };

  function sanitizeObjectName(raw) {
    const lower = String(raw || '').trim().toLowerCase();
    let tr = '';
    for (const ch of lower) tr += (CYR_TRANSLIT[ch] !== undefined ? CYR_TRANSLIT[ch] : ch);
    return tr.replace(/[^a-z0-9_\- ]+/g, '').replace(/\s+/g, '_').replace(/^[_-]+|[_-]+$/g, '').slice(0, 28);
  }

  const KEY_PRESETS = {
    wasd: {
      forward: { codes: ['KeyW'], label: 'W' },
      backward: { codes: ['KeyS'], label: 'S' },
      left: { codes: ['KeyA'], label: 'A' },
      right: { codes: ['KeyD'], label: 'D' },
      stop: { codes: ['Space'], label: 'SPACE' }
    },
    arrows: {
      forward: { codes: ['ArrowUp'], label: '↑' },
      backward: { codes: ['ArrowDown'], label: '↓' },
      left: { codes: ['ArrowLeft'], label: '←' },
      right: { codes: ['ArrowRight'], label: '→' },
      stop: { codes: ['Space'], label: 'SPACE' }
    },
    numpad: {
      forward: { codes: ['Numpad8', 'Digit8'], label: '8' },
      backward: { codes: ['Numpad2', 'Digit2'], label: '2' },
      left: { codes: ['Numpad4', 'Digit4'], label: '4' },
      right: { codes: ['Numpad6', 'Digit6'], label: '6' },
      stop: { codes: ['Numpad5', 'Digit5'], label: '5' }
    }
  };

  function clonePreset(name) {
    const src = KEY_PRESETS[name] || KEY_PRESETS.wasd;
    const out = {};
    for (const dir of ['forward', 'backward', 'left', 'right', 'stop']) {
      out[dir] = { codes: [...src[dir].codes], label: src[dir].label };
    }
    return out;
  }

  let keybinds = clonePreset('wasd');
  let keyEditMode = false;
  let listeningDir = null; // 'forward' | 'backward' | 'left' | 'right' | 'stop' | null
  const heldDriveDirs = [];
  const pressedScratchKeys = new Set();
  let activeProgramKeys = new Set();

  // ===== Live Telemetry State =====
  const telemetry = {
    wsConnected: false,
    object: '',
    objects: [],
    qr: '',
    x: 0,
    size: 0,
    wedo_connected: false,
    hardware_driver: 'auto',
    hardware_selected: 'auto',
    hardware_label: 'Robot',
    hardware_slots: {
      robot1: { slot: 'robot1', selected_driver: 'auto', active_driver: 'auto', device_label: 'Robot', connected: false, battery: null, mode: 'tank', ble_address: '', serial_port: 'auto' },
      robot2: { slot: 'robot2', selected_driver: 'none', active_driver: 'none', device_label: 'Slot Off', connected: false, battery: null, mode: 'tank', ble_address: '', serial_port: 'auto' }
    },
    chassis_mode: 'tank',
    battery: null,
    left_motor: 0,
    right_motor: 0,
    led: 'blue',
    sensors: { distance: null, tilt_x: 0, tilt_y: 0, tilt_dir: 'flat', color: '', button: false, ports: {} },
    color: '',
    color_hex: '#64748b',
    custom_scores: {},
    custom_classes: [],
    top_matches: [],
    gamepad: { connected: false, name: '', lx: 0, ly: 0, rx: 0, ry: 0, lt: 0, rt: 0, speed: 65, buttons: [] },
    cameras: {
      cam1: { enabled: true, connected: false, source: '', rotate: 0, flip_h: false, flip_v: false, object: '', objects: [], qr: '', x: 0, size: 0, custom_scores: {}, top_matches: [] },
      cam2: { enabled: false, connected: false, source: '', rotate: 0, flip_h: false, flip_v: false, object: '', objects: [], qr: '', x: 0, size: 0, custom_scores: {}, top_matches: [] }
    }
  };

  let activeCamView = 'cam1'; // 'both' | 'cam1' | 'cam2'
  let inspectedCam = 'cam1';  // 'cam1' | 'cam2' — which camera feeds the AI Sensors & X-Ray card

  let ws = null;
  let wsUrl = 'ws://127.0.0.1:8765';
  let reconnectTimer = null;
  let workspace = null;
  let activeRunToken = null;
  let audioCtx = null;
  let activeAudioEl = null;
  let activeVoiceSource = null;
  let activeVoicePlaying = false;
  let currentVoice = 'default';
  let lastSpeakAt = 0;
  let speakSeq = 0;
  const ttsBlobCache = new Map();
  const ttsBufferCache = new Map();

  // Teach AI state
  let teachDataset = []; // [{name, count, trained, thumbs}]
  let uploadTargetClass = '';

  // ===== DOM References =====
  const elPillBridge = document.getElementById('pill-bridge');
  const elPillWedo = document.getElementById('pill-wedo');
  const elPillWedoText = document.getElementById('pill-wedo-text');
  const elPillChassis = document.getElementById('pill-chassis');
  const elRunBanner = document.getElementById('run-banner');
  const elBtnRun = document.getElementById('btn-run');
  const elBtnStop = document.getElementById('btn-stop');
  const elMissionSelect = document.getElementById('mission-select');
  const elBtnLoadMission = document.getElementById('btn-load-mission');
  const elBtnSave = document.getElementById('btn-save');
  const elBtnOpen = document.getElementById('btn-open');
  const elFileInput = document.getElementById('file-input');
  const elBtnClear = document.getElementById('btn-clear');

  const elBtnTeachAi = document.getElementById('btn-teach-ai');
  const elTeachBadge = document.getElementById('teach-badge');
  const elBtnCodeView = document.getElementById('btn-code-view');
  const elBtnModeStarter = document.getElementById('btn-mode-starter');
  const elBtnModePro = document.getElementById('btn-mode-pro');
  const elCodeDrawer = document.getElementById('code-drawer');
  const elCodePreview = document.getElementById('code-preview');
  const elBtnCopyCode = document.getElementById('btn-copy-code');
  const elBtnCloseCode = document.getElementById('btn-close-code');

  const elValObject = document.getElementById('val-object');
  const elValQr = document.getElementById('val-qr');
  const elTileQr = document.getElementById('tile-qr');
  const elValX = document.getElementById('val-x');
  const elBarX = document.getElementById('bar-x');
  const elValSize = document.getElementById('val-size');
  const elBarSize = document.getElementById('bar-size');
  const elMotorsLabel = document.getElementById('motors-label');
  const elBtnHubBeep = document.getElementById('btn-hub-beep');
  const elValWeDoDist = document.getElementById('val-wedo-dist');
  const elValWeDoTilt = document.getElementById('val-wedo-tilt');
  const elValColorDot = document.getElementById('val-color-dot');
  const elValColor = document.getElementById('val-color');
  const elValHubBtn = document.getElementById('val-hub-btn');
  const elValHubPwr = document.getElementById('val-hub-pwr');
  const elHubPortsChips = document.getElementById('hub-ports-chips');
  const elCustomObjectsChips = document.getElementById('custom-objects-chips');
  const elBtnRediscoverPorts = document.getElementById('btn-rediscover-ports');
  const elLedDot = document.getElementById('led-dot');
  const elLedLabel = document.getElementById('led-label');
  const elPadSpeed = document.getElementById('pad-speed');
  const elPadSpeedVal = document.getElementById('pad-speed-val');
  const elDrivePad = document.getElementById('drive-pad');
  const elPanelResizer = document.getElementById('panel-resizer');
  const elPadRobotTarget = document.getElementById('pad-robot-target');
  const elBtnEditKeys = document.getElementById('btn-edit-keys');
  const elBtnGpMap = document.getElementById('btn-gp-map');
  const elBtnGpMapInline = document.getElementById('btn-gp-map-inline');
  const elKeyHint = document.getElementById('key-hint');
  const elKeyPresetsBar = document.getElementById('key-presets-bar');
  const elGamepadStrip = document.getElementById('gamepad-strip');
  const elGamepadName = document.getElementById('gamepad-name');
  const elGamepadGear = document.getElementById('gamepad-gear');
  const elGamepadBatChip = document.getElementById('gamepad-bat-chip');
  const elGamepadLegend = document.getElementById('gamepad-legend');
  const elPillLegoHeart = document.getElementById('pill-lego-heart');
  const elLegoHeartCore = document.getElementById('lego-heart-core');
  const elLegoBatFill = document.getElementById('lego-bat-fill');
  const elLegoBatText = document.getElementById('lego-bat-text');
  const elPillGpTop = document.getElementById('pill-gp-top');
  const elGpTopBatFill = document.getElementById('gp-top-bat-fill');
  const elGpTopBatText = document.getElementById('gp-top-bat-text');

  // Gamepad Remapper Modal refs
  const elGpModal = document.getElementById('gp-modal');
  const elBtnCloseGp = document.getElementById('btn-close-gp');
  const elGpModalConn = document.getElementById('gp-modal-conn');
  const elGpLiveReadout = document.getElementById('gp-live-readout');
  const elChkGpStick = document.getElementById('chk-gp-stick');
  const elChkGpRStick = document.getElementById('chk-gp-rstick');
  const elGpMapGrid = document.getElementById('gp-map-grid');
  const elGpMapStatus = document.getElementById('gp-map-status');
  const elBtnGpReset = document.getElementById('btn-gp-reset');

  // Fullscreen Video Overlay refs
  const elVideoFsOverlay = document.getElementById('video-fs-overlay');
  const elFsCamBadge = document.getElementById('fs-cam-badge');
  const elFsCamStatus = document.getElementById('fs-cam-status');
  const elVideoFsImg = document.getElementById('video-fs-img');
  const elBtnExitFs = document.getElementById('btn-exit-fs');

  // Multi-Robot Hardware Modal refs
  const elTabSlot1 = document.getElementById('tab-slot-robot1');
  const elTabSlot2 = document.getElementById('tab-slot-robot2');
  const elDotSlot1 = document.getElementById('dot-slot-robot1');
  const elDotSlot2 = document.getElementById('dot-slot-robot2');
  const elLabelSlot1 = document.getElementById('label-slot-robot1');
  const elLabelSlot2 = document.getElementById('label-slot-robot2');
  const elBtnHwScan = document.getElementById('btn-hw-scan');
  const elChkHwUnknown = document.getElementById('chk-hw-unknown');
  const elInputHwAddr = document.getElementById('input-hw-addr');
  const elHwScanResults = document.getElementById('hw-scan-results');
  const elChkHwInvL = document.getElementById('chk-hw-inv-l');
  const elChkHwInvR = document.getElementById('chk-hw-inv-r');
  const elChkHwSwap = document.getElementById('chk-hw-swap');
  const elCameraImg = document.getElementById('camera-stream');
  const elCameraImg2 = document.getElementById('camera-stream-2');
  const elStudioLayout = document.querySelector('.studio-layout');
  const elBtnWideCam = document.getElementById('btn-wide-cam');
  const elSensorsTitle = document.getElementById('sensors-title');
  const elStatusCam1 = document.getElementById('status-cam1');
  const elStatusCam2 = document.getElementById('status-cam2');
  const elCameraStage = document.getElementById('camera-stage');
  const elWrapCam1 = document.getElementById('wrap-cam1');
  const elWrapCam2 = document.getElementById('wrap-cam2');
  const elCamViewTabs = document.getElementById('cam-view-tabs');
  const elBtnCameras = document.getElementById('btn-cameras');
  const elCamModal = document.getElementById('cam-modal');
  const elBtnCloseCam = document.getElementById('btn-close-cam');
  const elFormCameras = document.getElementById('form-cameras');
  const elInputCam1 = document.getElementById('input-cam1');
  const elInputCam2 = document.getElementById('input-cam2');
  const elBtnCam1RotL = document.getElementById('btn-cam1-rot-left');
  const elBtnCam1RotR = document.getElementById('btn-cam1-rot-right');
  const elBtnCam1FlipH = document.getElementById('btn-cam1-fliph');
  const elBtnCam1FlipV = document.getElementById('btn-cam1-flipv');
  const elBtnCam1Reset = document.getElementById('btn-cam1-reset');
  const elBtnCam2RotL = document.getElementById('btn-cam2-rot-left');
  const elBtnCam2RotR = document.getElementById('btn-cam2-rot-right');
  const elBtnCam2FlipH = document.getElementById('btn-cam2-fliph');
  const elBtnCam2FlipV = document.getElementById('btn-cam2-flipv');
  const elBtnCam2Reset = document.getElementById('btn-cam2-reset');
  const elBtnCam1Webcam = document.getElementById('btn-cam1-webcam');
  const elBtnCam2Webcam = document.getElementById('btn-cam2-webcam');
  const elBtnCam2Off = document.getElementById('btn-cam2-off');
  const elCamStatus = document.getElementById('cam-status');

  // AI X-Ray refs
  const elXrayConf = document.getElementById('xray-conf');
  const elXrayConfVal = document.getElementById('xray-conf-val');
  const elXrayBars = document.getElementById('xray-bars');

  // Teach AI modal refs
  const elTeachModal = document.getElementById('teach-modal');
  const elBtnCloseTeach = document.getElementById('btn-close-teach');
  const elTeachCameraImg = document.getElementById('teach-camera-stream');
  const elFormAddClass = document.getElementById('form-add-class');
  const elInputClassName = document.getElementById('input-class-name');
  const elTeachClassList = document.getElementById('teach-class-list');
  const elBtnTrainAi = document.getElementById('btn-train-ai');
  const elTeachStatus = document.getElementById('teach-status');
  const elUploadPhotosInput = document.getElementById('upload-photos-input');

  // Hardware Selector modal refs
  const elHwModal = document.getElementById('hw-modal');
  const elBtnCloseHw = document.getElementById('btn-close-hw');
  const elHwDriverGrid = document.getElementById('hw-driver-grid');
  const elHwStatus = document.getElementById('hw-status');
  let hwCatalog = [];

  // Sound Studio modal refs
  const elBtnSounds = document.getElementById('btn-sounds');
  const elSoundsBadge = document.getElementById('sounds-badge');
  const elBtnPhotos = document.getElementById('btn-photos');
  const elPhotosBadge = document.getElementById('photos-badge');
  const elPhotosModal = document.getElementById('photos-modal');
  const elBtnClosePhotos = document.getElementById('btn-close-photos');
  const elPhotosFolderPath = document.getElementById('photos-folder-path');
  const elBtnSnapNow1 = document.getElementById('btn-snap-now-1');
  const elBtnRefreshPhotos = document.getElementById('btn-refresh-photos');
  const elPhotosStatus = document.getElementById('photos-status');
  const elPhotosGrid = document.getElementById('photos-grid');
  const elSoundModal = document.getElementById('sound-modal');
  const elBtnCloseSound = document.getElementById('btn-close-sound');
  const elInputSoundName = document.getElementById('input-sound-name');
  const elBtnRecToggle = document.getElementById('btn-rec-toggle');
  const elRecTimer = document.getElementById('rec-timer');
  const elBtnUploadSound = document.getElementById('btn-upload-sound');
  const elUploadSoundInput = document.getElementById('upload-sound-input');
  const elSoundStatus = document.getElementById('sound-status');
  const elCustomSoundList = document.getElementById('custom-sound-list');
  const elSelAudioRoute = document.getElementById('sel-audio-route');
  const elBtnWalkieTalk = document.getElementById('btn-walkie-talk');
  const elSpeakerConnPill = document.getElementById('speaker-conn-pill');
  const elSpeakerLanLink = document.getElementById('speaker-lan-link');
  const elSpeakerUrlText = document.getElementById('speaker-url-text');
  const elSpeakerQrImg = document.getElementById('speaker-qr-img');
  const elWalkieStatus = document.getElementById('walkie-status');
  let customSoundsMeta = [];
  let mediaRecorder = null;
  let recChunks = [];
  let recStream = null;
  let recTimerId = null;
  let recStartMs = 0;

  // ===== Offline Web Audio Synthesizer & Voice Speech =====
  function getAudioCtx() {
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) audioCtx = new Ctx();
    }
    if (audioCtx && audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function stopActiveVoicePlayback() {
    if (activeVoiceSource) {
      try {
        activeVoiceSource.onended = null;
        activeVoiceSource.stop();
      } catch (_err) {}
      activeVoiceSource = null;
    }
    activeVoicePlaying = false;
    if (activeAudioEl) {
      try {
        activeAudioEl.pause();
        activeAudioEl.currentTime = 0;
      } catch (_err) {}
    }
  }

  // Unlock browser Web Audio engine on the very first click or key press so gamepad/camera triggers NEVER stay muted!
  const unlockAudioOnGesture = () => {
    const ctx = getAudioCtx();
    if (ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
  };
  window.addEventListener('pointerdown', unlockAudioOnGesture, { passive: true });
  window.addEventListener('keydown', unlockAudioOnGesture, { passive: true });

  async function playAudioBytesViaContext(arrayBuf, mime = 'audio/mpeg', expectedSeq = null) {
    const ctx = getAudioCtx();
    if (ctx) {
      try {
        if (ctx.state === 'suspended') {
          await ctx.resume();
        }
        const decoded = await ctx.decodeAudioData(arrayBuf.slice(0));
        if (expectedSeq !== null && expectedSeq !== speakSeq) return true;
        stopActiveVoicePlayback();
        const src = ctx.createBufferSource();
        src.buffer = decoded;
        src.connect(ctx.destination);
        activeVoiceSource = src;
        activeVoicePlaying = true;
        src.onended = () => {
          if (activeVoiceSource === src) {
            activeVoiceSource = null;
            activeVoicePlaying = false;
          }
        };
        src.start(0);
        return true;
      } catch (_decodeErr) {
        // Fall through to HTMLAudioElement fallback below
      }
    }
    try {
      if (expectedSeq !== null && expectedSeq !== speakSeq) return true;
      stopActiveVoicePlayback();
      const blob = new Blob([arrayBuf], { type: mime });
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      activeAudioEl = audio;
      activeVoicePlaying = true;
      audio.onended = () => {
        activeVoicePlaying = false;
        URL.revokeObjectURL(url);
      };
      await audio.play();
      return true;
    } catch (err) {
      activeVoicePlaying = false;
      if (err && err.name === 'AbortError') return true;
      return false;
    }
  }

  function playSynthSound(name) {
    const key = String(name || 'beep').trim();
    if (!key) return;

    // Relay sound to Huawei Phone Speaker if output route is 'phone' or 'both'
    if (audioRoute === 'phone' || audioRoute === 'both') {
      sendCommand({ cmd: 'speaker_relay', payload: { type: 'speaker_play_sound', sound: key } });
      if (audioRoute === 'phone') return;
    }

    // Play student-recorded or uploaded custom sound file via Web Audio (auto-unlocked!)
    if (key.startsWith('custom:')) {
      const soundName = key.slice(7);
      if ('speechSynthesis' in window) {
        try { window.speechSynthesis.cancel(); } catch (_err) {}
      }
      fetch(`/api/sounds/file/${encodeURIComponent(soundName)}?t=${Date.now()}`)
        .then((r) => {
          if (!r.ok) throw new Error('Sound not found');
          const mime = r.headers.get('content-type') || 'audio/webm';
          return r.arrayBuffer().then((buf) => ({ buf, mime }));
        })
        .then(({ buf, mime }) => playAudioBytesViaContext(buf, mime, null))
        .catch(() => {});
      return;
    }

    const ctx = getAudioCtx();
    if (!ctx) return;

    const triggerSynth = () => {
      const now = ctx.currentTime;

      const tone = (freq, start, dur, type = 'sine', gainVal = 0.18, endFreq = null) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, now + start);
        if (endFreq !== null) {
          osc.frequency.exponentialRampToValueAtTime(Math.max(25, endFreq), now + start + dur);
        }
        g.gain.setValueAtTime(Math.max(0.001, gainVal), now + start);
        g.gain.exponentialRampToValueAtTime(0.001, now + start + dur);
        osc.connect(g);
        g.connect(ctx.destination);
        osc.start(now + start);
        osc.stop(now + start + dur + 0.02);
      };

      const noiseBurst = (start, dur, filterFreq, qVal, gainVal) => {
        const bufSize = Math.max(1, Math.floor(ctx.sampleRate * dur));
        const buffer = ctx.createBuffer(1, bufSize, ctx.sampleRate);
        const data = buffer.getChannelData(0);
        for (let i = 0; i < bufSize; i++) data[i] = Math.random() * 2 - 1;
        const src = ctx.createBufferSource();
        src.buffer = buffer;
        const filt = ctx.createBiquadFilter();
        filt.type = 'bandpass';
        filt.frequency.setValueAtTime(filterFreq, now + start);
        filt.Q.setValueAtTime(qVal, now + start);
        const g = ctx.createGain();
        g.gain.setValueAtTime(Math.max(0.001, gainVal), now + start);
        g.gain.exponentialRampToValueAtTime(0.001, now + start + dur);
        src.connect(filt);
        filt.connect(g);
        g.connect(ctx.destination);
        src.start(now + start);
        src.stop(now + start + dur + 0.02);
      };

      switch (key.toLowerCase()) {
      case 'tada':
        // Classic celebratory "Ta-DAAA!" brassy chord fanfare
        tone(523.25, 0.00, 0.14, 'triangle', 0.22);
        tone(659.25, 0.00, 0.14, 'sawtooth', 0.07);
        tone(783.99, 0.16, 0.58, 'triangle', 0.24);
        tone(1046.5, 0.16, 0.58, 'triangle', 0.22);
        tone(1318.5, 0.16, 0.58, 'sine', 0.16);
        break;
      case 'victory':
        tone(523.25, 0.00, 0.11, 'triangle', 0.20);
        tone(659.25, 0.11, 0.11, 'triangle', 0.20);
        tone(783.99, 0.22, 0.13, 'triangle', 0.22);
        tone(1046.5, 0.36, 0.34, 'triangle', 0.24);
        break;
      case 'level_up':
        tone(440, 0.00, 0.08, 'square', 0.10);
        tone(554.37, 0.08, 0.08, 'square', 0.10);
        tone(659.25, 0.16, 0.08, 'square', 0.10);
        tone(880, 0.24, 0.08, 'square', 0.11);
        tone(1108.7, 0.32, 0.24, 'triangle', 0.20);
        break;
      case 'owl':
        // Authentic woodland owl: "Hoo... hoo-hooooo!"
        tone(440, 0.00, 0.24, 'sine', 0.24, 390);
        tone(415, 0.36, 0.15, 'sine', 0.20, 445);
        tone(445, 0.53, 0.52, 'sine', 0.25, 365);
        break;
      case 'fart': {
        // Loud comedic fluttering raspberry mega-fart!
        const osc = ctx.createOscillator();
        const lfo = ctx.createOscillator();
        const lfoGain = ctx.createGain();
        const filt = ctx.createBiquadFilter();
        const out = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(92, now);
        osc.frequency.exponentialRampToValueAtTime(44, now + 0.68);
        lfo.type = 'square';
        lfo.frequency.setValueAtTime(28, now);
        lfo.frequency.linearRampToValueAtTime(16, now + 0.68);
        lfoGain.gain.setValueAtTime(0.18, now);
        filt.type = 'lowpass';
        filt.frequency.setValueAtTime(480, now);
        filt.frequency.exponentialRampToValueAtTime(180, now + 0.68);
        filt.Q.setValueAtTime(3.2, now);
        out.gain.setValueAtTime(0.32, now);
        out.gain.exponentialRampToValueAtTime(0.001, now + 0.72);
        lfo.connect(lfoGain);
        lfoGain.connect(out.gain);
        osc.connect(filt);
        filt.connect(out);
        out.connect(ctx.destination);
        osc.start(now);
        lfo.start(now);
        osc.stop(now + 0.74);
        lfo.stop(now + 0.74);
        noiseBurst(0.02, 0.60, 260, 1.5, 0.22);
        break;
      }
      case 'burp': {
        // Giant cartoon gurgling belch!
        const osc = ctx.createOscillator();
        const lfo = ctx.createOscillator();
        const lfoGain = ctx.createGain();
        const filt = ctx.createBiquadFilter();
        const out = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(135, now);
        osc.frequency.exponentialRampToValueAtTime(64, now + 0.58);
        lfo.type = 'sine';
        lfo.frequency.setValueAtTime(19, now);
        lfoGain.gain.setValueAtTime(30, now);
        filt.type = 'bandpass';
        filt.frequency.setValueAtTime(440, now);
        filt.frequency.exponentialRampToValueAtTime(220, now + 0.58);
        filt.Q.setValueAtTime(4.0, now);
        out.gain.setValueAtTime(0.34, now);
        out.gain.exponentialRampToValueAtTime(0.001, now + 0.62);
        lfo.connect(lfoGain);
        lfoGain.connect(osc.frequency);
        osc.connect(filt);
        filt.connect(out);
        out.connect(ctx.destination);
        osc.start(now);
        lfo.start(now);
        osc.stop(now + 0.64);
        lfo.stop(now + 0.64);
        noiseBurst(0.04, 0.45, 520, 2.5, 0.14);
        break;
      }
      case 'laugh':
        // Bouncy cartoon "Ha-ha-ha-ha-HA!"
        [0.0, 0.14, 0.28, 0.42, 0.58].forEach((t, i) => {
          const f = 560 - i * 42;
          tone(f, t, 0.11, 'triangle', 0.24, f * 0.74);
          tone(f * 1.5, t, 0.09, 'sine', 0.10, f * 1.1);
        });
        break;
      case 'giggle':
        // High-pitched chipmunk giggle!
        [0.0, 0.09, 0.18, 0.27, 0.36, 0.46].forEach((t, i) => {
          const f = 1050 + (i % 2) * 260;
          tone(f, t, 0.075, 'sine', 0.20, f * 1.22);
        });
        break;
      case 'cry':
        // Cartoon weeping "Waaah-waaaah-waaaah!"
        [0.0, 0.30, 0.62].forEach((t, i) => {
          const startF = 700 - i * 55;
          tone(startF, t, 0.26, 'triangle', 0.22, startF * 0.64);
          tone(startF + 14, t + 0.04, 0.20, 'sine', 0.12, startF * 0.62);
        });
        break;
      case 'boing': {
        // Springy Looney-Tunes boing!
        const osc = ctx.createOscillator();
        const lfo = ctx.createOscillator();
        const lfoG = ctx.createGain();
        const g = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(160, now);
        osc.frequency.exponentialRampToValueAtTime(480, now + 0.18);
        osc.frequency.exponentialRampToValueAtTime(220, now + 0.55);
        lfo.frequency.setValueAtTime(14, now);
        lfoG.gain.setValueAtTime(55, now);
        g.gain.setValueAtTime(0.28, now);
        g.gain.exponentialRampToValueAtTime(0.001, now + 0.58);
        lfo.connect(lfoG);
        lfoG.connect(osc.frequency);
        osc.connect(g);
        g.connect(ctx.destination);
        osc.start(now);
        lfo.start(now);
        osc.stop(now + 0.60);
        lfo.stop(now + 0.60);
        break;
      }
      case 'duck_quack':
        // Double nasal cartoon "Quack-quack!"
        [0.0, 0.22].forEach((t) => {
          const osc = ctx.createOscillator();
          const filt = ctx.createBiquadFilter();
          const g = ctx.createGain();
          osc.type = 'sawtooth';
          osc.frequency.setValueAtTime(290, now + t);
          osc.frequency.exponentialRampToValueAtTime(210, now + t + 0.16);
          filt.type = 'bandpass';
          filt.frequency.setValueAtTime(1150, now + t);
          filt.frequency.exponentialRampToValueAtTime(580, now + t + 0.16);
          filt.Q.setValueAtTime(4.5, now + t);
          g.gain.setValueAtTime(0.28, now + t);
          g.gain.exponentialRampToValueAtTime(0.001, now + t + 0.18);
          osc.connect(filt);
          filt.connect(g);
          g.connect(ctx.destination);
          osc.start(now + t);
          osc.stop(now + t + 0.20);
        });
        break;
      case 'sad_trombone':
        // Classic comedy fail: Wah - wah - wah - waaaaaah!
        tone(233.08, 0.00, 0.26, 'sawtooth', 0.14);
        tone(220.00, 0.28, 0.26, 'sawtooth', 0.14);
        tone(207.65, 0.56, 0.26, 'sawtooth', 0.14);
        tone(196.00, 0.84, 0.72, 'sawtooth', 0.16, 178);
        break;
      case 'slide_whistle':
        tone(420, 0.00, 0.28, 'sine', 0.22, 1680);
        tone(1680, 0.30, 0.32, 'sine', 0.22, 360);
        break;
      case 'bonk':
        tone(380, 0.00, 0.14, 'triangle', 0.30, 115);
        noiseBurst(0.00, 0.05, 900, 2.0, 0.18);
        break;
      case 'shutter':
        noiseBurst(0.00, 0.035, 2400, 1.2, 0.24);
        noiseBurst(0.055, 0.045, 1800, 1.4, 0.20);
        break;
      case 'siren':
        // Classic rising & falling police wee-woo siren (2 cycles)
        tone(520, 0.00, 0.35, 'sawtooth', 0.12, 1180);
        tone(1180, 0.35, 0.35, 'sawtooth', 0.12, 520);
        tone(520, 0.70, 0.35, 'sawtooth', 0.12, 1180);
        tone(1180, 1.05, 0.35, 'sawtooth', 0.12, 520);
        break;
      case 'red_alert':
        // Sci-fi starship Red Alert klaxon
        tone(420, 0.00, 0.22, 'sawtooth', 0.15, 780);
        tone(420, 0.28, 0.22, 'sawtooth', 0.15, 780);
        tone(420, 0.56, 0.28, 'sawtooth', 0.16, 860);
        break;
      case 'danger':
        // Low ominous danger buzzer
        tone(175, 0.00, 0.22, 'sawtooth', 0.18);
        tone(165, 0.00, 0.22, 'square', 0.10);
        tone(145, 0.26, 0.32, 'sawtooth', 0.18);
        break;
      case 'horn':
        tone(340, 0, 0.28, 'sawtooth', 0.12);
        tone(425, 0, 0.28, 'sawtooth', 0.12);
        break;
      case 'alarm':
        tone(880, 0.00, 0.14, 'square', 0.11);
        tone(620, 0.15, 0.14, 'square', 0.11);
        tone(880, 0.30, 0.14, 'square', 0.11);
        break;
      case 'laser':
        tone(1250, 0, 0.26, 'sawtooth', 0.14, 170);
        break;
      case 'chirp':
        // Friendly R2-style robot chirp
        tone(620, 0.00, 0.09, 'sine', 0.18, 1380);
        tone(1100, 0.10, 0.08, 'sine', 0.18, 720);
        tone(860, 0.19, 0.12, 'sine', 0.20, 1650);
        break;
      default: // beep
        tone(760, 0, 0.14, 'sine', 0.2);
        break;
      }
    };

    if (ctx.state === 'suspended') {
      ctx.resume().then(triggerSynth).catch(() => {});
    } else {
      triggerSynth();
    }
  }

  function speakOfflineFallback(msg, voiceId) {
    if (!('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(msg);
      const voices = window.speechSynthesis.getVoices() || [];
      utter.lang = 'en-US';
      if (voiceId === 'female' || voiceId === 'fairy') {
        utter.pitch = voiceId === 'fairy' ? 1.65 : 1.25;
        utter.rate = voiceId === 'fairy' ? 1.15 : 1.05;
        const match =
          voices.find((v) => /google.*(female|uk english female)/i.test(v.name)) ||
          voices.find((v) => /female|samantha|victoria|linda|annie/i.test(v.name) && /^en/i.test(v.lang));
        if (match) utter.voice = match;
      } else if (voiceId === 'rajesh') {
        utter.lang = 'en-IN';
        utter.pitch = 0.92;
        utter.rate = 1.08;
        const match = voices.find((v) => /en[-_]in/i.test(v.lang) || /india|rishi|prabhat|rajesh/i.test(v.name));
        if (match) utter.voice = match;
      } else if (voiceId === 'wizard') {
        utter.lang = 'en-GB';
        utter.pitch = 0.55;
        utter.rate = 0.85;
      } else if (voiceId === 'bunny') {
        utter.pitch = 1.65;
        utter.rate = 1.25;
      } else if (voiceId === 'duck') {
        utter.pitch = 1.95;
        utter.rate = 1.38;
      } else if (voiceId === 'goblin') {
        utter.pitch = 1.45;
        utter.rate = 1.30;
      } else if (voiceId === 'male') {
        utter.pitch = 0.80;
        utter.rate = 1.00;
      } else {
        utter.rate = 1.05;
      }
      window.speechSynthesis.speak(utter);
    } catch (_err) {
      // ignore if speech engine unavailable
    }
  }

  function speakText(text, voiceOverride) {
    const msg = String(text ?? '').trim();
    if (!msg) return;
    const voiceId = String(voiceOverride || currentVoice || 'default').toLowerCase();

    // Cooldown prevents speech spam inside forever loops
    const now = performance.now();
    const isBusy =
      activeVoicePlaying ||
      (activeAudioEl && !activeAudioEl.paused) ||
      ('speechSynthesis' in window && window.speechSynthesis.speaking);
    if (now - lastSpeakAt < 1400 && isBusy) return;
    lastSpeakAt = now;

    // Always cancel any stale browser speechSynthesis queue so the default voice NEVER bleeds in before a custom voice!
    if ('speechSynthesis' in window) {
      try { window.speechSynthesis.cancel(); } catch (_err) {}
    }
    const mySeq = ++speakSeq;

    // Relay speech to Huawei Phone Speaker if output route is 'phone' or 'both'
    if (audioRoute === 'phone' || audioRoute === 'both') {
      sendCommand({ cmd: 'speaker_relay', payload: { type: 'speaker_say', voice: voiceId, text: msg } });
      if (audioRoute === 'phone') return;
    }

    // ALL 9 voices (including Default, Female, Male, Rajesh, Wizard, Fairy, Bunny, Duck, Goblin)
    // go through /api/tts (neural MP3 + disk cache + offline espeak WAV) and play directly via Web AudioContext!
    const cacheKey = `${voiceId}|${msg}`;
    const cached = ttsBufferCache.get(cacheKey);
    if (cached) {
      playAudioBytesViaContext(cached.buf, cached.mime, mySeq).then((ok) => {
        if (!ok && mySeq === speakSeq) speakOfflineFallback(msg, voiceId);
      });
      return;
    }

    const endpoint = `/api/tts?voice=${encodeURIComponent(voiceId)}&text=${encodeURIComponent(msg)}`;
    fetch(endpoint)
      .then((resp) => {
        if (!resp.ok) throw new Error(`TTS HTTP ${resp.status}`);
        const mime = resp.headers.get('content-type') || 'audio/mpeg';
        return resp.arrayBuffer().then((buf) => ({ buf, mime }));
      })
      .then(({ buf, mime }) => {
        if (mySeq !== speakSeq) return;
        ttsBufferCache.set(cacheKey, { buf, mime });
        return playAudioBytesViaContext(buf, mime, mySeq).then((ok) => {
          if (!ok && mySeq === speakSeq) speakOfflineFallback(msg, voiceId);
        });
      })
      .catch(() => {
        if (mySeq === speakSeq) speakOfflineFallback(msg, voiceId);
      });
  }

  // ===== UI Helpers =====
  function setBanner(text, mode) {
    elRunBanner.className = 'run-banner' + (mode ? ' ' + mode : '');
    elRunBanner.textContent = text;
  }

  function getCamData(camId) {
    const id = String(camId || 'cam1').toLowerCase();
    if (id === 'cam2' && telemetry.cameras && telemetry.cameras.cam2) {
      return telemetry.cameras.cam2;
    }
    if (telemetry.cameras && telemetry.cameras.cam1) {
      return telemetry.cameras.cam1;
    }
    return telemetry;
  }

  function applyCameraViewMode(mode) {
    const cam2On = Boolean(telemetry.cameras.cam2 && telemetry.cameras.cam2.enabled);
    elCamViewTabs.hidden = !cam2On;
    elBtnWideCam.hidden = !cam2On;

    if (!cam2On) {
      activeCamView = 'cam1';
      inspectedCam = 'cam1';
      elStudioLayout.classList.remove('wide-cams');
      elBtnWideCam.classList.remove('active');
    } else if (mode) {
      activeCamView = mode;
      if (mode === 'cam1' || mode === 'cam2') inspectedCam = mode;
    }

    document.querySelectorAll('.cam-tab').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-cam-view') === activeCamView);
    });

    const showCam1 = !cam2On || activeCamView === 'cam1' || activeCamView === 'both';
    const showCam2 = cam2On && (activeCamView === 'cam2' || activeCamView === 'both');

    elCameraStage.classList.toggle('dual-active', showCam1 && showCam2);
    elWrapCam1.hidden = !showCam1;
    elWrapCam2.hidden = !showCam2;

    elWrapCam1.classList.toggle('selected', inspectedCam === 'cam1');
    elWrapCam2.classList.toggle('selected', cam2On && inspectedCam === 'cam2');
    elSensorsTitle.textContent = cam2On ? `AI Sensors & X-Ray (${inspectedCam.toUpperCase()})` : 'AI Sensors & X-Ray';

    if (showCam2 && !elCameraImg2.getAttribute('src')) {
      elCameraImg2.src = `/stream/cam2.mjpg?t=${Date.now()}`;
    } else if (!showCam2 && elCameraImg2.getAttribute('src')) {
      elCameraImg2.removeAttribute('src');
    }
  }

  function renderXrayBars() {
    const activeCam = getCamData(inspectedCam);
    const rows = [];
    const scores = activeCam.custom_scores || {};
    for (const [name, pct] of Object.entries(scores)) {
      rows.push({ name: `★ ${name}`, pct: Number(pct) || 0, isCustom: true });
    }
    for (const m of activeCam.top_matches || []) {
      if (m.is_custom) continue;
      rows.push({ name: m.name, pct: Number(m.conf) || 0, isCustom: false });
    }

    rows.sort((a, b) => b.pct - a.pct);
    const top = rows.slice(0, 4);

    if (top.length === 0) {
      elXrayBars.innerHTML = '<span class="xray-empty">No objects detected above confidence filter.</span>';
      return;
    }

    elXrayBars.innerHTML = top
      .map((r) => {
        const cls = r.isCustom ? ' is-custom' : '';
        return `
          <div class="xray-row">
            <span class="xray-row-name${cls}" title="${r.name}">${r.name}</span>
            <div class="xray-bar-bg"><div class="xray-bar-fill${cls}" style="width:${Math.min(100, Math.max(0, r.pct))}%"></div></div>
            <span>${r.pct}%</span>
          </div>`;
      })
      .join('');
  }

  function updateTeachModalLiveScores() {
    if (elTeachModal.hidden) return;
    const scores = telemetry.custom_scores || {};
    for (const [name, pct] of Object.entries(scores)) {
      const bar = document.getElementById(`teach-bar-${name}`);
      const lbl = document.getElementById(`teach-pct-${name}`);
      if (bar) bar.style.width = `${Math.min(100, Math.max(0, pct))}%`;
      if (lbl) lbl.textContent = `${pct}%`;
    }
  }

  function updateDashboard() {
    if (telemetry.wsConnected) {
      elPillBridge.className = 'pill pill-ok';
      elPillBridge.innerHTML = '<span class="dot"></span>Bridge';
    } else {
      elPillBridge.className = 'pill pill-warn';
      elPillBridge.innerHTML = '<span class="dot"></span>Connecting...';
    }

    if (telemetry.wsConnected && telemetry.wedo_connected) {
      elPillWedo.className = 'pill pill-hub pill-clickable connected';
      elPillWedoText.textContent = `${telemetry.hardware_label || 'Robot'}`;
    } else {
      elPillWedo.className = 'pill pill-hub pill-clickable';
      elPillWedoText.textContent = `${telemetry.hardware_label || 'Robot'}: Scanning`;
    }

    const sens = telemetry.sensors || {};
    if (elPillLegoHeart && elLegoBatFill && elLegoBatText) {
      const ledHexMap = {
        green: '#22c55e',
        blue: '#3b82f6',
        yellow: '#eab308',
        red: '#ef4444',
        purple: '#a855f7',
        cyan: '#06b6d4',
        teal: '#14b8a6',
        orange: '#f97316',
        pink: '#ec4899',
        white: '#e2e8f0',
        off: '#94a3b8'
      };
      const connected = Boolean(telemetry.wsConnected && telemetry.wedo_connected);
      const bat = telemetry.battery != null ? clamp(Number(telemetry.battery), 0, 100) : null;
      const volts = sens.voltage_v != null ? Number(sens.voltage_v) : null;
      const ledKey = (telemetry.led || 'blue').toLowerCase();
      if (elLegoHeartCore) {
        elLegoHeartCore.setAttribute('fill', connected ? (ledHexMap[ledKey] || '#22c55e') : '#94a3b8');
      }
      if (!connected) {
        elPillLegoHeart.className = 'pill pill-heart pill-clickable';
        elLegoBatFill.setAttribute('width', '0');
        elLegoBatText.textContent = 'Hub --';
      } else if (bat != null) {
        const cls = bat <= 20 ? 'bat-low' : (bat <= 50 ? 'bat-warn' : 'bat-ok');
        elPillLegoHeart.className = `pill pill-heart pill-clickable connected ${cls}`;
        elLegoBatFill.setAttribute('width', String((13.4 * bat / 100).toFixed(1)));
        elLegoBatText.textContent = volts != null ? `${bat}% · ${volts.toFixed(2)}V` : `${bat}%`;
        elPillLegoHeart.title = volts != null
          ? `LEGO Hub Heart (${ledKey.toUpperCase()}) • BLE ${bat}% • Live Voltage ${volts.toFixed(2)}V`
          : `LEGO Hub Heart (${ledKey.toUpperCase()}) • BLE Battery ${bat}% (some compatible hubs report 100% until low)`;
      } else {
        elPillLegoHeart.className = 'pill pill-heart pill-clickable connected bat-ok';
        elLegoBatFill.setAttribute('width', '13.4');
        elLegoBatText.textContent = volts != null ? `${volts.toFixed(2)}V` : 'ON';
      }
    }
    if (telemetry.chassis_mode) {
      elPillChassis.textContent = String(telemetry.chassis_mode).toUpperCase();
    }

    const fmtCamSummary = (c) => {
      if (c.paused) return 'OFF (Paused)';
      const parts = [];
      if (c.object) parts.push(`${c.object} (X:${c.x >= 0 ? '+' : ''}${c.x})`);
      if (c.qr) parts.push(`QR:${c.qr}`);
      return parts.length ? parts.join(' • ') : (c.connected ? 'Scanning...' : 'Connecting...');
    };
    const syncCamPowerBtn = (camKey) => {
      const c = getCamData(camKey);
      const isOff = Boolean(c.paused);
      const btn = document.getElementById(camKey === 'cam2' ? 'btn-power-cam2' : 'btn-power-cam1');
      const wrap = camKey === 'cam2' ? elWrapCam2 : elWrapCam1;
      if (btn) {
        btn.classList.toggle('is-off', isOff);
        btn.innerHTML = `${uiIcon('power')} ${isOff ? 'OFF' : 'ON'}`;
        btn.title = isOff
          ? `${camKey.toUpperCase()} is OFF (0 network polling) — click to turn ON`
          : `${camKey.toUpperCase()} is ON — click to turn OFF & stop network polling`;
      }
      if (wrap) wrap.classList.toggle('is-paused', isOff);
    };
    elStatusCam1.textContent = fmtCamSummary(getCamData('cam1'));
    syncCamPowerBtn('cam1');
    if (telemetry.cameras.cam2 && telemetry.cameras.cam2.enabled) {
      elStatusCam2.textContent = fmtCamSummary(getCamData('cam2'));
      syncCamPowerBtn('cam2');
    }

    const activeCam = getCamData(inspectedCam);
    elValObject.textContent = activeCam.object || '—';
    elValQr.textContent = activeCam.qr || '—';
    elTileQr.classList.toggle('qr-active', Boolean(activeCam.qr));

    const x = Math.max(-100, Math.min(100, Number(activeCam.x) || 0));
    elValX.textContent = (x > 0 ? `+${x}` : `${x}`);
    elBarX.style.left = `${((x + 100) / 200) * 100}%`;

    const size = Math.max(0, Math.min(100, Number(activeCam.size) || 0));
    elValSize.textContent = `${size}%`;
    elBarSize.style.width = `${size}%`;

    elMotorsLabel.textContent = `A: ${telemetry.left_motor}%  |  B: ${telemetry.right_motor}%`;
    const led = (telemetry.led || 'blue').toLowerCase();
    elLedDot.className = `led-dot led-${led}`;
    elLedLabel.textContent = `LED: ${led.toUpperCase()}`;

    // WeDo 2.0 Hardware Sensors (Distance, Tilt, Hub Button) + Live Color Swatch
    if (elValWeDoDist) {
      elValWeDoDist.textContent = sens.distance != null ? `${sens.distance} / 10` : '—';
    }
    if (elValWeDoTilt) {
      const td = sens.tilt_dir || 'flat';
      const hasTilt = (sens.ports && Object.values(sens.ports).includes('tilt')) || td !== 'flat' || sens.tilt_x || sens.tilt_y;
      elValWeDoTilt.textContent = hasTilt ? `${td} (${sens.tilt_x || 0}°)` : 'flat';
    }
    if (elValColor) {
      const detCol = sens.color || activeCam.color || telemetry.color || '';
      const detHex = activeCam.color_hex || telemetry.color_hex || '#64748b';
      elValColor.textContent = detCol || '—';
      if (elValColorDot) elValColorDot.style.background = detCol ? detHex : '#64748b';
    }
    if (elValHubBtn) {
      elValHubBtn.textContent = sens.button ? 'PRESSED!' : 'off';
    }
    if (elValHubPwr) {
      const v = sens.voltage_v != null ? Number(sens.voltage_v) : null;
      const ma = sens.current_ma != null ? Number(sens.current_ma) : null;
      if (!telemetry.wedo_connected) {
        elValHubPwr.textContent = '—';
      } else if (v != null && ma != null) {
        elValHubPwr.textContent = `${v.toFixed(1)}V · ${ma}mA`;
      } else if (v != null) {
        elValHubPwr.textContent = `${v.toFixed(2)}V`;
      } else if (ma != null) {
        elValHubPwr.textContent = `${ma}mA`;
      } else if (telemetry.battery != null) {
        elValHubPwr.textContent = `${telemetry.battery}% BLE`;
      } else {
        elValHubPwr.textContent = 'ON';
      }
    }
    renderHubPortsStrip(sens);

    const gp = telemetry.gamepad || {};
    const gpConn = Boolean(gp.connected);
    const gpBat = gp.battery != null ? clamp(Number(gp.battery), 0, 100) : null;
    if (elPillGpTop) {
      elPillGpTop.hidden = !gpConn;
      if (gpConn) {
        if (gpBat != null) {
          const gCls = gpBat <= 20 ? 'bat-low' : (gpBat <= 50 ? 'bat-warn' : 'bat-ok');
          elPillGpTop.className = `pill pill-gp-top pill-clickable connected ${gCls}`;
          if (elGpTopBatFill) elGpTopBatFill.setAttribute('width', String((13.4 * gpBat / 100).toFixed(1)));
          if (elGpTopBatText) elGpTopBatText.textContent = `${gpBat}%`;
          elPillGpTop.title = `${gp.name || 'Gamepad'} • Battery ${gpBat}%`;
        } else {
          elPillGpTop.className = 'pill pill-gp-top pill-clickable connected bat-usb';
          if (elGpTopBatFill) elGpTopBatFill.setAttribute('width', '13.4');
          if (elGpTopBatText) elGpTopBatText.textContent = 'USB';
          elPillGpTop.title = `${gp.name || 'Gamepad'} • Xbox 360 USB receiver does not expose battery % to Linux (check ring LED on pad)`;
        }
      }
    }
    if (elGamepadStrip) {
      elGamepadStrip.hidden = !gpConn;
      if (gpConn) {
        const gpBase = clamp(gp.speed || 55, 25, 100);
        const gpEff = clamp(gp.effective_speed || gpBase, 25, 100);
        const gpTurbo = Boolean(gp.turbo);
        const rtPct = Number(gp.rt) || 0;
        const ltPct = Number(gp.lt) || 0;
        elGamepadName.textContent = gp.name || 'Gamepad Connected';
        if (elGamepadBatChip) {
          if (gpBat != null) {
            const cCls = gpBat <= 20 ? 'bat-low' : (gpBat <= 50 ? 'bat-warn' : 'bat-ok');
            elGamepadBatChip.className = `gamepad-bat-chip ${cCls}`;
            elGamepadBatChip.textContent = `BAT ${gpBat}%`;
          } else {
            elGamepadBatChip.className = 'gamepad-bat-chip';
            elGamepadBatChip.textContent = 'USB RX';
          }
        }
        if (rtPct > 0) {
          elGamepadGear.innerHTML = `${uiIcon('bolt')} RT GAS ${gpEff}%`;
        } else if (ltPct > 0) {
          elGamepadGear.textContent = `LT REV ${gpEff}%`;
        } else {
          elGamepadGear.innerHTML = gpTurbo ? `${uiIcon('bolt')} TURBO ${gpEff}%` : `Speed ${gpBase}%`;
        }
        if (elPadSpeed && document.activeElement !== elPadSpeed) {
          elPadSpeed.value = String(gpEff);
          elPadSpeedVal.textContent = `${gpEff}%`;
        }
      }
    }
    if (elGpModal && !elGpModal.hidden) {
      elGpModalConn.innerHTML = gpConn ? `${uiIcon('gamepad')} ${gp.name}` : 'Waiting for USB/BT controller...';
      const bList = Array.isArray(gp.buttons) ? gp.buttons : [];
      elGpLiveReadout.textContent = gpConn
        ? (bList.length ? `Pressed: ${bList.map(formatGpBtnLabel).join(' + ')}` : `L(${gp.lx || 0}, ${gp.ly || 0}) R(${gp.rx || 0}, ${gp.ry || 0}) RT:${gp.rt || 0}%`)
        : 'Plug in Xbox 360 / USB gamepad';
    }
    if (activeFsCam && elVideoFsOverlay && !elVideoFsOverlay.hidden) {
      elFsCamStatus.textContent = fmtCamSummary(getCamData(activeFsCam));
    }
    if (elPadRobotTarget) {
      const r2On = telemetry.hardware_slots && telemetry.hardware_slots.robot2 && telemetry.hardware_slots.robot2.selected_driver !== 'none';
      elPadRobotTarget.hidden = !r2On;
      if (!r2On && manualRobotTarget !== 'all') {
        manualRobotTarget = 'all';
        sendCommand({ cmd: 'gamepad_target', target: 'all' });
      }
    }
    if (elHwModal && !elHwModal.hidden) {
      updateHwSlotBadges();
    }
    if (gpConn && heldDriveDirs.length === 0) {
      const btns = Array.isArray(gp.buttons) ? gp.buttons : [];
      const ly = Number(gp.ly) || 0;
      const lx = Number(gp.lx) || 0;
      const setPadLit = (dir, lit) => {
        const b = document.querySelector(`.pad-btn[data-dir="${dir}"]`);
        if (b && !b.classList.contains('listening')) b.classList.toggle('pressed', lit);
      };
      setPadLit('forward', (Number(gp.rt) || 0) > 6 || (gamepadStickDrive && ly > 18) || (gamepadMap.forward && btns.includes(gamepadMap.forward)));
      setPadLit('backward', (Number(gp.lt) || 0) > 6 || (gamepadStickDrive && ly < -18) || (gamepadMap.backward && btns.includes(gamepadMap.backward)));
      setPadLit('left', (gamepadStickDrive && lx < -18) || (gamepadMap.left && btns.includes(gamepadMap.left)));
      setPadLit('right', (gamepadStickDrive && lx > 18) || (gamepadMap.right && btns.includes(gamepadMap.right)));
    }

    elTeachBadge.textContent = String((telemetry.custom_classes || []).filter((c) => c !== 'background').length);
    renderXrayBars();
    updateTeachModalLiveScores();
  }

  // ===== Live Code Bridge Preview (VS Code Dark+ IDE Syntax Highlighter) =====
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function highlightJsLine(line) {
    // Single-pass lexical tokenizer so strings/comments are never re-parsed
    const tokenRe =
      /(\/\/.*$)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|\b(async|await|while|if|else|for|return|break|continue|switch|case|try|catch)\b|\b(let|const|var|function|true|false|null|undefined)\b|\b(rover|Math|Number|String|console)\b|(\.)([A-Za-z_$][\w$]*)(\s*\()?|\b([A-Za-z_$][\w$]*)(\s*\()|\b(\d+(?:\.\d+)?)\b|(===|!==|==|!=|<=|>=|&&|\|\||=>|[+\-*/%!=<>])|([{}[\]])|([()])|([;,:])/g;

    let out = '';
    let lastIdx = 0;
    let m;
    while ((m = tokenRe.exec(line)) !== null) {
      if (m.index > lastIdx) {
        out += escapeHtml(line.slice(lastIdx, m.index));
      }
      if (m[1]) {
        out += `<span class="tok-com">${escapeHtml(m[1])}</span>`;
      } else if (m[2]) {
        out += `<span class="tok-str">${escapeHtml(m[2])}</span>`;
      } else if (m[3]) {
        out += `<span class="tok-kw">${escapeHtml(m[3])}</span>`;
      } else if (m[4]) {
        out += `<span class="tok-decl">${escapeHtml(m[4])}</span>`;
      } else if (m[5]) {
        out += `<span class="tok-obj">${escapeHtml(m[5])}</span>`;
      } else if (m[6]) {
        const dot = escapeHtml(m[6]);
        const name = escapeHtml(m[7]);
        const paren = m[8] ? m[8] : '';
        if (paren) {
          const spaces = paren.slice(0, -1);
          out += `<span class="tok-punc">${dot}</span><span class="tok-fn">${name}</span>${escapeHtml(spaces)}<span class="tok-par">(</span>`;
        } else {
          out += `<span class="tok-punc">${dot}</span><span class="tok-prop">${name}</span>`;
        }
      } else if (m[9]) {
        const spaces = m[10].slice(0, -1);
        out += `<span class="tok-fn">${escapeHtml(m[9])}</span>${escapeHtml(spaces)}<span class="tok-par">(</span>`;
      } else if (m[11]) {
        out += `<span class="tok-num">${escapeHtml(m[11])}</span>`;
      } else if (m[12]) {
        out += `<span class="tok-op">${escapeHtml(m[12])}</span>`;
      } else if (m[13]) {
        out += `<span class="tok-brk">${escapeHtml(m[13])}</span>`;
      } else if (m[14]) {
        out += `<span class="tok-par">${escapeHtml(m[14])}</span>`;
      } else if (m[15]) {
        out += `<span class="tok-punc">${escapeHtml(m[15])}</span>`;
      }
      lastIdx = tokenRe.lastIndex;
    }
    if (lastIdx < line.length) {
      out += escapeHtml(line.slice(lastIdx));
    }
    return out;
  }

  function renderHighlightedCode(codeText) {
    const src = codeText || '// Snap blocks together to see real JavaScript code!';
    elCodePreview.dataset.rawCode = src;
    const lines = src.split('\n');
    elCodePreview.innerHTML = lines
      .map(
        (ln, idx) =>
          `<div class="code-line"><span class="code-ln">${idx + 1}</span><span class="code-txt">${highlightJsLine(ln) || '&nbsp;'}</span></div>`
      )
      .join('');
  }

  function updateLiveCodePreview() {
    if (!workspace || elCodeDrawer.hidden) return;
    try {
      const jsGen = Blockly.JavaScript;
      jsGen.init(workspace);
      const raw = jsGen.workspaceToCode(workspace);
      // Strip internal highlight/checkStop boilerplate so students see clean, human-readable IDE code!
      const clean = raw
        .split('\n')
        .filter((line) => !line.includes('ctx.highlight(') && !line.includes('ctx.checkStop('))
        .map((line) => line.replace(/\bctx\./g, 'rover.'))
        .join('\n')
        .replace(/\n{3,}/g, '\n\n')
        .trim();

      renderHighlightedCode(clean);
    } catch (_err) {
      // ignore mid-drag partial states
    }
  }

  // ===== WebSocket Client =====
  function sendCommand(payload) {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    try {
      ws.send(JSON.stringify(payload));
    } catch (_err) {
      // ignore
    }
  }

  function clamp(v, min, max) {
    const n = Number(v);
    if (!Number.isFinite(n)) return 0;
    return Math.max(min, Math.min(max, Math.round(n)));
  }

  async function discoverBridgeConfig() {
    try {
      const resp = await fetch('/api/config', { cache: 'no-store' });
      if (resp.ok) {
        const cfg = await resp.json();
        const host = window.location.hostname || '127.0.0.1';
        if (cfg.ws_port) wsUrl = `ws://${host}:${cfg.ws_port}`;
        if (cfg.chassis_mode) elPillChassis.textContent = String(cfg.chassis_mode).toUpperCase();
        if (typeof cfg.conf_threshold === 'number') {
          const pct = Math.round(cfg.conf_threshold * 100);
          elXrayConf.value = String(pct);
          elXrayConfVal.textContent = `${pct}%`;
        }
        if (Array.isArray(cfg.custom_classes)) {
          telemetry.custom_classes = cfg.custom_classes;
          window.RoverBlocks.setCustomClasses(cfg.custom_classes);
          elTeachBadge.textContent = String(cfg.custom_classes.filter((c) => c !== 'background').length);
        }
        if (Array.isArray(cfg.custom_sounds)) {
          window.RoverBlocks.setCustomSounds(cfg.custom_sounds);
          elSoundsBadge.textContent = String(cfg.custom_sounds.length);
        }
        if (typeof cfg.photos_count === 'number' && elPhotosBadge) {
          elPhotosBadge.textContent = String(cfg.photos_count);
        }
        if (cfg.photos_dir && elPhotosFolderPath) {
          elPhotosFolderPath.textContent = cfg.photos_dir;
        }
        if (cfg.gamepad && typeof cfg.gamepad === 'object') {
          telemetry.gamepad = { ...telemetry.gamepad, ...cfg.gamepad };
        }
        if (cfg.speaker_url && elSpeakerUrlText) {
          elSpeakerUrlText.textContent = cfg.speaker_url;
          if (elSpeakerLanLink) elSpeakerLanLink.href = cfg.speaker_url;
        }
        if (typeof cfg.speaker_count === 'number') {
          speakerCount = cfg.speaker_count;
          if (elSpeakerConnPill) elSpeakerConnPill.textContent = `${speakerCount} Phone${speakerCount === 1 ? '' : 's'}`;
        }
        if (cfg.hardware && cfg.hardware.slots) {
          telemetry.hardware_slots = cfg.hardware.slots;
        }
        if (cfg.cameras) {
          if (cfg.cameras.cam1) {
            telemetry.cameras.cam1 = { ...telemetry.cameras.cam1, ...cfg.cameras.cam1, source: String(cfg.cameras.cam1.source ?? '') };
          }
          if (cfg.cameras.cam2) {
            telemetry.cameras.cam2 = { ...telemetry.cameras.cam2, ...cfg.cameras.cam2, source: String(cfg.cameras.cam2.source ?? '') };
          }
          applyCameraViewMode(telemetry.cameras.cam2.enabled ? 'both' : 'cam1');
        }
      }
    } catch (_err) {
      // fallback
    }
  }

  function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    try {
      ws = new WebSocket(wsUrl);
    } catch (_err) {
      scheduleReconnect();
      return;
    }

    ws.onopen = () => {
      telemetry.wsConnected = true;
      sendCommand({ cmd: 'gamepad_map', map: gamepadMap, stick_drive: gamepadStickDrive, right_stick_r2: gamepadRightStickR2 });
      sendCommand({ cmd: 'gamepad_target', target: manualRobotTarget });
      updateDashboard();
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data && data.type === 'telemetry') {
          telemetry.object = typeof data.object === 'string' ? data.object : '';
          telemetry.objects = Array.isArray(data.objects) ? data.objects : [];
          telemetry.qr = typeof data.qr === 'string' ? data.qr : '';
          telemetry.x = Number(data.x) || 0;
          telemetry.size = Number(data.size) || 0;
          telemetry.wedo_connected = Boolean(data.wedo_connected);
          if (data.hardware_driver) telemetry.hardware_driver = data.hardware_driver;
          if (data.hardware_selected) telemetry.hardware_selected = data.hardware_selected;
          if (data.hardware_label) telemetry.hardware_label = data.hardware_label;
          if (data.hardware_slots && typeof data.hardware_slots === 'object') {
            telemetry.hardware_slots = data.hardware_slots;
          }
          if (data.chassis_mode) telemetry.chassis_mode = data.chassis_mode;
          telemetry.battery = data.battery;
          telemetry.left_motor = Number(data.left_motor) || 0;
          telemetry.right_motor = Number(data.right_motor) || 0;
          telemetry.led = typeof data.led === 'string' ? data.led : 'blue';
          if (data.sensors && typeof data.sensors === 'object') {
            telemetry.sensors = { ...telemetry.sensors, ...data.sensors };
            if (window.RoverBlocks && window.RoverBlocks.setHubPorts) {
              window.RoverBlocks.setHubPorts(telemetry.sensors.ports || {});
            }
          }
          if (typeof data.speaker_count === 'number') {
            speakerCount = data.speaker_count;
            if (elSpeakerConnPill) {
              elSpeakerConnPill.textContent = `${speakerCount} Phone${speakerCount === 1 ? '' : 's'}`;
              elSpeakerConnPill.classList.toggle('connected', speakerCount > 0);
            }
          }
          if (typeof data.color === 'string') telemetry.color = data.color;
          if (typeof data.color_hex === 'string') telemetry.color_hex = data.color_hex;
          telemetry.custom_scores = (data.custom_scores && typeof data.custom_scores === 'object') ? data.custom_scores : {};
          telemetry.top_matches = Array.isArray(data.top_matches) ? data.top_matches : [];
          if (data.cameras && typeof data.cameras === 'object') {
            const prevCam2 = telemetry.cameras.cam2.enabled;
            if (data.cameras.cam1) telemetry.cameras.cam1 = { ...telemetry.cameras.cam1, ...data.cameras.cam1 };
            if (data.cameras.cam2) telemetry.cameras.cam2 = { ...telemetry.cameras.cam2, ...data.cameras.cam2 };
            if (prevCam2 !== telemetry.cameras.cam2.enabled) {
              applyCameraViewMode(telemetry.cameras.cam2.enabled ? 'both' : 'cam1');
            }
          }
          if (Array.isArray(data.custom_classes)) {
            const prevKey = telemetry.custom_classes.join('|');
            const nextKey = data.custom_classes.join('|');
            telemetry.custom_classes = data.custom_classes;
            window.RoverBlocks.setCustomClasses(data.custom_classes);
            if (prevKey !== nextKey) {
              renderCustomObjectsStrip();
              if (workspace && workspace.getToolbox) {
                try { workspace.getToolbox().refreshSelection(); } catch (_err) {}
              }
            }
          }
          if (data.gamepad && typeof data.gamepad === 'object') {
            telemetry.gamepad = { ...telemetry.gamepad, ...data.gamepad };
          }
          if (Array.isArray(data.gamepad_events) && data.gamepad_events.length > 0) {
            for (const evBtn of data.gamepad_events) {
              if (gpListeningAction) {
                // Capture ANY gamepad button for remapping!
                for (const act of Object.keys(gamepadMap)) {
                  if (act !== gpListeningAction && gamepadMap[act] === evBtn) {
                    gamepadMap[act] = '';
                  }
                }
                gamepadMap[gpListeningAction] = evBtn;
                const actionMeta = GAMEPAD_ACTIONS.find((a) => a.id === gpListeningAction);
                gpListeningAction = null;
                saveGamepadMap();
                renderGamepadMapUi();
                playSynthSound('beep');
                elGpMapStatus.textContent = `Assigned [${formatGpBtnLabel(evBtn)}] to ${actionMeta ? actionMeta.label : 'action'}!`;
                continue;
              }
              // Always-on Parallel Scratch Workflow Launcher: pressing ANY button with a matching
              // `when gamepad [...] pressed` hat runs that workflow immediately in parallel!
              const launchedParallel = launchParallelGamepadWorkflows(evBtn);
              if (launchedParallel) {
                continue;
              }
              const actions = Object.keys(gamepadMap).filter((act) => gamepadMap[act] === evBtn);
              for (const act of actions) {
                if (act === 'stop') {
                  if (activeRunToken) stopProgram(true);
                } else if (act === 'run_toggle') {
                  if (activeRunToken) stopProgram(false);
                  else runProgram();
                } else if (act === 'take_photo') {
                  const detLbl = getCamData('cam1').object || 'gamepad';
                  captureEvidencePhoto('cam1', detLbl, true);
                } else if (act === 'sound_1' || act === 'sound_2' || act === 'sound_3' || act === 'sound_4' || act === 'led_cycle') {
                  const chosenSnd = gamepadSounds[act];
                  if (chosenSnd) playSynthSound(chosenSnd);
                } else if (act === 'speed_down' || act === 'speed_up') {
                  if (telemetry.gamepad.speed) {
                    const nextSpd = clamp(telemetry.gamepad.speed, 25, 100);
                    elPadSpeed.value = String(nextSpd);
                    elPadSpeedVal.textContent = `${nextSpd}%`;
                    playSynthSound(nextSpd >= 100 ? 'tada' : 'beep');
                  } else {
                    playSynthSound('beep');
                  }
                }
              }
            }
          }
          updateDashboard();
        }
      } catch (_err) {
        // ignore
      }
    };

    ws.onclose = () => {
      telemetry.wsConnected = false;
      telemetry.wedo_connected = false;
      updateDashboard();
      scheduleReconnect();
    };

    ws.onerror = () => {
      try {
        if (ws) ws.close();
      } catch (_err) {
        // ignore
      }
    };
  }

  function scheduleReconnect() {
    if (reconnectTimer !== null) return;
    reconnectTimer = setTimeout(async () => {
      reconnectTimer = null;
      await discoverBridgeConfig();
      connectWebSocket();
    }, 1500);
  }

  // ===== Teach My Rover AI Modal Logic =====
  function setTeachStatus(msg, kind = '') {
    elTeachStatus.className = 'teach-status' + (kind ? ' ' + kind : '');
    elTeachStatus.textContent = msg;
  }

  let lastHubPortsKey = '';

  function renderHubPortsStrip(sens) {
    if (!elHubPortsChips) return;
    const ports = (sens && sens.ports) || {};
    const p1 = String(ports['1'] || '');
    const p2 = String(ports['2'] || '');
    const r1 = (telemetry.hardware_slots && telemetry.hardware_slots.robot1) || {};
    const swapPorts = Boolean(r1.swap_ports);
    const key = `${telemetry.wedo_connected}|${p1}|${p2}|${swapPorts}|${telemetry.chassis_mode || ''}`;
    if (key === lastHubPortsKey) return;
    lastHubPortsKey = key;
    if (window.RoverBlocks && window.RoverBlocks.setHubPorts) {
      window.RoverBlocks.setHubPorts(ports);
    }
    if (workspace && workspace.getToolbox) {
      try { workspace.getToolbox().refreshSelection(); } catch (_err) {}
    }

    const niceDev = (dev) => {
      if (dev === 'motor') return { icon: 'gear', label: 'Motor', snippet: 'motor' };
      if (dev === 'distance') return { icon: 'ruler', label: 'Distance', snippet: 'distance' };
      if (dev === 'tilt') return { icon: 'tilt', label: 'Tilt', snippet: 'tilt' };
      if (dev === 'color' || dev === 'color_distance') return { icon: 'palette', label: dev === 'color' ? 'Color' : 'Color+Dist', snippet: 'color' };
      if (dev) return { icon: 'plug', label: dev, snippet: 'motor' };
      return null;
    };

    const chips = [];
    for (const [pNum, rawDev] of [['1', p1], ['2', p2]]) {
      const info = niceDev(rawDev);
      if (info) {
        const motorRole = rawDev === 'motor' ? (pNum === '1' ? (swapPorts ? ' B' : ' A') : (swapPorts ? ' A' : ' B')) : '';
        chips.push(
          `<button class="hub-port-chip" type="button" data-add-snippet="${info.snippet}" title="Click to add a ready Scratch block for Port ${pNum} (${info.label}${motorRole})!">P${pNum}${motorRole}: ${uiIcon(info.icon)} ${info.label} +</button>`
        );
      } else {
        chips.push(
          `<span class="hub-port-chip empty" title="Plug a WeDo motor, distance, or tilt sensor into Port ${pNum}">P${pNum}: ${telemetry.wedo_connected ? 'Empty' : '—'}</span>`
        );
      }
    }
    // Always include a 1-click Color Sensor block shortcut (uses Camera or Hub Color Sensor)
    chips.push(
      `<button class="hub-port-chip" type="button" data-add-snippet="color" title="Click to add a Scratch workflow: press X -> announce detected color!">${uiIcon('palette')} Color +</button>`
    );
    elHubPortsChips.innerHTML = chips.join('');
  }

  function insertQuickDeviceSnippet(kind) {
    if (!workspace) return;
    // Place neatly to the right/below existing top blocks
    const tops = workspace.getTopBlocks(false);
    const x = 420 + (tops.length % 2) * 40;
    const y = 36 + tops.length * 70;
    let blockState = null;

    if (kind === 'motor') {
      blockState = {
        type: 'rover_when_gamepad_btn',
        x, y,
        fields: { BTN: 'y' },
        next: {
          block: {
            type: 'rover_move_for',
            fields: { DIR: 'forward' },
            inputs: {
              SPEED: { shadow: { type: 'math_number', fields: { NUM: 60 } } },
              SECONDS: { shadow: { type: 'math_number', fields: { NUM: 0.8 } } }
            }
          }
        }
      };
    } else if (kind === 'distance') {
      blockState = {
        type: 'rover_when_distance_lt',
        x, y,
        fields: { DIST: 5 },
        next: {
          block: {
            type: 'rover_stop_motors',
            next: {
              block: { type: 'rover_play_sound', fields: { SOUND: 'alarm' } }
            }
          }
        }
      };
    } else if (kind === 'tilt') {
      blockState = {
        type: 'rover_when_tilt',
        x, y,
        fields: { DIR: 'any' },
        next: {
          block: {
            type: 'rover_set_led',
            fields: { COLOR: 'yellow' },
            next: {
              block: {
                type: 'rover_hub_buzzer',
                fields: { FREQ: '523' },
                inputs: { SEC: { shadow: { type: 'math_number', fields: { NUM: 0.3 } } } }
              }
            }
          }
        }
      };
    } else if (kind === 'color') {
      blockState = {
        type: 'rover_when_gamepad_btn',
        x, y,
        fields: { BTN: 'x' },
        next: {
          block: {
            type: 'rover_say_text',
            inputs: {
              TEXT: { block: { type: 'rover_detected_color', fields: { SRC: 'cam1' } } }
            }
          }
        }
      };
    }

    if (!blockState) return;
    Blockly.serialization.blocks.append(blockState, workspace);
    saveToLocalStorage();
    updateLiveCodePreview();
    playSynthSound('beep');
    setBanner(`Added ready Scratch workflow for "${kind}"! Customize its button or blocks anytime.`, 'running');
  }

  function renderCustomObjectsStrip() {
    if (!elCustomObjectsChips) return;
    const allNames = [];
    const seen = new Set();
    for (const c of teachDataset) {
      if (!seen.has(c.name)) {
        seen.add(c.name);
        allNames.push({ name: c.name, trained: Boolean(c.trained), count: c.count });
      }
    }
    for (const name of telemetry.custom_classes || []) {
      if (!seen.has(name)) {
        seen.add(name);
        allNames.push({ name, trained: true, count: null });
      }
    }
    if (allNames.length === 0) {
      elCustomObjectsChips.innerHTML = '<button class="custom-obj-chip untrained" type="button" data-open-teach="1">+ Teach your first object</button>';
      return;
    }
    elCustomObjectsChips.innerHTML = allNames
      .map((item) => {
        const cls = item.trained ? '' : ' untrained';
        const suffix = item.trained ? '' : ` (${item.count || 0} photos - Train!)`;
        return `<button class="custom-obj-chip${cls}" type="button" data-open-teach="1" title="Click to manage in Teach AI">${uiIcon('star')} ${item.name}${suffix}</button>`;
      })
      .join('');
  }

  async function refreshTeachDataset() {
    try {
      const resp = await fetch('/api/custom_ai/status', { cache: 'no-store' });
      if (!resp.ok) return;
      const data = await resp.json();
      teachDataset = Array.isArray(data.classes) ? data.classes : [];
      if (Array.isArray(data.trained_classes)) {
        telemetry.custom_classes = data.trained_classes;
        window.RoverBlocks.setCustomClasses(data.trained_classes);
        if (workspace && workspace.getToolbox) {
          try { workspace.getToolbox().refreshSelection(); } catch (_err) {}
        }
      }
      renderTeachClassList();
      renderCustomObjectsStrip();
      if (data.is_trained && data.last_trained_at) {
        setTeachStatus(`AI brain ready (${data.trained_classes.length} class(es), trained in ${data.last_train_sec}s).`, 'ok');
      }
    } catch (_err) {
      setTeachStatus('Could not reach AI trainer API.', 'err');
    }
  }

  function renderTeachClassList() {
    if (teachDataset.length === 0) {
      elTeachClassList.innerHTML =
        '<div class="teach-empty">No custom objects yet.<br/>Type a name above (like <strong>my_cat</strong> or <strong>lego_car</strong>) and click <strong>+ Add Object</strong>!</div>';
      return;
    }

    const scores = telemetry.custom_scores || {};
    elTeachClassList.innerHTML = teachDataset
      .map((cls) => {
        const thumbs = (cls.thumbs || [])
          .map((f) => `<img src="/api/custom_ai/thumb/${encodeURIComponent(cls.name)}/${encodeURIComponent(f)}" alt="${cls.name}" />`)
          .join('');
        const pct = Number(scores[cls.name]) || 0;
        const badgeCls = cls.count >= 5 ? ' ready' : '';
        return `
          <div class="class-card" data-class="${cls.name}">
            <div class="class-card-top">
              <div class="class-title-wrap">
                <span class="class-title">${uiIcon('star')} ${cls.name}</span>
                <span class="class-count${badgeCls}">${cls.count} photos</span>
              </div>
              <div class="class-actions">
                <button class="btn btn-light btn-cap-1" data-class="${cls.name}" type="button">${uiIcon('camera')} +1</button>
                <button class="btn btn-primary btn-cap-5" data-class="${cls.name}" type="button">${uiIcon('camera')} Burst x5</button>
                <button class="btn btn-light btn-upload" data-class="${cls.name}" type="button">${uiIcon('upload')} Upload</button>
                <button class="btn btn-light btn-rename" data-class="${cls.name}" type="button" title="Rename object">${uiIcon('edit')}</button>
                <button class="btn btn-light btn-del" data-class="${cls.name}" type="button" title="Delete object">&times;</button>
              </div>
            </div>
            ${thumbs ? `<div class="class-thumbs">${thumbs}</div>` : ''}
            ${cls.trained ? `
              <div class="class-live-meter">
                <span>Live match:</span>
                <div class="xray-bar-bg"><div id="teach-bar-${cls.name}" class="xray-bar-fill is-custom" style="width:${pct}%"></div></div>
                <span id="teach-pct-${cls.name}">${pct}%</span>
              </div>` : ''}
          </div>`;
      })
      .join('');
  }

  async function captureSample(className, burstCount = 1) {
    setTeachStatus(`Capturing ${burstCount} photo(s) for "${className}"...`);
    for (let i = 0; i < burstCount; i++) {
      const resp = await fetch('/api/custom_ai/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ class_name: className, crop: 'center' })
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) {
        setTeachStatus(res.error || 'Capture failed', 'err');
        return;
      }
      if (burstCount > 1 && i < burstCount - 1) {
        await new Promise((r) => setTimeout(r, 240));
      }
    }
    playSynthSound('beep');
    await refreshTeachDataset();
    setTeachStatus(`Saved ${burstCount} photo(s) for "${className}". Now click Train AI!`, 'ok');
  }

  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  }

  async function handlePhotosSelected(files) {
    if (!uploadTargetClass || !files || files.length === 0) return;
    setTeachStatus(`Uploading ${files.length} photo(s) for "${uploadTargetClass}"...`);
    const dataUrls = [];
    for (const f of Array.from(files).slice(0, 25)) {
      dataUrls.push(await fileToDataUrl(f));
    }
    const resp = await fetch('/api/custom_ai/upload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ class_name: uploadTargetClass, images: dataUrls })
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      setTeachStatus(res.error || 'Upload failed', 'err');
      return;
    }
    playSynthSound('beep');
    await refreshTeachDataset();
    setTeachStatus(`Uploaded ${res.saved} photo(s) for "${uploadTargetClass}". Now click Train AI!`, 'ok');
  }

  async function trainCustomAi() {
    elBtnTrainAi.disabled = true;
    setTeachStatus('Training neural network on your photos...');
    try {
      const resp = await fetch('/api/custom_ai/train', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}'
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) {
        setTeachStatus(res.error || 'Training failed', 'err');
        return;
      }
      playSynthSound('victory');
      await refreshTeachDataset();
      setTeachStatus(
        `Trained ${res.classes.length} object(s) from ${res.total_photos} photos in ${res.train_sec}s! Ready in AI Vision blocks.`,
        'ok'
      );
      setBanner(`Custom AI trained (${res.classes.join(', ')}) — select them in AI Vision blocks!`, 'running');
    } catch (err) {
      setTeachStatus(`Training error: ${err.message}`, 'err');
    } finally {
      elBtnTrainAi.disabled = false;
    }
  }

  function openTeachModal() {
    elTeachModal.hidden = false;
    elTeachCameraImg.src = `/stream/cam1.mjpg?teach=${Date.now()}`;
    refreshTeachDataset();
  }

  function closeTeachModal() {
    elTeachModal.hidden = true;
    elTeachCameraImg.src = '';
  }

  // ===== Evidence Photos Gallery (Date & Time Stamped Snapshots) =====
  async function captureEvidencePhoto(camId = 'cam1', label = 'snapshot', manual = true) {
    try {
      const resp = await fetch('/api/photos/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cam: camId, label: String(label || 'snapshot'), manual, cooldown_sec: 3.0 })
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) {
        if (manual) setBanner(res.error || 'Could not take photo (check camera connection).', 'stopped');
        return res;
      }
      if (!res.skipped) {
        playSynthSound('shutter');
        const wrap = camId === 'cam2' ? elWrapCam2 : elWrapCam1;
        const frameEl = wrap && wrap.querySelector('.camera-frame');
        if (frameEl) {
          frameEl.classList.remove('flash');
          void frameEl.offsetWidth;
          frameEl.classList.add('flash');
        }
        if (elPhotosBadge && typeof res.count === 'number') {
          elPhotosBadge.textContent = String(res.count);
        }
        setBanner(`Photo saved: ${res.filename}`, 'running');
      }
      if (elPhotosModal && !elPhotosModal.hidden) {
        refreshPhotosGallery();
      }
      return res;
    } catch (err) {
      if (manual) setBanner(`Photo error: ${err.message}`, 'stopped');
      return { ok: false };
    }
  }

  async function refreshPhotosGallery() {
    if (!elPhotosGrid) return;
    try {
      const resp = await fetch('/api/photos/list', { cache: 'no-store' });
      if (!resp.ok) return;
      const data = await resp.json();
      if (elPhotosBadge) elPhotosBadge.textContent = String(data.count || 0);
      if (elPhotosFolderPath && data.folder) elPhotosFolderPath.textContent = data.folder;
      const list = Array.isArray(data.photos) ? data.photos : [];
      if (list.length === 0) {
        elPhotosGrid.innerHTML =
          '<div class="teach-empty">No photos captured yet — click the camera button on any video feed or use the <strong>take photo</strong> Scratch block!</div>';
        return;
      }
      elPhotosGrid.innerHTML = list
        .map(
          (p) => `
            <div class="photo-card">
              <a href="/api/photos/file/${encodeURIComponent(p.filename)}" target="_blank" rel="noopener">
                <img src="/api/photos/file/${encodeURIComponent(p.filename)}" alt="${p.label}" loading="lazy" />
              </a>
              <div class="photo-meta">
                <strong>${uiIcon('camera')} ${p.label} (${String(p.cam || 'cam1').toUpperCase()})</strong>
                <span>${p.created} • ${p.size_kb} KB</span>
                <div class="photo-actions">
                  <a href="/api/photos/file/${encodeURIComponent(p.filename)}?download=1" download="${p.filename}">Download</a>
                  <button type="button" data-del-photo="${p.filename}">Delete</button>
                </div>
              </div>
            </div>`
        )
        .join('');
    } catch (_err) {}
  }

  // ===== Sound & Voice Studio Modal (Mic Recording + Audio Upload) =====
  function renderCustomSoundList() {
    elSoundsBadge.textContent = String(customSoundsMeta.length);
    window.RoverBlocks.setCustomSounds(customSoundsMeta.map((s) => s.name));
    if (elGpModal && !elGpModal.hidden) renderGamepadMapUi();

    if (customSoundsMeta.length === 0) {
      elCustomSoundList.innerHTML =
        '<span class="xray-empty">No custom recordings yet — type a name above and press Record Mic or Upload MP3/WAV!</span>';
      return;
    }

    elCustomSoundList.innerHTML = customSoundsMeta
      .map(
        (s) => `
          <span class="sound-chip">
            <button class="sound-chip-del" data-play-custom="${s.name}" type="button" title="Play">${uiIcon('play')}</button>
            <span>${uiIcon('mic')} ${s.name}</span>
            <button class="sound-chip-del" data-del-custom="${s.name}" type="button" title="Delete">&times;</button>
          </span>`
      )
      .join('');
  }

  async function refreshCustomSounds() {
    try {
      const resp = await fetch('/api/sounds/list', { cache: 'no-store' });
      if (resp.ok) {
        const data = await resp.json();
        customSoundsMeta = Array.isArray(data.sounds) ? data.sounds : [];
        renderCustomSoundList();
      }
    } catch (_err) {}
  }

  async function saveSoundDataUrl(name, dataUrl, filenameHint = '') {
    const resp = await fetch('/api/sounds/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, data_url: dataUrl, filename: filenameHint })
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      elSoundStatus.textContent = res.error || 'Could not save sound.';
      return;
    }
    customSoundsMeta = Array.isArray(res.sounds) ? res.sounds : [];
    renderCustomSoundList();
    elSoundStatus.textContent = `Saved "${res.name}" — now select it inside the "play sound" Scratch block!`;
    playSynthSound('beep');
  }

  async function toggleMicRecording() {
    if (mediaRecorder && mediaRecorder.state === 'recording') {
      mediaRecorder.stop();
      return;
    }

    let name = elInputSoundName.value.trim();
    if (!name) {
      name = `my_sound_${customSoundsMeta.length + 1}`;
      elInputSoundName.value = name;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      elSoundStatus.textContent = 'Microphone recording is not available in this browser — use Upload MP3/WAV instead.';
      return;
    }

    try {
      recStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      recChunks = [];
      mediaRecorder = new MediaRecorder(recStream);
      mediaRecorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) recChunks.push(ev.data);
      };
      mediaRecorder.onstop = async () => {
        clearInterval(recTimerId);
        recTimerId = null;
        elBtnRecToggle.classList.remove('recording');
        elBtnRecToggle.innerHTML = `${uiIcon('rec')} Record Mic`;
        elRecTimer.textContent = '0:00';
        if (recStream) {
          recStream.getTracks().forEach((t) => t.stop());
          recStream = null;
        }
        const blob = new Blob(recChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
        const reader = new FileReader();
        reader.onload = async () => {
          await saveSoundDataUrl(name, String(reader.result), `${name}.webm`);
          elInputSoundName.value = '';
        };
        reader.readAsDataURL(blob);
      };

      mediaRecorder.start();
      recStartMs = performance.now();
      elBtnRecToggle.classList.add('recording');
      elBtnRecToggle.innerHTML = `${uiIcon('stop')} Stop &amp; Save`;
      elSoundStatus.textContent = `Recording "${name}"... Speak into your microphone, then click Stop & Save!`;
      recTimerId = setInterval(() => {
        const secs = Math.floor((performance.now() - recStartMs) / 1000);
        const m = Math.floor(secs / 60);
        const s = String(secs % 60).padStart(2, '0');
        elRecTimer.textContent = `${m}:${s}`;
        if (secs >= 20 && mediaRecorder && mediaRecorder.state === 'recording') {
          mediaRecorder.stop();
        }
      }, 200);
    } catch (err) {
      elSoundStatus.textContent = `Microphone error: ${err.message || err}`;
    }
  }

  // ===== Universal Multi-Robot Hardware Manager Modal (Simultaneous Robot 1 + Robot 2) =====
  function updateHwSlotBadges() {
    const s1 = (telemetry.hardware_slots && telemetry.hardware_slots.robot1) || {};
    const s2 = (telemetry.hardware_slots && telemetry.hardware_slots.robot2) || {};
    if (elDotSlot1) elDotSlot1.classList.toggle('connected', Boolean(s1.connected));
    if (elDotSlot2) elDotSlot2.classList.toggle('connected', Boolean(s2.connected));
    if (elLabelSlot1) elLabelSlot1.textContent = s1.connected ? `${s1.device_label || 'OK'}${s1.battery != null ? ' ' + s1.battery + '%' : ''}` : (s1.selected_driver || 'auto');
    if (elLabelSlot2) elLabelSlot2.textContent = s2.connected ? `${s2.device_label || 'OK'}${s2.battery != null ? ' ' + s2.battery + '%' : ''}` : (s2.selected_driver === 'none' ? 'Slot Off' : (s2.selected_driver || 'none'));
    if (elTabSlot1) elTabSlot1.classList.toggle('active', activeHwSlot === 'robot1');
    if (elTabSlot2) elTabSlot2.classList.toggle('active', activeHwSlot === 'robot2');
  }

  function renderHwCards(selectedId) {
    const list = activeHwSlot === 'robot1'
      ? hwCatalog.filter((item) => item.id !== 'none')
      : hwCatalog;
    elHwDriverGrid.innerHTML = list
      .map((item) => {
        const sel = item.id === selectedId ? ' selected' : '';
        return `
          <button class="hw-card${sel}" data-driver="${item.id}" type="button">
            <span class="hw-card-title">${item.name}</span>
            <span class="hw-card-desc">${item.desc}</span>
          </button>`;
      })
      .join('');
  }

  function syncHwSlotForm() {
    updateHwSlotBadges();
    const slotObj = (telemetry.hardware_slots && telemetry.hardware_slots[activeHwSlot]) || {};
    const mode = slotObj.mode || 'tank';
    const radio = document.querySelector(`input[name="hw-mode"][value="${mode}"]`);
    if (radio) radio.checked = true;
    if (elInputHwAddr) {
      elInputHwAddr.value = slotObj.ble_address || (slotObj.serial_port && slotObj.serial_port !== 'auto' ? slotObj.serial_port : '');
    }
    if (elChkHwInvL) elChkHwInvL.checked = Boolean(slotObj.invert_left);
    if (elChkHwInvR) elChkHwInvR.checked = slotObj.invert_right !== undefined ? Boolean(slotObj.invert_right) : true;
    if (elChkHwSwap) elChkHwSwap.checked = Boolean(slotObj.swap_ports);
    renderHwCards(slotObj.selected_driver || (activeHwSlot === 'robot2' ? 'none' : 'auto'));
  }

  async function openHwModal() {
    elHwModal.hidden = false;
    elHwStatus.textContent = 'Loading supported hardware drivers...';
    try {
      const resp = await fetch('/api/hardware/status', { cache: 'no-store' });
      if (resp.ok) {
        const st = await resp.json();
        hwCatalog = Array.isArray(st.catalog) ? st.catalog : [];
        telemetry.hardware_selected = st.selected_driver || 'auto';
        telemetry.chassis_mode = st.mode || 'tank';
        if (st.slots) telemetry.hardware_slots = st.slots;
        syncHwSlotForm();
        elHwStatus.textContent = `Active: ${st.device_label} (${st.connected ? 'Connected' : 'Scanning'})`;
      }
    } catch (_err) {
      elHwStatus.textContent = 'Could not load hardware status.';
    }
  }

  async function switchHardwareDriver(driverId, explicitAddr = null, explicitPort = null) {
    const modeInput = document.querySelector('input[name="hw-mode"]:checked');
    const mode = modeInput ? modeInput.value : 'tank';
    const rawAddr = explicitAddr !== null ? explicitAddr : (elInputHwAddr ? elInputHwAddr.value.trim() : '');
    const isUsbPath = rawAddr.startsWith('/dev/') || /^COM\d+/i.test(rawAddr);
    const bleAddress = isUsbPath ? '' : rawAddr;
    const serialPort = explicitPort !== null ? explicitPort : (isUsbPath ? rawAddr : 'auto');

    elHwStatus.textContent = `Configuring ${activeHwSlot.toUpperCase()} -> ${driverId}...`;
    try {
      const resp = await fetch('/api/hardware/switch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slot: activeHwSlot,
          driver: driverId,
          mode,
          ble_address: bleAddress,
          serial_port: serialPort
        })
      });
      const res = await resp.json();
      if (!resp.ok || !res.ok) {
        elHwStatus.textContent = res.error || 'Switch failed';
        return;
      }
      telemetry.hardware_selected = res.selected_driver;
      telemetry.hardware_label = res.device_label;
      telemetry.chassis_mode = res.mode;
      if (res.slots) telemetry.hardware_slots = res.slots;
      syncHwSlotForm();
      updateDashboard();
      playSynthSound('beep');
      const slotInfo = (res.slots && res.slots[activeHwSlot]) || res;
      elHwStatus.textContent = `${activeHwSlot.toUpperCase()} set to ${slotInfo.device_label || driverId} (${(slotInfo.mode || mode).toUpperCase()}).`;
      setBanner(`${activeHwSlot.toUpperCase()} updated: ${slotInfo.device_label || driverId}`, '');
    } catch (err) {
      elHwStatus.textContent = `Error: ${err.message}`;
    }
  }

  async function scanNearbyHardware() {
    elBtnHwScan.disabled = true;
    elBtnHwScan.textContent = 'Scanning (4s)...';
    const includeUnknown = Boolean(elChkHwUnknown && elChkHwUnknown.checked);
    elHwStatus.textContent = 'Scanning Bluetooth LE & USB ports — make sure your 2nd robot hub is powered ON!';
    elHwScanResults.hidden = false;
    elHwScanResults.innerHTML = '<div class="hw-scan-item"><span>Searching nearby BLE & USB robots...</span></div>';
    try {
      const resp = await fetch('/api/hardware/scan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ timeout: 4.0, include_unknown: includeUnknown })
      });
      const res = await resp.json();
      const devs = Array.isArray(res.devices) ? res.devices : [];
      const s1 = (telemetry.hardware_slots && telemetry.hardware_slots.robot1) || {};
      const r1Connected = Boolean(s1.connected);

      const rows = [];
      if (r1Connected) {
        const ports = (telemetry.sensors && telemetry.sensors.ports) || {};
        const pList = ['1', '2']
          .map((n) => (ports[n] ? `P${n}:${ports[n]}` : ''))
          .filter(Boolean)
          .join(', ');
        rows.push(`
          <div class="hw-scan-item" style="background:#e8f8ee;border-color:#86efac;">
            <div class="hw-scan-meta">
              <strong>${uiIcon('check')} ${s1.device_label || 'Robot 1'} (Already Connected on Robot 1)</strong>
              <span>Connected BLE hubs hide from scan • Attached ports: ${pList || 'none detected yet'}</span>
            </div>
          </div>`);
      }

      if (devs.length === 0) {
        rows.push(
          `<div class="hw-scan-item"><span>No additional unlinked robots found.${includeUnknown ? '' : ' Turn on your 2nd robot (or tick "Show unknown BLE" for unlisted Chinese kits).'}</span></div>`
        );
        elHwStatus.textContent = r1Connected
          ? `Robot 1 (${s1.device_label}) is already connected. No other unlinked robots found.`
          : 'Scan finished — 0 robots found. Press the hub power button and scan again!';
      } else {
        // Protect Robot 1 from accidental replacement when it's already connected!
        const targetSlot = (activeHwSlot === 'robot1' && r1Connected) ? 'robot2' : activeHwSlot;
        for (const d of devs) {
          const tag = d.transport === 'usb' ? 'USB' : `BLE ${d.rssi}dBm`;
          const kindBadge = d.is_robot ? d.suggested_driver : 'unknown BLE (not a known robot)';
          const uuidHint = d.uuids && d.uuids.length ? ` • ${d.uuids[0].slice(0, 8)}` : '';
          rows.push(`
            <div class="hw-scan-item">
              <div class="hw-scan-meta">
                <strong>${d.name}</strong>
                <span>${tag} • ${d.address} • ${kindBadge}${uuidHint}</span>
              </div>
              <button class="btn btn-primary btn-xs-assign" data-scan-slot="${targetSlot}" data-scan-addr="${d.address}" data-scan-driver="${d.suggested_driver}" data-scan-transport="${d.transport}" type="button">
                Connect to ${targetSlot === 'robot2' ? 'Robot 2' : 'Robot 1'}
              </button>
            </div>`);
        }
        elHwStatus.textContent = `Found ${devs.length} device(s) — click Connect to bind to ${targetSlot.toUpperCase()}!`;
      }
      elHwScanResults.innerHTML = rows.join('');
    } catch (err) {
      elHwStatus.textContent = `Scan error: ${err.message}`;
    } finally {
      elBtnHwScan.disabled = false;
      elBtnHwScan.innerHTML = `${uiIcon('search')} Scan Nearby Robots (BLE &amp; USB)`;
    }
  }

  // ===== Gamepad Button Remapper Helpers =====
  function loadGamepadMap() {
    try {
      const savedRoute = localStorage.getItem(AUDIO_ROUTE_STORAGE_KEY);
      if (savedRoute === 'pc' || savedRoute === 'phone' || savedRoute === 'both') {
        audioRoute = savedRoute;
        if (elSelAudioRoute) elSelAudioRoute.value = audioRoute;
      }
      const raw = localStorage.getItem(GAMEPAD_MAP_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && parsed.map && typeof parsed.map === 'object') {
        gamepadMap = { ...DEFAULT_GAMEPAD_MAP, ...parsed.map };
      }
      if (parsed && parsed.sounds && typeof parsed.sounds === 'object') {
        gamepadSounds = { ...DEFAULT_GAMEPAD_SOUNDS, ...parsed.sounds };
      }
      if (typeof parsed.stick_drive === 'boolean') {
        gamepadStickDrive = parsed.stick_drive;
      }
      if (typeof parsed.right_stick_r2 === 'boolean') {
        gamepadRightStickR2 = parsed.right_stick_r2;
      }
    } catch (_err) {}
  }

  function saveGamepadMap() {
    try {
      localStorage.setItem(GAMEPAD_MAP_STORAGE_KEY, JSON.stringify({
        map: gamepadMap,
        sounds: gamepadSounds,
        stick_drive: gamepadStickDrive,
        right_stick_r2: gamepadRightStickR2
      }));
    } catch (_err) {}
    sendCommand({ cmd: 'gamepad_map', map: gamepadMap, stick_drive: gamepadStickDrive, right_stick_r2: gamepadRightStickR2 });
  }

  function renderGamepadMapUi() {
    if (elChkGpStick) elChkGpStick.checked = gamepadStickDrive;
    if (elChkGpRStick) elChkGpRStick.checked = gamepadRightStickR2;
    const sndLabel = (val) => {
      if (!val) return '';
      return String(val).replace('custom:', '🎙 ');
    };
    if (elGamepadLegend) {
      const parts = ['RT: Gas', 'LT: Reverse'];
      if (gamepadStickDrive) parts.push('L-Stick/D-Pad: Steer');
      if (gamepadMap.turbo) parts.push(`${formatGpBtnLabel(gamepadMap.turbo)}: Turbo`);
      for (const sId of ['sound_1', 'sound_2', 'sound_3', 'sound_4']) {
        if (gamepadMap[sId] && gamepadSounds[sId]) {
          parts.push(`${formatGpBtnLabel(gamepadMap[sId])}: ${sndLabel(gamepadSounds[sId])}`);
        }
      }
      if (gamepadMap.led_cycle) parts.push(`${formatGpBtnLabel(gamepadMap.led_cycle)}: LED`);
      if (gamepadMap.stop) parts.push(`${formatGpBtnLabel(gamepadMap.stop)}: Stop`);
      if (gamepadMap.speed_down || gamepadMap.speed_up) {
        parts.push(`${formatGpBtnLabel(gamepadMap.speed_down)}/${formatGpBtnLabel(gamepadMap.speed_up)}: Speed`);
      }
      elGamepadLegend.textContent = parts.join(' • ');
    }
    if (!elGpMapGrid) return;
    const soundOpts = (window.RoverBlocks && window.RoverBlocks.getDynamicSoundOptions)
      ? window.RoverBlocks.getDynamicSoundOptions()
      : [['Horn', 'horn'], ['Police Siren', 'siren'], ['Ta-daa!', 'tada'], ['Owl Hoot', 'owl'], ['Mega Fart', 'fart']];

    elGpMapGrid.innerHTML = GAMEPAD_ACTIONS
      .map((act) => {
        const isListening = gpListeningAction === act.id;
        const btnLabel = isListening ? 'Press btn...' : formatGpBtnLabel(gamepadMap[act.id]);
        let soundSelectHtml = '';
        if (act.hasSound) {
          const cur = gamepadSounds[act.id] || '';
          const optsHtml = [
            `<option value=""${cur === '' ? ' selected' : ''}>— No Sound —</option>`,
            ...soundOpts.map(([lbl, val]) => `<option value="${val}"${cur === val ? ' selected' : ''}>${lbl}</option>`)
          ].join('');
          soundSelectHtml = `<select class="gp-sound-select" data-gp-sound="${act.id}" title="Choose sound from library or recordings">${optsHtml}</select>`;
        }
        return `
          <div class="gp-map-row">
            <div class="gp-action-lbl">
              <span>${act.label}</span>
              ${soundSelectHtml}
            </div>
            <div class="gp-bind-controls">
              <button class="gp-bind-btn${isListening ? ' listening' : ''}" data-gp-action="${act.id}" type="button">${btnLabel}</button>
              <button class="gp-clear-btn" data-gp-clear="${act.id}" type="button" title="Unbind">&times;</button>
            </div>
          </div>`;
      })
      .join('');
  }

  // ===== Async Scratch Execution Engine =====
  class StopSignal extends Error {
    constructor() {
      super('Program stopped');
      this.name = 'StopSignal';
    }
  }

  function createRunContext(token) {
    let targetRobot = 'all';
    return {
      get stopped() {
        return token.cancelled;
      },
      checkStop() {
        if (token.cancelled) throw new StopSignal();
      },
      highlight(blockId) {
        if (workspace && !token.cancelled) {
          workspace.highlightBlock(blockId);
        }
      },
      async tick() {
        this.checkStop();
        await new Promise((resolve) => setTimeout(resolve, 28));
        this.checkStop();
      },
      async wait(seconds) {
        const ms = Math.max(0, Number(seconds) * 1000 || 0);
        const end = performance.now() + ms;
        while (performance.now() < end) {
          this.checkStop();
          const slice = Math.min(40, end - performance.now());
          await new Promise((resolve) => setTimeout(resolve, Math.max(5, slice)));
        }
        this.checkStop();
      },
      // Sensor getters (support Cam 1, Cam 2, or Any Cam!)
      seesObject(name, camId = 'cam1') {
        const target = String(name || '').trim().toLowerCase();
        const checkCam = (c) => {
          if (!c || !c.enabled) return false;
          if (!target || target === 'any') {
            return (c.object && c.object.length > 0) || (Array.isArray(c.objects) && c.objects.length > 0);
          }
          if ((c.object || '').toLowerCase() === target) return true;
          return Array.isArray(c.objects) && c.objects.some((item) => String(item).toLowerCase() === target);
        };
        if (String(camId).toLowerCase() === 'any') {
          return checkCam(getCamData('cam1')) || checkCam(getCamData('cam2'));
        }
        return checkCam(getCamData(camId));
      },
      getConfidence(name, camId = 'cam1') {
        const target = String(name || '').trim().toLowerCase();
        const scoreOnCam = (c) => {
          if (!c || !c.enabled || c.paused) return 0;
          if (!target || target === 'any') {
            let best = 0;
            for (const v of Object.values(c.scores || {})) best = Math.max(best, Number(v) || 0);
            for (const v of Object.values(c.custom_scores || {})) best = Math.max(best, Number(v) || 0);
            if (c.top_matches && c.top_matches.length > 0) best = Math.max(best, Number(c.top_matches[0].conf) || 0);
            return best;
          }
          let best = 0;
          for (const [k, v] of Object.entries(c.custom_scores || {})) {
            if (k.toLowerCase() === target) best = Math.max(best, Number(v) || 0);
          }
          for (const [k, v] of Object.entries(c.scores || {})) {
            if (k.toLowerCase() === target) best = Math.max(best, Number(v) || 0);
          }
          for (const m of c.top_matches || []) {
            if (String(m.name || '').toLowerCase() === target) best = Math.max(best, Number(m.conf) || 0);
          }
          return best;
        };
        if (String(camId).toLowerCase() === 'any') {
          return Math.max(scoreOnCam(getCamData('cam1')), scoreOnCam(getCamData('cam2')));
        }
        return scoreOnCam(getCamData(camId));
      },
      seesObjectConf(name, camId = 'cam1', minPct = 20) {
        return this.getConfidence(name, camId) > (Number(minPct) || 0);
      },
      getMainObject(camId = 'cam1') {
        return getCamData(camId).object || '';
      },
      getQrText(camId = 'cam1') {
        return getCamData(camId).qr || '';
      },
      getTargetX(camId = 'cam1') {
        return Number(getCamData(camId).x) || 0;
      },
      getTargetSize(camId = 'cam1') {
        return Number(getCamData(camId).size) || 0;
      },
      isRoverConnected() {
        return telemetry.wsConnected && telemetry.wedo_connected;
      },
      isKeyPressed(keyName) {
        const k = String(keyName || '').trim().toLowerCase();
        if (!k) return false;
        if (k === 'any') return pressedScratchKeys.size > 0;
        return pressedScratchKeys.has(k);
      },
      isGamepadButton(btnName) {
        const b = String(btnName || '').trim().toLowerCase();
        const list = (telemetry.gamepad && Array.isArray(telemetry.gamepad.buttons)) ? telemetry.gamepad.buttons : [];
        return list.includes(b);
      },
      getGamepadAxis(axisName) {
        const ax = String(axisName || 'ly').trim().toLowerCase();
        return Number((telemetry.gamepad && telemetry.gamepad[ax]) || 0);
      },
      // LEGO WeDo 2.0 Hardware Sensors & Center Color Sensor
      getWeDoDistance() {
        const d = telemetry.sensors ? telemetry.sensors.distance : null;
        return d == null ? 10 : Number(d);
      },
      getWeDoTiltDir() {
        return String((telemetry.sensors && telemetry.sensors.tilt_dir) || 'flat');
      },
      getWeDoTiltAngle(axis = 'x') {
        const s = telemetry.sensors || {};
        return String(axis).toLowerCase() === 'y' ? (Number(s.tilt_y) || 0) : (Number(s.tilt_x) || 0);
      },
      isHubButtonPressed() {
        return Boolean(telemetry.sensors && telemetry.sensors.button);
      },
      getDetectedColor(src = 'cam1') {
        const s = String(src || 'cam1').toLowerCase();
        if (s === 'hub' || s === 'port1' || s === 'port2') {
          return String((telemetry.sensors && telemetry.sensors.color) || telemetry.color || '');
        }
        return String(getCamData(s).color || '');
      },
      seesColor(colorName, src = 'cam1') {
        const target = String(colorName || '').trim().toLowerCase();
        if (!target) return false;
        const s = String(src || 'cam1').toLowerCase();
        if (s === 'any') {
          return (
            String(getCamData('cam1').color || '').toLowerCase() === target ||
            String(getCamData('cam2').color || '').toLowerCase() === target ||
            String((telemetry.sensors && telemetry.sensors.color) || '').toLowerCase() === target
          );
        }
        return this.getDetectedColor(s).toLowerCase() === target;
      },
      matchHubPeripheral(periph = 'any_hub', cond = 'any') {
        const sens = telemetry.sensors || {};
        const ports = sens.ports || {};
        let portType = '';
        if (periph === 'port1') portType = String(ports['1'] || '');
        else if (periph === 'port2') portType = String(ports['2'] || '');
        if (cond === 'dist_lt_5') return sens.distance != null && Number(sens.distance) < 5;
        if (cond === 'dist_lt_3') return sens.distance != null && Number(sens.distance) < 3;
        if (cond.startsWith('tilt_')) {
          const td = String(sens.tilt_dir || 'flat').toLowerCase();
          if (cond === 'tilt_any') return td !== 'flat';
          return td === cond.slice(5);
        }
        if (cond.startsWith('color_')) {
          const targetCol = cond.slice(6);
          return String(sens.color || telemetry.color || '').toLowerCase() === targetCol;
        }
        if (cond === 'hub_button') return Boolean(sens.button);
        // "any" activity check tailored to what is attached on the selected port
        if (portType === 'tilt') return String(sens.tilt_dir || 'flat') !== 'flat';
        if (portType === 'distance') return sens.distance != null && Number(sens.distance) < 6;
        if (portType === 'color' || portType === 'color_distance') return Boolean(sens.color);
        return (
          Boolean(sens.button) ||
          (sens.distance != null && Number(sens.distance) < 6) ||
          String(sens.tilt_dir || 'flat') !== 'flat' ||
          Boolean(sens.color)
        );
      },
      // Motor, LED, Hub Buzzer, Sound & Voice actions (supports simultaneous multi-robot routing!)
      setTargetRobot(t) {
        const clean = String(t || 'all').trim().toLowerCase();
        targetRobot = (clean === 'robot1' || clean === 'robot2') ? clean : 'all';
      },
      drive(left, right) {
        sendCommand({ cmd: 'drive', left: clamp(left, -100, 100), right: clamp(right, -100, 100), target: targetRobot });
      },
      runPortMotor(port, power) {
        sendCommand({ cmd: 'motor_port', port: String(port || 'A'), power: clamp(power, -100, 100), target: targetRobot });
      },
      turn(direction, speed) {
        sendCommand({
          cmd: 'turn',
          direction: String(direction || 'forward').toLowerCase(),
          speed: clamp(speed, 0, 100),
          target: targetRobot
        });
      },
      stopMotors() {
        sendCommand({ cmd: 'stop', target: targetRobot });
      },
      setLed(color) {
        sendCommand({ cmd: 'led', color: String(color || 'green').toLowerCase(), target: targetRobot });
      },
      playHubBuzzer(freqHz, seconds) {
        const durMs = Math.max(40, Math.min(5000, Math.round((Number(seconds) || 0.3) * 1000)));
        sendCommand({ cmd: 'buzzer', freq: Math.round(Number(freqHz) || 440), duration_ms: durMs, target: targetRobot });
      },
      playSound(sound) {
        playSynthSound(sound);
      },
      setVoice(voice) {
        currentVoice = String(voice || 'default').toLowerCase();
      },
      say(text, voiceOverride) {
        speakText(text, voiceOverride);
      },
      async takePhoto(camId = 'cam1', label = 'caught_mess') {
        await captureEvidencePhoto(camId, label, false);
      }
    };
  }

  function stopProgram(emergency = false) {
    if (activeRunToken) {
      activeRunToken.cancelled = true;
      activeRunToken = null;
    }
    for (const pt of parallelRunTokens) {
      pt.cancelled = true;
    }
    parallelRunTokens.clear();
    if (workspace) {
      workspace.highlightBlock(null);
    }
    stopActiveVoicePlayback();
    if ('speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_err) {}
    }
    elBtnRun.classList.remove('is-running');
    activeProgramKeys = new Set();
    sendCommand({ cmd: 'gamepad_drive', enabled: true });
    sendCommand({ cmd: 'stop' });
    if (emergency) {
      sendCommand({ cmd: 'led', color: 'red' });
      setBanner('EMERGENCY STOP — motors halted.', 'stopped');
    } else {
      setBanner('Stopped — motors halted.', '');
    }
  }

  /**
   * Immediately launch any Scratch workflow stacks starting with `when gamepad [btn] pressed`
   * in PARALLEL — even while another workflow is already running or without clicking Play!
   */
  function launchParallelGamepadWorkflows(evBtn) {
    if (!workspace) return false;
    const btnNorm = String(evBtn || '').trim().toLowerCase();
    const hats = workspace
      .getTopBlocks(true)
      .filter((b) => b.type === 'rover_when_gamepad_btn' && String(b.getFieldValue('BTN') || '').trim().toLowerCase() === btnNorm);
    if (hats.length === 0) return false;

    getAudioCtx();
    const jsGen = Blockly.JavaScript;
    jsGen.init(workspace);
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

    let started = 0;
    for (const hat of hats) {
      const code = jsGen.blockToCode(hat);
      const body = Array.isArray(code) ? code[0] : code;
      if (!body || !body.trim()) continue;

      const token = { cancelled: false };
      parallelRunTokens.add(token);
      const ctx = createRunContext(token);
      const fullSrc = jsGen.finish(body);
      started += 1;

      (async () => {
        try {
          const fn = new AsyncFunction('ctx', fullSrc);
          await fn(ctx);
        } catch (err) {
          if (!(err && err.name === 'StopSignal')) {
            setBanner(`Parallel workflow error: ${err.message || err}`, 'stopped');
          }
        } finally {
          parallelRunTokens.delete(token);
          if (!activeRunToken && parallelRunTokens.size === 0) {
            elBtnRun.classList.remove('is-running');
          }
        }
      })();
    }

    if (started > 0) {
      elBtnRun.classList.add('is-running');
      setBanner(`Gamepad [${formatGpBtnLabel(btnNorm)}] launched ${started} parallel workflow(s)!`, 'running');
      return true;
    }
    return false;
  }

  async function runProgram() {
    getAudioCtx();
    if (activeRunToken) {
      activeRunToken.cancelled = true;
    }

    const topBlocks = workspace.getTopBlocks(true);
    const HAT_TYPES = new Set([
      'rover_when_play',
      'rover_when_key',
      'rover_when_gamepad_btn',
      'rover_when_see_object',
      'rover_when_object_conf',
      'rover_when_color',
      'rover_when_hub_peripheral',
      'rover_when_qr',
      'rover_when_distance_lt',
      'rover_when_tilt',
      'rover_when_hub_button'
    ]);
    let entryBlocks = topBlocks.filter((b) => HAT_TYPES.has(b.type));
    if (entryBlocks.length === 0) {
      entryBlocks = topBlocks.filter((b) => !b.outputConnection);
    }

    // Track keys/gamepad axes used by Scratch blocks so manual controls don't clash
    activeProgramKeys = new Set();
    let usesGamepadAxis = false;
    workspace.getAllBlocks(false).forEach((b) => {
      if (b.type === 'rover_when_key' || b.type === 'rover_key_pressed') {
        const k = String(b.getFieldValue('KEY') || '').trim().toLowerCase();
        if (k) activeProgramKeys.add(k);
      } else if (b.type === 'rover_gamepad_axis') {
        usesGamepadAxis = true;
      }
    });
    sendCommand({ cmd: 'gamepad_drive', enabled: !usesGamepadAxis });

    if (entryBlocks.length === 0) {
      setBanner('Workspace is empty — drag some blocks or load a Lesson first!', 'stopped');
      return;
    }

    const jsGen = Blockly.JavaScript;
    jsGen.init(workspace);

    const scripts = [];
    for (const startBlock of entryBlocks) {
      const code = jsGen.blockToCode(startBlock);
      const body = Array.isArray(code) ? code[0] : code;
      if (!body || !body.trim()) continue;

      if (startBlock.type === 'rover_when_key') {
        const targetKey = JSON.stringify(String(startBlock.getFieldValue('KEY') || 'space').trim().toLowerCase());
        const wrapped = `
          let _wasKey = false;
          while (!ctx.stopped) {
            const _nowKey = ctx.isKeyPressed(${targetKey});
            if (_nowKey && !_wasKey) {
              _wasKey = true;
              ${body}
            } else if (!_nowKey) {
              _wasKey = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_gamepad_btn') {
        // Handled immediately & in parallel by launchParallelGamepadWorkflows() on live button edges
        continue;
      } else if (startBlock.type === 'rover_when_distance_lt') {
        const thresh = Number(startBlock.getFieldValue('DIST') || 5);
        const wrapped = `
          let _wasClose = false;
          while (!ctx.stopped) {
            const _nowClose = ctx.getWeDoDistance() < ${thresh};
            if (_nowClose && !_wasClose) {
              _wasClose = true;
              ${body}
            } else if (!_nowClose) {
              _wasClose = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_tilt') {
        const tdir = JSON.stringify(String(startBlock.getFieldValue('DIR') || 'any').toLowerCase());
        const expr = tdir === '"any"' ? `(ctx.getWeDoTiltDir() !== 'flat')` : `(ctx.getWeDoTiltDir() === ${tdir})`;
        const wrapped = `
          let _wasTilt = false;
          while (!ctx.stopped) {
            const _nowTilt = ${expr};
            if (_nowTilt && !_wasTilt) {
              _wasTilt = true;
              ${body}
            } else if (!_nowTilt) {
              _wasTilt = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_color') {
        const col = JSON.stringify(String(startBlock.getFieldValue('COLOR') || 'red').toLowerCase());
        const src = JSON.stringify(String(startBlock.getFieldValue('SRC') || 'cam1').toLowerCase());
        const wrapped = `
          let _wasCol = false;
          while (!ctx.stopped) {
            const _nowCol = ctx.seesColor(${col}, ${src});
            if (_nowCol && !_wasCol) {
              _wasCol = true;
              ${body}
            } else if (!_nowCol) {
              _wasCol = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_hub_peripheral') {
        const periph = JSON.stringify(String(startBlock.getFieldValue('PERIPH') || 'any_hub').toLowerCase());
        const cond = JSON.stringify(String(startBlock.getFieldValue('COND') || 'any').toLowerCase());
        const wrapped = `
          let _wasPeriph = false;
          while (!ctx.stopped) {
            const _nowPeriph = ctx.matchHubPeripheral(${periph}, ${cond});
            if (_nowPeriph && !_wasPeriph) {
              _wasPeriph = true;
              ${body}
            } else if (!_nowPeriph) {
              _wasPeriph = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_hub_button') {
        const wrapped = `
          let _wasHBtn = false;
          while (!ctx.stopped) {
            const _nowHBtn = ctx.isHubButtonPressed();
            if (_nowHBtn && !_wasHBtn) {
              _wasHBtn = true;
              ${body}
            } else if (!_nowHBtn) {
              _wasHBtn = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_see_object') {
        const targetObj = JSON.stringify(startBlock.getFieldValue('OBJECT') || 'any');
        const targetCam = JSON.stringify(startBlock.getFieldValue('CAM') || 'cam1');
        const wrapped = `
          let _wasSeen = false;
          while (!ctx.stopped) {
            const _nowSeen = ctx.seesObject(${targetObj}, ${targetCam});
            if (_nowSeen && !_wasSeen) {
              _wasSeen = true;
              ${body}
            } else if (!_nowSeen) {
              _wasSeen = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_object_conf') {
        const targetObj = JSON.stringify(startBlock.getFieldValue('OBJECT') || 'any');
        const targetCam = JSON.stringify(startBlock.getFieldValue('CAM') || 'cam1');
        const minPct = Number(startBlock.getFieldValue('PCT') || 20);
        const resetPct = Math.max(0, minPct - 3);
        const wrapped = `
          let _wasConf = false;
          while (!ctx.stopped) {
            const _curConf = ctx.getConfidence(${targetObj}, ${targetCam});
            if (_curConf > ${minPct} && !_wasConf) {
              _wasConf = true;
              ${body}
            } else if (_curConf <= ${resetPct}) {
              _wasConf = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else if (startBlock.type === 'rover_when_qr') {
        const targetQr = JSON.stringify(String(startBlock.getFieldValue('QR') || '').trim().toUpperCase());
        const targetCam = String(startBlock.getFieldValue('CAM') || 'cam1').toLowerCase();
        const qrExpr =
          targetCam === 'any'
            ? `(ctx.getQrText('cam1').trim().toUpperCase() === ${targetQr} || ctx.getQrText('cam2').trim().toUpperCase() === ${targetQr})`
            : `(ctx.getQrText(${JSON.stringify(targetCam)}).trim().toUpperCase() === ${targetQr})`;
        const wrapped = `
          let _wasQr = false;
          while (!ctx.stopped) {
            const _nowQr = ${qrExpr};
            if (_nowQr && !_wasQr) {
              _wasQr = true;
              ${body}
            } else if (!_nowQr) {
              _wasQr = false;
            }
            await ctx.tick();
          }`;
        scripts.push(jsGen.finish(wrapped));
      } else {
        scripts.push(jsGen.finish(body));
      }
    }

    if (scripts.length === 0) {
      setBanner('Attach action blocks under "when ▶ RUN clicked" to start your rover!', 'stopped');
      return;
    }

    const token = { cancelled: false };
    activeRunToken = token;
    const ctx = createRunContext(token);

    elBtnRun.classList.add('is-running');
    setBanner('Running rover program... Press STOP or SPACEBAR anytime to halt.', 'running');

    try {
      const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
      const runners = scripts.map((src) => {
        const fn = new AsyncFunction('ctx', src);
        return fn(ctx);
      });
      await Promise.all(runners);

      if (!token.cancelled) {
        sendCommand({ cmd: 'stop' });
        workspace.highlightBlock(null);
        elBtnRun.classList.remove('is-running');
        activeRunToken = null;
        setBanner('Program finished cleanly!', '');
      }
    } catch (err) {
      if (err && err.name === 'StopSignal') return;
      console.error('Rover program error:', err);
      sendCommand({ cmd: 'stop' });
      workspace.highlightBlock(null);
      elBtnRun.classList.remove('is-running');
      activeRunToken = null;
      setBanner(`Program error: ${err.message || err}`, 'stopped');
    }
  }

  // ===== Save / Load / Disk Auto-Backup (projects/autosave.json) =====
  let autosaveDiskTimer = null;

  function scheduleDiskAutosave(stateObj) {
    if (autosaveDiskTimer !== null) clearTimeout(autosaveDiskTimer);
    autosaveDiskTimer = setTimeout(async () => {
      autosaveDiskTimer = null;
      try {
        await fetch('/api/projects/autosave', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ workspace: stateObj })
        });
      } catch (_err) {}
    }, 900);
  }

  function saveToLocalStorage() {
    if (!workspace) return;
    try {
      const state = Blockly.serialization.workspaces.save(workspace);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      scheduleDiskAutosave(state);
    } catch (_err) {}
  }

  function loadWorkspaceState(stateObj, label) {
    stopProgram(false);
    workspace.clear();
    Blockly.serialization.workspaces.load(stateObj, workspace);
    workspace.scrollCenter();
    saveToLocalStorage();
    updateLiveCodePreview();
    if (label) {
      setBanner(`Loaded: ${label} — press the yellow ▶ Play button to launch!`, '');
    }
  }

  function loadStarterMission(key) {
    const mission = window.RoverMissions && window.RoverMissions[key];
    if (!mission) return;
    const title = elMissionSelect.options[elMissionSelect.selectedIndex]?.text || key;
    loadWorkspaceState(mission, title);
  }

  function downloadWorkspaceJson() {
    const state = Blockly.serialization.workspaces.save(workspace);
    const blob = new Blob([JSON.stringify(state, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'my_ai_rover_program.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setBanner('Saved program to my_ai_rover_program.json', '');
  }

  // ===== Quick Manual Test Pad & X-Ray Slider =====
  function setupControls() {
    elPadSpeed.addEventListener('input', () => {
      elPadSpeedVal.textContent = `${elPadSpeed.value}%`;
      sendCommand({ cmd: 'gamepad_speed', speed: clamp(elPadSpeed.value, 25, 100) });
    });

    elXrayConf.addEventListener('input', () => {
      elXrayConfVal.textContent = `${elXrayConf.value}%`;
    });

    elXrayConf.addEventListener('change', async () => {
      const conf = Number(elXrayConf.value) / 100.0;
      // Map slider smoothly to both YOLO conf_threshold and Custom AI cosine threshold
      const customSim = Math.max(0.45, Math.min(0.85, 0.42 + conf * 0.5));
      try {
        await fetch('/api/vision/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ conf_threshold: conf, custom_threshold: customSim })
        });
      } catch (_err) {}
    });

    // ===== Customizable Keyboard Controls (WASD / Arrows / 8462 / ANY key) =====
    function loadKeybinds() {
      try {
        const raw = localStorage.getItem(KEYBINDS_STORAGE_KEY);
        if (!raw) return;
        const parsed = JSON.parse(raw);
        for (const dir of ['forward', 'backward', 'left', 'right', 'stop']) {
          if (parsed && parsed[dir] && Array.isArray(parsed[dir].codes) && parsed[dir].label) {
            keybinds[dir] = {
              codes: parsed[dir].codes.map(String),
              label: String(parsed[dir].label).slice(0, 6)
            };
          }
        }
      } catch (_err) {}
    }

    function saveKeybinds() {
      try {
        localStorage.setItem(KEYBINDS_STORAGE_KEY, JSON.stringify(keybinds));
      } catch (_err) {}
    }

    function formatKeyLabel(ev) {
      const code = ev.code || '';
      if (code === 'Space') return 'SPACE';
      if (code === 'ArrowUp') return '↑';
      if (code === 'ArrowDown') return '↓';
      if (code === 'ArrowLeft') return '←';
      if (code === 'ArrowRight') return '→';
      if (/^Key[A-Z]$/.test(code)) return code.slice(3);
      if (/^Digit[0-9]$/.test(code)) return code.slice(5);
      if (/^Numpad[0-9]$/.test(code)) return 'N' + code.slice(6);
      if (code === 'Enter' || code === 'NumpadEnter') return 'ENT';
      if (code === 'ShiftLeft' || code === 'ShiftRight') return 'SHFT';
      if (code === 'ControlLeft' || code === 'ControlRight') return 'CTRL';
      if (code === 'Tab') return 'TAB';
      if (code === 'Backspace') return 'BKSP';
      return String(ev.key || code).toUpperCase().slice(0, 5);
    }

    function normalizeScratchKey(ev) {
      const code = ev.code || '';
      if (code === 'Space') return 'space';
      if (code === 'ArrowUp') return 'arrowup';
      if (code === 'ArrowDown') return 'arrowdown';
      if (code === 'ArrowLeft') return 'arrowleft';
      if (code === 'ArrowRight') return 'arrowright';
      if (/^Key[A-Z]$/.test(code)) return code.slice(3).toLowerCase();
      if (/^Digit[0-9]$/.test(code)) return code.slice(5);
      if (/^Numpad[0-9]$/.test(code)) return code.slice(6);
      return String(ev.key || '').toLowerCase();
    }

    function renderKeycaps() {
      document.querySelectorAll('.pad-btn').forEach((btn) => {
        const dir = btn.getAttribute('data-dir');
        const kbd = btn.querySelector('.pad-key');
        const isListening = listeningDir === dir;
        btn.classList.toggle('listening', isListening);
        if (kbd) {
          kbd.textContent = isListening ? 'Press...' : (keybinds[dir]?.label || '—');
        }
      });
      elDrivePad.classList.toggle('editing-keys', keyEditMode);
      elBtnEditKeys.classList.toggle('active', keyEditMode);
      elBtnEditKeys.textContent = keyEditMode ? '✓ Done' : '⌨ Keys';
      elKeyPresetsBar.hidden = !keyEditMode;

      if (listeningDir) {
        const niceDir = listeningDir.toUpperCase();
        elKeyHint.textContent = `Press ANY key on your keyboard for ${niceDir} (Esc to cancel)...`;
        elKeyHint.classList.add('listening');
      } else if (keyEditMode) {
        elKeyHint.textContent = 'Click any button above, then press a key — or pick a preset below!';
        elKeyHint.classList.remove('listening');
      } else {
        elKeyHint.textContent = 'Drive with keyboard anytime • right-click or double-click a button to rebind.';
        elKeyHint.classList.remove('listening');
      }
    }

    function startListeningForKey(dir) {
      heldDriveDirs.length = 0;
      sendCommand({ cmd: 'stop' });
      document.querySelectorAll('.pad-btn.pressed').forEach((b) => b.classList.remove('pressed'));
      listeningDir = dir;
      renderKeycaps();
    }

    function stopListeningForKey() {
      if (!listeningDir) return;
      listeningDir = null;
      renderKeycaps();
    }

    function isAnyModalOpen() {
      return (
        !elTeachModal.hidden ||
        !elHwModal.hidden ||
        !elSoundModal.hidden ||
        !elCamModal.hidden ||
        (elPhotosModal && !elPhotosModal.hidden) ||
        (elGpModal && !elGpModal.hidden)
      );
    }

    function isTypingTarget(target) {
      if (!target) return false;
      const tag = (target.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
      if (target.isContentEditable) return true;
      if (target.classList && target.classList.contains('blocklyHtmlInput')) return true;
      return false;
    }

    function findBoundDir(code) {
      for (const dir of ['stop', 'forward', 'backward', 'left', 'right']) {
        if (keybinds[dir] && keybinds[dir].codes.includes(code)) {
          return dir;
        }
      }
      return null;
    }

    function updateKeyboardDriveMotors() {
      document.querySelectorAll('.pad-btn').forEach((b) => {
        const d = b.getAttribute('data-dir');
        if (d !== 'stop') {
          b.classList.toggle('pressed', heldDriveDirs.includes(d));
        }
      });
      if (heldDriveDirs.length === 0) {
        sendCommand({ cmd: 'stop', target: manualRobotTarget });
        return;
      }
      const activeDir = heldDriveDirs[heldDriveDirs.length - 1];
      const spd = clamp(elPadSpeed.value, 20, 100);
      sendCommand({ cmd: 'turn', direction: activeDir, speed: spd, target: manualRobotTarget });
    }

    loadKeybinds();
    renderKeycaps();

    elBtnEditKeys.addEventListener('click', () => {
      keyEditMode = !keyEditMode;
      if (!keyEditMode) listeningDir = null;
      renderKeycaps();
    });

    elKeyPresetsBar.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-key-preset]');
      if (!btn) return;
      const presetName = btn.getAttribute('data-key-preset');
      keybinds = clonePreset(presetName);
      listeningDir = null;
      saveKeybinds();
      renderKeycaps();
      playSynthSound('beep');
      setBanner(`Keyboard preset applied: ${btn.textContent}`, '');
    });

    document.querySelectorAll('.pad-btn').forEach((btn) => {
      const dir = btn.getAttribute('data-dir');
      const startDrive = (e) => {
        // Ignore right-click (reserved for instant key rebind)
        if (e.button === 2) return;
        e.preventDefault();
        if (keyEditMode) {
          startListeningForKey(dir);
          return;
        }
        btn.classList.add('pressed');
        if (dir === 'stop') {
          stopProgram(true);
          return;
        }
        if (activeRunToken) stopProgram(false);
        const spd = clamp(elPadSpeed.value, 20, 100);
        sendCommand({ cmd: 'turn', direction: dir, speed: spd, target: manualRobotTarget });
      };
      const endDrive = (e) => {
        if (!btn.classList.contains('pressed')) return;
        e.preventDefault();
        btn.classList.remove('pressed');
        if (dir !== 'stop') sendCommand({ cmd: 'stop', target: manualRobotTarget });
      };
      btn.addEventListener('pointerdown', startDrive);
      btn.addEventListener('pointerup', endDrive);
      btn.addEventListener('pointerleave', endDrive);
      btn.addEventListener('pointercancel', endDrive);

      // Instant rebind shortcuts: Right-Click OR Double-Click on any pad button!
      btn.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        startListeningForKey(dir);
      });
      btn.addEventListener('dblclick', (e) => {
        e.preventDefault();
        startListeningForKey(dir);
      });
    });

    window.addEventListener('keydown', (ev) => {
      // 1. Key-capture mode: assign ANY pressed key to listeningDir
      if (listeningDir) {
        ev.preventDefault();
        ev.stopPropagation();
        if (ev.code === 'Escape') {
          stopListeningForKey();
          return;
        }
        const newCode = ev.code;
        const newLabel = formatKeyLabel(ev);
        // Remove this key from any other direction so there's never a conflict
        for (const d of ['forward', 'backward', 'left', 'right', 'stop']) {
          if (d !== listeningDir && keybinds[d]) {
            keybinds[d].codes = keybinds[d].codes.filter((c) => c !== newCode);
            if (keybinds[d].codes.length === 0) keybinds[d].label = '—';
          }
        }
        keybinds[listeningDir] = { codes: [newCode], label: newLabel };
        const assignedDir = listeningDir.toUpperCase();
        listeningDir = null;
        saveKeybinds();
        renderKeycaps();
        playSynthSound('beep');
        setBanner(`Assigned [${newLabel}] to ${assignedDir}!`, '');
        return;
      }

      if (ev.code === 'Escape') {
        if (gpListeningAction) {
          gpListeningAction = null;
          renderGamepadMapUi();
          elGpMapStatus.textContent = 'Cancelled.';
        } else if (elVideoFsOverlay && !elVideoFsOverlay.hidden) {
          exitVideoFullscreen();
        } else if (elGpModal && !elGpModal.hidden) {
          elGpModal.hidden = true;
        } else if (!elTeachModal.hidden) closeTeachModal();
        else if (!elHwModal.hidden) elHwModal.hidden = true;
        else if (!elSoundModal.hidden) elSoundModal.hidden = true;
        else if (elPhotosModal && !elPhotosModal.hidden) elPhotosModal.hidden = true;
        else if (!elCamModal.hidden) elCamModal.hidden = true;
        else if (keyEditMode) { keyEditMode = false; renderKeycaps(); }
        return;
      }

      if (isTypingTarget(ev.target) || isAnyModalOpen()) return;

      const normKey = normalizeScratchKey(ev);
      if (normKey) pressedScratchKeys.add(normKey);

      // If a Scratch program is running and explicitly listens for this key, let Scratch handle it
      if (activeRunToken && (activeProgramKeys.has(normKey) || activeProgramKeys.has('any'))) {
        if (ev.code === 'Space' || ev.code.startsWith('Arrow')) ev.preventDefault();
        return;
      }

      const dir = findBoundDir(ev.code);
      if (!dir) return;
      ev.preventDefault();
      if (ev.repeat) return;

      if (dir === 'stop') {
        heldDriveDirs.length = 0;
        const stopBtn = document.querySelector('.pad-btn[data-dir="stop"]');
        if (stopBtn) {
          stopBtn.classList.add('pressed');
          setTimeout(() => stopBtn.classList.remove('pressed'), 160);
        }
        stopProgram(true);
        return;
      }

      if (activeRunToken) stopProgram(false);
      if (!heldDriveDirs.includes(dir)) {
        heldDriveDirs.push(dir);
      }
      updateKeyboardDriveMotors();
    }, true);

    window.addEventListener('keyup', (ev) => {
      const normKey = normalizeScratchKey(ev);
      if (normKey) pressedScratchKeys.delete(normKey);

      const dir = findBoundDir(ev.code);
      if (!dir || dir === 'stop') return;
      const idx = heldDriveDirs.indexOf(dir);
      if (idx !== -1) {
        heldDriveDirs.splice(idx, 1);
        updateKeyboardDriveMotors();
      }
    });

    window.addEventListener('blur', () => {
      pressedScratchKeys.clear();
      if (heldDriveDirs.length > 0) {
        heldDriveDirs.length = 0;
        updateKeyboardDriveMotors();
      }
    });

    // Teach AI modal interactions
    elBtnTeachAi.addEventListener('click', openTeachModal);
    elBtnCloseTeach.addEventListener('click', closeTeachModal);
    elTeachModal.addEventListener('click', (e) => {
      if (e.target === elTeachModal) closeTeachModal();
    });

    // Hardware selector modal interactions
    elPillWedo.addEventListener('click', openHwModal);
    if (elPillLegoHeart) elPillLegoHeart.addEventListener('click', openHwModal);
    elBtnCloseHw.addEventListener('click', () => { elHwModal.hidden = true; });
    elHwModal.addEventListener('click', (e) => {
      if (e.target === elHwModal) elHwModal.hidden = true;
    });

    // Evidence Photos Gallery modal
    if (elBtnPhotos) {
      elBtnPhotos.addEventListener('click', () => {
        elPhotosModal.hidden = false;
        refreshPhotosGallery();
      });
    }
    if (elBtnClosePhotos) {
      elBtnClosePhotos.addEventListener('click', () => { elPhotosModal.hidden = true; });
    }
    if (elPhotosModal) {
      elPhotosModal.addEventListener('click', (e) => {
        if (e.target === elPhotosModal) elPhotosModal.hidden = true;
      });
    }
    if (elBtnSnapNow1) {
      elBtnSnapNow1.addEventListener('click', async () => {
        const res = await captureEvidencePhoto('cam1', 'manual', true);
        if (elPhotosStatus) {
          elPhotosStatus.textContent = res.ok ? `Saved ${res.filename}!` : (res.error || 'Camera not connected.');
        }
      });
    }
    if (elBtnRefreshPhotos) {
      elBtnRefreshPhotos.addEventListener('click', refreshPhotosGallery);
    }
    if (elPhotosGrid) {
      elPhotosGrid.addEventListener('click', async (e) => {
        const delBtn = e.target.closest('[data-del-photo]');
        if (!delBtn) return;
        const fname = delBtn.getAttribute('data-del-photo');
        await fetch('/api/photos/delete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ filename: fname })
        });
        await refreshPhotosGallery();
      });
    }

    // Sound Studio modal interactions
    elBtnSounds.addEventListener('click', () => {
      elSoundModal.hidden = false;
      refreshCustomSounds();
    });
    elBtnCloseSound.addEventListener('click', () => {
      if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
      elSoundModal.hidden = true;
    });
    elSoundModal.addEventListener('click', (e) => {
      if (e.target === elSoundModal) {
        if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
        elSoundModal.hidden = true;
      }
    });
    elBtnRecToggle.addEventListener('click', toggleMicRecording);
    elBtnUploadSound.addEventListener('click', () => elUploadSoundInput.click());
    elUploadSoundInput.addEventListener('change', async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const baseName = elInputSoundName.value.trim() || f.name.replace(/\.[^.]+$/, '');
      const dataUrl = await fileToDataUrl(f);
      await saveSoundDataUrl(baseName, dataUrl, f.name);
      elInputSoundName.value = '';
      elUploadSoundInput.value = '';
    });
    elSoundModal.addEventListener('click', async (e) => {
      const fxBtn = e.target.closest('[data-fx]');
      if (fxBtn) {
        playSynthSound(fxBtn.getAttribute('data-fx'));
        if (elSoundStatus) elSoundStatus.textContent = `Playing effect: ${fxBtn.textContent.trim()}`;
        return;
      }
      const vBtn = e.target.closest('[data-voice]');
      if (vBtn) {
        lastSpeakAt = 0;
        const label = vBtn.textContent.trim();
        if (elSoundStatus) elSoundStatus.textContent = `🗣️ Speaking as ${label}...`;
        speakText(vBtn.getAttribute('data-sample'), vBtn.getAttribute('data-voice'));
        return;
      }
      const playCustom = e.target.closest('[data-play-custom]');
      if (playCustom) {
        playSynthSound(`custom:${playCustom.getAttribute('data-play-custom')}`);
        return;
      }
      const delCustom = e.target.closest('[data-del-custom]');
      if (delCustom) {
        const name = delCustom.getAttribute('data-del-custom');
        await fetch('/api/sounds/delete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name })
        });
        await refreshCustomSounds();
        elSoundStatus.textContent = `Deleted "${name}".`;
      }
    });
    // Sound Output Route + Walkie-Talkie live PC Mic -> Huawei Phone Speaker
    if (elSelAudioRoute) {
      elSelAudioRoute.addEventListener('change', () => {
        audioRoute = elSelAudioRoute.value;
        try { localStorage.setItem(AUDIO_ROUTE_STORAGE_KEY, audioRoute); } catch (_err) {}
        if (elWalkieStatus) {
          elWalkieStatus.textContent =
            audioRoute === 'phone'
              ? 'Sounds & speech now play ONLY on the Huawei Phone Speaker!'
              : audioRoute === 'both'
                ? 'Sounds & speech play on BOTH PC + Phone Speaker!'
                : 'Sounds & speech play on PC Speakers.';
        }
      });
    }

    async function stopWalkieTalkie() {
      if (!walkieActive) return;
      walkieActive = false;
      if (elBtnWalkieTalk) {
        elBtnWalkieTalk.classList.remove('talking');
        elBtnWalkieTalk.innerHTML = `${uiIcon('mic')} Hold to Talk (Live)`;
      }
      if (walkieProc) {
        try { walkieProc.disconnect(); } catch (_err) {}
        walkieProc = null;
      }
      if (walkieStream) {
        walkieStream.getTracks().forEach((t) => t.stop());
        walkieStream = null;
      }
      if (walkieCtx) {
        try { await walkieCtx.close(); } catch (_err) {}
        walkieCtx = null;
      }
      sendCommand({ cmd: 'speaker_relay', payload: { type: 'speaker_stop' } });
      if (elWalkieStatus) elWalkieStatus.textContent = 'Walkie-Talkie stopped.';
    }

    async function startWalkieTalkie() {
      if (walkieActive) return;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        if (elWalkieStatus) elWalkieStatus.textContent = 'Microphone access unavailable in this browser.';
        return;
      }
      try {
        walkieStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const Ctx = window.AudioContext || window.webkitAudioContext;
        walkieCtx = new Ctx({ sampleRate: 16000 });
        if (walkieCtx.state === 'suspended') await walkieCtx.resume();
        const src = walkieCtx.createMediaStreamSource(walkieStream);
        walkieProc = walkieCtx.createScriptProcessor(2048, 1, 1);
        walkieActive = true;
        if (elBtnWalkieTalk) {
          elBtnWalkieTalk.classList.add('talking');
          elBtnWalkieTalk.innerHTML = `${uiIcon('rec')} LIVE ON AIR (Click Stop)`;
        }
        if (elWalkieStatus) elWalkieStatus.textContent = 'Streaming your live voice to Huawei Phone Speaker...';

        const actualRate = walkieCtx.sampleRate || 16000;
        walkieProc.onaudioprocess = (ev) => {
          if (!walkieActive) return;
          const inp = ev.inputBuffer.getChannelData(0);
          // Downsample cleanly to ~16kHz if browser forced 44.1/48kHz
          const step = actualRate > 20000 ? Math.max(1, Math.round(actualRate / 16000)) : 1;
          const outLen = Math.floor(inp.length / step);
          const pcm = new Int16Array(outLen);
          for (let i = 0; i < outLen; i++) {
            const s = Math.max(-1, Math.min(1, inp[i * step]));
            pcm[i] = s < 0 ? s * 32768 : s * 32767;
          }
          const bytes = new Uint8Array(pcm.buffer);
          let bin = '';
          for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
          sendCommand({
            cmd: 'speaker_relay',
            payload: { type: 'voice_stream', sample_rate: Math.round(actualRate / step), pcm16_b64: btoa(bin) }
          });
        };
        src.connect(walkieProc);
        walkieProc.connect(walkieCtx.destination);
      } catch (err) {
        if (elWalkieStatus) elWalkieStatus.textContent = `Mic error: ${err.message || err}`;
        await stopWalkieTalkie();
      }
    }

    if (elBtnWalkieTalk) {
      elBtnWalkieTalk.addEventListener('click', () => {
        if (walkieActive) stopWalkieTalkie();
        else startWalkieTalkie();
      });
    }

    elHwDriverGrid.addEventListener('click', (e) => {
      const card = e.target.closest('.hw-card');
      if (!card) return;
      const drv = card.getAttribute('data-driver');
      if (drv) switchHardwareDriver(drv);
    });
    document.querySelectorAll('input[name="hw-mode"]').forEach((radio) => {
      radio.addEventListener('change', () => {
        const slotObj = (telemetry.hardware_slots && telemetry.hardware_slots[activeHwSlot]) || {};
        switchHardwareDriver(slotObj.selected_driver || 'auto');
      });
    });

    // Live Motor Rotation Flips & A<->B Port Swap (saved to config.yaml!)
    const pushMotorOrient = async () => {
      try {
        const resp = await fetch('/api/hardware/motor_config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            slot: activeHwSlot,
            invert_left: elChkHwInvL ? elChkHwInvL.checked : false,
            invert_right: elChkHwInvR ? elChkHwInvR.checked : true,
            swap_ports: elChkHwSwap ? elChkHwSwap.checked : false
          })
        });
        const res = await resp.json();
        if (resp.ok && res.slots) {
          telemetry.hardware_slots = res.slots;
          playSynthSound('beep');
          elHwStatus.textContent = `${activeHwSlot.toUpperCase()} motor orientation updated & saved!`;
        }
      } catch (_err) {}
    };
    [elChkHwInvL, elChkHwInvR, elChkHwSwap].forEach((chk) => {
      if (chk) chk.addEventListener('change', pushMotorOrient);
    });

    if (elBtnRediscoverPorts) {
      elBtnRediscoverPorts.addEventListener('click', async () => {
        elBtnRediscoverPorts.disabled = true;
        try {
          const resp = await fetch('/api/hardware/rediscover_ports', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: '{}'
          });
          const res = await resp.json();
          if (resp.ok && res.sensors) {
            telemetry.sensors = { ...telemetry.sensors, ...res.sensors };
            lastHubPortsKey = '';
            renderHubPortsStrip(telemetry.sensors);
            playSynthSound('beep');
            setBanner('Re-scanned LEGO WeDo hub ports (P1 / P2)!', '');
          }
        } catch (_err) {}
        elBtnRediscoverPorts.disabled = false;
      });
    }

    // Multi-Robot Slot tabs + Live BLE/USB Scanner
    [elTabSlot1, elTabSlot2].forEach((tab) => {
      if (!tab) return;
      tab.addEventListener('click', () => {
        activeHwSlot = tab.getAttribute('data-hw-slot') || 'robot1';
        syncHwSlotForm();
      });
    });
    if (elBtnHwScan) {
      elBtnHwScan.addEventListener('click', scanNearbyHardware);
    }
    if (elHwScanResults) {
      elHwScanResults.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-scan-addr]');
        if (!btn) return;
        const addr = btn.getAttribute('data-scan-addr') || '';
        const drv = btn.getAttribute('data-scan-driver') || 'ble_uart';
        const transport = btn.getAttribute('data-scan-transport') || 'ble';
        const targetSlot = btn.getAttribute('data-scan-slot');
        if (targetSlot === 'robot1' || targetSlot === 'robot2') {
          activeHwSlot = targetSlot;
        }
        if (elInputHwAddr) elInputHwAddr.value = addr;
        if (transport === 'usb') {
          switchHardwareDriver(drv, '', addr);
        } else {
          switchHardwareDriver(drv, addr, 'auto');
        }
      });
    }
    if (elPadRobotTarget) {
      elPadRobotTarget.addEventListener('click', (e) => {
        const tab = e.target.closest('[data-robot-target]');
        if (!tab) return;
        manualRobotTarget = tab.getAttribute('data-robot-target') || 'all';
        elPadRobotTarget.querySelectorAll('.cam-tab').forEach((b) => {
          b.classList.toggle('active', b.getAttribute('data-robot-target') === manualRobotTarget);
        });
        sendCommand({ cmd: 'gamepad_target', target: manualRobotTarget });
      });
    }

    // ===== Gamepad Button Remapper Modal Wiring =====
    loadGamepadMap();
    renderGamepadMapUi();
    const openGpModal = () => {
      gpListeningAction = null;
      renderGamepadMapUi();
      elGpModal.hidden = false;
      updateDashboard();
    };
    if (elBtnGpMap) elBtnGpMap.addEventListener('click', openGpModal);
    if (elBtnGpMapInline) elBtnGpMapInline.addEventListener('click', openGpModal);
    if (elPillGpTop) elPillGpTop.addEventListener('click', openGpModal);
    if (elBtnCloseGp) {
      elBtnCloseGp.addEventListener('click', () => {
        gpListeningAction = null;
        elGpModal.hidden = true;
      });
    }
    if (elGpModal) {
      elGpModal.addEventListener('click', (e) => {
        if (e.target === elGpModal) {
          gpListeningAction = null;
          elGpModal.hidden = true;
        }
      });
    }
    if (elChkGpStick) {
      elChkGpStick.addEventListener('change', () => {
        gamepadStickDrive = Boolean(elChkGpStick.checked);
        saveGamepadMap();
        renderGamepadMapUi();
      });
    }
    if (elChkGpRStick) {
      elChkGpRStick.addEventListener('change', () => {
        gamepadRightStickR2 = Boolean(elChkGpRStick.checked);
        saveGamepadMap();
        renderGamepadMapUi();
      });
    }
    if (elBtnHubBeep) {
      elBtnHubBeep.addEventListener('click', () => {
        sendCommand({ cmd: 'buzzer', freq: 523, duration_ms: 260, target: manualRobotTarget });
      });
    }
    if (elCustomObjectsChips) {
      elCustomObjectsChips.addEventListener('click', (e) => {
        if (e.target.closest('[data-open-teach]')) openTeachModal();
      });
    }
    if (elHubPortsChips) {
      elHubPortsChips.addEventListener('click', (e) => {
        const chip = e.target.closest('[data-add-snippet]');
        if (chip) insertQuickDeviceSnippet(chip.getAttribute('data-add-snippet'));
      });
    }
    if (elGpMapGrid) {
      elGpMapGrid.addEventListener('click', (e) => {
        const bindBtn = e.target.closest('[data-gp-action]');
        if (bindBtn) {
          gpListeningAction = bindBtn.getAttribute('data-gp-action');
          renderGamepadMapUi();
          elGpMapStatus.textContent = 'Press ANY button on your gamepad now (or Esc to cancel)...';
          return;
        }
        const clrBtn = e.target.closest('[data-gp-clear]');
        if (clrBtn) {
          const act = clrBtn.getAttribute('data-gp-clear');
          gamepadMap[act] = '';
          if (gpListeningAction === act) gpListeningAction = null;
          saveGamepadMap();
          renderGamepadMapUi();
          elGpMapStatus.textContent = 'Button unbound.';
        }
      });
      elGpMapGrid.addEventListener('change', (e) => {
        const sel = e.target.closest('[data-gp-sound]');
        if (!sel) return;
        const act = sel.getAttribute('data-gp-sound');
        gamepadSounds[act] = sel.value;
        saveGamepadMap();
        renderGamepadMapUi();
        if (sel.value) playSynthSound(sel.value);
        elGpMapStatus.textContent = sel.value
          ? `Sound updated -> "${sel.options[sel.selectedIndex]?.text || sel.value}"!`
          : 'Sound cleared for this button.';
      });
    }
    if (elBtnGpReset) {
      elBtnGpReset.addEventListener('click', () => {
        gamepadMap = { ...DEFAULT_GAMEPAD_MAP };
        gamepadSounds = { ...DEFAULT_GAMEPAD_SOUNDS };
        gamepadStickDrive = true;
        gamepadRightStickR2 = true;
        gpListeningAction = null;
        saveGamepadMap();
        renderGamepadMapUi();
        playSynthSound('beep');
        elGpMapStatus.textContent = 'Gamepad buttons & sounds reset to Xbox 360 defaults!';
      });
    }

    // ===== User-Resizable Right Panel Splitter (Laptop Friendly!) =====
    function applyPanelWidth(px, persist = true) {
      const maxW = Math.min(780, Math.max(360, window.innerWidth - 320));
      const clamped = Math.max(280, Math.min(maxW, Math.round(px)));
      elStudioLayout.classList.remove('wide-cams');
      elBtnWideCam.classList.remove('active');
      elStudioLayout.style.setProperty('--panel-w', `${clamped}px`);
      if (persist) {
        try { localStorage.setItem(PANEL_WIDTH_STORAGE_KEY, String(clamped)); } catch (_err) {}
      }
      if (workspace) Blockly.svgResize(workspace);
    }

    try {
      const savedW = Number(localStorage.getItem(PANEL_WIDTH_STORAGE_KEY));
      if (savedW >= 280 && savedW <= 780) {
        applyPanelWidth(savedW, false);
      }
    } catch (_err) {}

    if (elPanelResizer) {
      let resizingPanel = false;
      elPanelResizer.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        resizingPanel = true;
        elStudioLayout.classList.add('resizing');
        elPanelResizer.setPointerCapture(e.pointerId);
      });
      elPanelResizer.addEventListener('pointermove', (e) => {
        if (!resizingPanel) return;
        const newW = window.innerWidth - e.clientX;
        applyPanelWidth(newW, false);
      });
      const finishResize = () => {
        if (!resizingPanel) return;
        resizingPanel = false;
        elStudioLayout.classList.remove('resizing');
        const curW = parseInt(getComputedStyle(elStudioLayout).getPropertyValue('--panel-w'), 10) || 385;
        applyPanelWidth(curW, true);
      };
      elPanelResizer.addEventListener('pointerup', finishResize);
      elPanelResizer.addEventListener('pointercancel', finishResize);
      elPanelResizer.addEventListener('dblclick', () => applyPanelWidth(385, true));
    }

    // ===== Fullscreen Video Overlay & Detachable Hovering Floating Video =====
    function openVideoFullscreen(camKey) {
      activeFsCam = camKey === 'cam2' ? 'cam2' : 'cam1';
      elFsCamBadge.textContent = activeFsCam === 'cam2' ? 'CAM 2' : 'CAM 1';
      elFsCamBadge.classList.toggle('cam-pill-badge-2', activeFsCam === 'cam2');
      elFsCamStatus.textContent = getCamData(activeFsCam).object || 'Live POV Stream';
      elVideoFsImg.src = `/stream/${activeFsCam}.mjpg?fs=${Date.now()}`;
      elVideoFsOverlay.hidden = false;
      if (elVideoFsOverlay.requestFullscreen) {
        elVideoFsOverlay.requestFullscreen().catch(() => {});
      }
    }

    function exitVideoFullscreen() {
      activeFsCam = null;
      elVideoFsOverlay.hidden = true;
      elVideoFsImg.removeAttribute('src');
      if (document.fullscreenElement === elVideoFsOverlay && document.exitFullscreen) {
        document.exitFullscreen().catch(() => {});
      }
    }

    if (elBtnExitFs) elBtnExitFs.addEventListener('click', exitVideoFullscreen);
    document.addEventListener('fullscreenchange', () => {
      if (!document.fullscreenElement && activeFsCam && !elVideoFsOverlay.hidden) {
        activeFsCam = null;
        elVideoFsOverlay.hidden = true;
        elVideoFsImg.removeAttribute('src');
      }
    });
    if (elVideoFsOverlay) {
      elVideoFsOverlay.addEventListener('click', (e) => {
        const ob = e.target.closest('[data-fs-orient]');
        if (!ob || !activeFsCam) return;
        const act = ob.getAttribute('data-fs-orient');
        const c = telemetry.cameras[activeFsCam];
        if (!c) return;
        if (act === 'rot_l') c.rotate = ((Number(c.rotate) || 0) + 270) % 360;
        if (act === 'rot_r') c.rotate = ((Number(c.rotate) || 0) + 90) % 360;
        if (act === 'flip_h') c.flip_h = !c.flip_h;
        if (act === 'flip_v') c.flip_v = !c.flip_v;
        syncOrientButtons();
        pushCurrentOrientation(activeFsCam);
      });
    }

    function toggleFloatCamera(camKey) {
      const unit = camKey === 'cam2' ? elWrapCam2 : elWrapCam1;
      if (!unit) return;
      const nowFloating = unit.classList.toggle('floating');
      const floatBtn = unit.querySelector('[data-win-act="float"]');
      if (floatBtn) {
        floatBtn.classList.toggle('active', nowFloating);
        floatBtn.title = nowFloating ? 'Dock video back into right panel' : 'Detach / Dock floating hovering video';
      }
      if (nowFloating) {
        const offset = camKey === 'cam2' ? 40 : 0;
        unit.style.left = `${Math.max(20, Math.round(window.innerWidth * 0.22) + offset)}px`;
        unit.style.top = `${84 + offset}px`;
        unit.style.width = '440px';
        unit.style.height = '340px';
      } else {
        unit.style.left = '';
        unit.style.top = '';
        unit.style.width = '';
        unit.style.height = '';
      }
    }

    // Drag & Corner-Resize for Floating Hovering Video Windows
    [elWrapCam1, elWrapCam2].forEach((unit) => {
      if (!unit) return;
      const bar = unit.querySelector('.cam-unit-bar');
      const grip = unit.querySelector('.cam-float-resize');

      if (bar) {
        let dragging = false;
        let dx = 0;
        let dy = 0;
        bar.addEventListener('pointerdown', (e) => {
          if (!unit.classList.contains('floating')) return;
          if (e.target.closest('button')) return;
          e.preventDefault();
          dragging = true;
          const rect = unit.getBoundingClientRect();
          dx = e.clientX - rect.left;
          dy = e.clientY - rect.top;
          bar.setPointerCapture(e.pointerId);
        });
        bar.addEventListener('pointermove', (e) => {
          if (!dragging) return;
          const nx = Math.max(8, Math.min(window.innerWidth - 120, e.clientX - dx));
          const ny = Math.max(58, Math.min(window.innerHeight - 80, e.clientY - dy));
          unit.style.left = `${nx}px`;
          unit.style.top = `${ny}px`;
        });
        const stopDrag = () => { dragging = false; };
        bar.addEventListener('pointerup', stopDrag);
        bar.addEventListener('pointercancel', stopDrag);
      }

      if (grip) {
        let sizing = false;
        let startX = 0;
        let startY = 0;
        let startW = 0;
        let startH = 0;
        grip.addEventListener('pointerdown', (e) => {
          if (!unit.classList.contains('floating')) return;
          e.preventDefault();
          e.stopPropagation();
          sizing = true;
          const rect = unit.getBoundingClientRect();
          startX = e.clientX;
          startY = e.clientY;
          startW = rect.width;
          startH = rect.height;
          grip.setPointerCapture(e.pointerId);
        });
        grip.addEventListener('pointermove', (e) => {
          if (!sizing) return;
          const nw = Math.max(260, Math.min(window.innerWidth - 40, startW + (e.clientX - startX)));
          const nh = Math.max(200, Math.min(window.innerHeight - 80, startH + (e.clientY - startY)));
          unit.style.width = `${Math.round(nw)}px`;
          unit.style.height = `${Math.round(nh)}px`;
        });
        const stopSize = () => { sizing = false; };
        grip.addEventListener('pointerup', stopSize);
        grip.addEventListener('pointercancel', stopSize);
      }
    });

    elFormAddClass.addEventListener('submit', async (e) => {
      e.preventDefault();
      const rawInput = elInputClassName.value.trim();
      const clean = sanitizeObjectName(rawInput);
      if (!clean) {
        setTeachStatus('Please enter a name using letters or numbers (e.g. red_car, my_cat).', 'err');
        return;
      }
      try {
        const resp = await fetch('/api/custom_ai/create', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ class_name: clean })
        });
        const res = await resp.json();
        if (!resp.ok || !res.ok) {
          setTeachStatus(res.error || 'Could not create object.', 'err');
          return;
        }
        elInputClassName.value = '';
        await refreshTeachDataset();
        // Move the newly created class to the top of the visual list so it's impossible to miss
        const idx = teachDataset.findIndex((c) => c.name === res.class_name);
        if (idx > 0) {
          const [item] = teachDataset.splice(idx, 1);
          teachDataset.unshift(item);
          renderTeachClassList();
        }
        elTeachClassList.scrollTop = 0;
        playSynthSound('beep');
        setTeachStatus(`Created "${res.class_name}"! Hold it in the green box and click Burst x5 or Upload, then Train AI.`, 'ok');
      } catch (err) {
        setTeachStatus(`Error creating object: ${err.message}`, 'err');
      }
    });

    elTeachClassList.addEventListener('click', async (e) => {
      const btn = e.target.closest('button');
      if (!btn) return;
      const cls = btn.getAttribute('data-class');
      if (!cls) return;

      if (btn.classList.contains('btn-cap-1')) {
        await captureSample(cls, 1);
      } else if (btn.classList.contains('btn-cap-5')) {
        await captureSample(cls, 5);
      } else if (btn.classList.contains('btn-upload')) {
        uploadTargetClass = cls;
        elUploadPhotosInput.click();
      } else if (btn.classList.contains('btn-rename')) {
        const nextRaw = window.prompt(`Rename "${cls}" to:`, cls);
        if (!nextRaw) return;
        const nextClean = sanitizeObjectName(nextRaw);
        if (!nextClean || nextClean === cls) return;
        const resp = await fetch('/api/custom_ai/rename', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ old_name: cls, new_name: nextClean })
        });
        const res = await resp.json();
        if (!resp.ok || !res.ok) {
          setTeachStatus(res.error || 'Rename failed', 'err');
          return;
        }
        await refreshTeachDataset();
        playSynthSound('beep');
        setTeachStatus(`Renamed "${cls}" → "${res.class_name}"!`, 'ok');
      } else if (btn.classList.contains('btn-del')) {
        await fetch('/api/custom_ai/delete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ class_name: cls })
        });
        await refreshTeachDataset();
        setTeachStatus(`Deleted "${cls}".`);
      }
    });

    elUploadPhotosInput.addEventListener('change', async (e) => {
      await handlePhotosSelected(e.target.files);
      elUploadPhotosInput.value = '';
    });

    elBtnTrainAi.addEventListener('click', trainCustomAi);

    // Camera Settings modal & Dual-Camera view switcher
    function syncOrientButtons() {
      const c1 = telemetry.cameras.cam1;
      const c2 = telemetry.cameras.cam2;
      elBtnCam1FlipH.classList.toggle('active', Boolean(c1.flip_h));
      elBtnCam1FlipV.classList.toggle('active', Boolean(c1.flip_v));
      elBtnCam2FlipH.classList.toggle('active', Boolean(c2.flip_h));
      elBtnCam2FlipV.classList.toggle('active', Boolean(c2.flip_v));

      document.querySelectorAll('.mini-rot-btn').forEach((btn) => {
        const camKey = btn.getAttribute('data-orient-cam');
        const act = btn.getAttribute('data-orient-act');
        const c = telemetry.cameras[camKey];
        if (!c) return;
        if (act === 'flip_h') btn.classList.toggle('active', Boolean(c.flip_h));
        if (act === 'flip_v') btn.classList.toggle('active', Boolean(c.flip_v));
      });
    }

    async function pushCurrentOrientation(camKey) {
      const c1 = telemetry.cameras.cam1;
      const c2 = telemetry.cameras.cam2;
      try {
        const resp = await fetch('/api/camera/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            cam1_rotate: Number(c1.rotate) || 0,
            cam1_flip_h: Boolean(c1.flip_h),
            cam1_flip_v: Boolean(c1.flip_v),
            cam2_rotate: Number(c2.rotate) || 0,
            cam2_flip_h: Boolean(c2.flip_h),
            cam2_flip_v: Boolean(c2.flip_v)
          })
        });
        if (resp.ok) {
          const res = await resp.json();
          if (res.cam1) telemetry.cameras.cam1 = { ...telemetry.cameras.cam1, ...res.cam1, source: String(res.cam1.source ?? '') };
          if (res.cam2) telemetry.cameras.cam2 = { ...telemetry.cameras.cam2, ...res.cam2, source: String(res.cam2.source ?? '') };
          syncOrientButtons();
          playSynthSound('beep');
        }
      } catch (_err) {}
    }

    async function toggleCameraPower(camKey) {
      const c = telemetry.cameras[camKey];
      if (!c) return;
      const wantPaused = !Boolean(c.paused);
      try {
        const resp = await fetch('/api/camera/toggle', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cam: camKey, paused: wantPaused })
        });
        const res = await resp.json();
        if (resp.ok && res.ok) {
          c.paused = Boolean(res.paused);
          c.connected = Boolean(res.connected);
          if (c.paused) {
            c.object = '';
            c.objects = [];
            c.qr = '';
          }
          updateDashboard();
          playSynthSound('beep');
          setBanner(
            c.paused
              ? `${camKey.toUpperCase()} turned OFF — network polling stopped (0% camera CPU).`
              : `${camKey.toUpperCase()} turned ON — connecting to camera stream...`,
            ''
          );
        }
      } catch (_err) {}
    }

    // Inline 1-click Power ON/OFF + rotate/flip + Photo Snap + Pop-Out Floating + Fullscreen buttons right on each camera bar
    elCameraStage.addEventListener('click', (e) => {
      const pwrBtn = e.target.closest('[data-cam-power]');
      if (pwrBtn) {
        e.stopPropagation();
        const camKey = pwrBtn.getAttribute('data-cam-power') || 'cam1';
        toggleCameraPower(camKey);
        return;
      }

      const snapBtn = e.target.closest('[data-cam-snap]');
      if (snapBtn) {
        e.stopPropagation();
        const camKey = snapBtn.getAttribute('data-cam-snap') || 'cam1';
        const detName = getCamData(camKey).object || 'snapshot';
        captureEvidencePhoto(camKey, detName, true);
        return;
      }

      const winBtn = e.target.closest('[data-win-act]');
      if (winBtn) {
        e.stopPropagation();
        const camKey = winBtn.getAttribute('data-cam-win') || 'cam1';
        const act = winBtn.getAttribute('data-win-act');
        if (act === 'float') toggleFloatCamera(camKey);
        else if (act === 'fullscreen') openVideoFullscreen(camKey);
        return;
      }

      const rotBtn = e.target.closest('[data-orient-act]');
      if (rotBtn) {
        e.stopPropagation();
        const camKey = rotBtn.getAttribute('data-orient-cam');
        const act = rotBtn.getAttribute('data-orient-act');
        const c = telemetry.cameras[camKey];
        if (!c) return;
        if (act === 'rot_l') c.rotate = ((Number(c.rotate) || 0) + 270) % 360;
        if (act === 'rot_r') c.rotate = ((Number(c.rotate) || 0) + 90) % 360;
        if (act === 'flip_h') c.flip_h = !c.flip_h;
        if (act === 'flip_v') c.flip_v = !c.flip_v;
        syncOrientButtons();
        pushCurrentOrientation(camKey);
        return;
      }

      const unit = e.target.closest('.cam-unit');
      if (unit && telemetry.cameras.cam2 && telemetry.cameras.cam2.enabled) {
        inspectedCam = unit.getAttribute('data-select-cam') || 'cam1';
        applyCameraViewMode();
        updateDashboard();
      }
    });

    elBtnWideCam.addEventListener('click', () => {
      const wide = elStudioLayout.classList.toggle('wide-cams');
      elBtnWideCam.classList.toggle('active', wide);
      elStudioLayout.style.setProperty('--panel-w', wide ? '620px' : '385px');
      setTimeout(() => Blockly.svgResize(workspace), 100);
    });

    elBtnCameras.addEventListener('click', () => {
      elInputCam1.value = telemetry.cameras.cam1.source || '';
      elInputCam2.value = telemetry.cameras.cam2.source || '';
      syncOrientButtons();
      elCamModal.hidden = false;
    });
    elBtnCloseCam.addEventListener('click', () => { elCamModal.hidden = true; });
    elCamModal.addEventListener('click', (e) => {
      if (e.target === elCamModal) elCamModal.hidden = true;
    });
    elBtnCam1Webcam.addEventListener('click', () => { elInputCam1.value = '0'; });
    elBtnCam2Webcam.addEventListener('click', () => { elInputCam2.value = '0'; });
    elBtnCam2Off.addEventListener('click', () => { elInputCam2.value = ''; });

    async function applyCameraConfig(reconnectStream = true) {
      elCamStatus.textContent = 'Updating camera settings & saving config.yaml...';
      try {
        const c1 = telemetry.cameras.cam1;
        const c2 = telemetry.cameras.cam2;
        const resp = await fetch('/api/camera/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            cam1: elInputCam1.value.trim(),
            cam1_paused: reconnectStream ? false : Boolean(c1.paused),
            cam1_rotate: Number(c1.rotate) || 0,
            cam1_flip_h: Boolean(c1.flip_h),
            cam1_flip_v: Boolean(c1.flip_v),
            cam2: elInputCam2.value.trim(),
            cam2_paused: reconnectStream ? false : Boolean(c2.paused),
            cam2_rotate: Number(c2.rotate) || 0,
            cam2_flip_h: Boolean(c2.flip_h),
            cam2_flip_v: Boolean(c2.flip_v)
          })
        });
        const res = await resp.json();
        if (!resp.ok || !res.ok) {
          elCamStatus.textContent = res.error || 'Failed to update camera config.';
          return;
        }
        telemetry.cameras.cam1 = { ...telemetry.cameras.cam1, ...res.cam1, source: String(res.cam1.source ?? '') };
        telemetry.cameras.cam2 = { ...telemetry.cameras.cam2, ...res.cam2, source: String(res.cam2.source ?? '') };
        syncOrientButtons();
        if (reconnectStream) {
          elCameraImg.src = `/stream/cam1.mjpg?t=${Date.now()}`;
          if (telemetry.cameras.cam2.enabled) {
            elCameraImg2.src = `/stream/cam2.mjpg?t=${Date.now()}`;
          }
        }
        applyCameraViewMode(telemetry.cameras.cam2.enabled ? 'both' : 'cam1');
        playSynthSound('beep');
        const cam2Summary = telemetry.cameras.cam2.enabled ? ` | Cam 2: ${telemetry.cameras.cam2.source}` : ' | Cam 2: off';
        const diskNote = res.saved_to_disk ? 'Saved to disk' : 'Saved (override)';
        elCamStatus.textContent = `${diskNote}! Cam 1: ${res.cam1.rotate || 0}°${cam2Summary}`;
        setBanner(`Cameras saved (${res.saved_to_disk ? 'config.yaml' : 'local'})!`, '');
      } catch (err) {
        elCamStatus.textContent = `Error: ${err.message}`;
      }
    }

    elFormCameras.addEventListener('submit', async (e) => {
      e.preventDefault();
      await applyCameraConfig(true);
    });

    // Kid-friendly 1-click Turn Left / Turn Right / Flip H / Flip V buttons (instant apply!)
    const bindOrient = (camKey, btnL, btnR, btnH, btnV, btnReset) => {
      btnL.addEventListener('click', () => {
        const c = telemetry.cameras[camKey];
        c.rotate = ((Number(c.rotate) || 0) + 270) % 360;
        applyCameraConfig(false);
      });
      btnR.addEventListener('click', () => {
        const c = telemetry.cameras[camKey];
        c.rotate = ((Number(c.rotate) || 0) + 90) % 360;
        applyCameraConfig(false);
      });
      btnH.addEventListener('click', () => {
        const c = telemetry.cameras[camKey];
        c.flip_h = !c.flip_h;
        syncOrientButtons();
        applyCameraConfig(false);
      });
      btnV.addEventListener('click', () => {
        const c = telemetry.cameras[camKey];
        c.flip_v = !c.flip_v;
        syncOrientButtons();
        applyCameraConfig(false);
      });
      btnReset.addEventListener('click', () => {
        const c = telemetry.cameras[camKey];
        c.rotate = 0;
        c.flip_h = false;
        c.flip_v = false;
        syncOrientButtons();
        applyCameraConfig(false);
      });
    };
    bindOrient('cam1', elBtnCam1RotL, elBtnCam1RotR, elBtnCam1FlipH, elBtnCam1FlipV, elBtnCam1Reset);
    bindOrient('cam2', elBtnCam2RotL, elBtnCam2RotR, elBtnCam2FlipH, elBtnCam2FlipV, elBtnCam2Reset);
    syncOrientButtons();

    elCamViewTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.cam-tab');
      if (!tab) return;
      applyCameraViewMode(tab.getAttribute('data-cam-view'));
      updateDashboard();
    });

    // Code view drawer & Starter / Pro palette mode switch
    const applyPaletteMode = (mode, persist = true) => {
      const norm = String(mode || 'pro').toLowerCase() === 'starter' ? 'starter' : 'pro';
      if (elBtnModeStarter) elBtnModeStarter.classList.toggle('active', norm === 'starter');
      if (elBtnModePro) elBtnModePro.classList.toggle('active', norm === 'pro');
      if (workspace && window.RoverBlocks && window.RoverBlocks.getToolbox) {
        workspace.updateToolbox(window.RoverBlocks.getToolbox(norm));
      }
      if (persist) {
        try { localStorage.setItem(PALETTE_MODE_STORAGE_KEY, norm); } catch (_err) {}
        setBanner(
          norm === 'starter'
            ? 'Starter Palette active — simplified LEGO SPIKE blocks!'
            : 'Pro Palette active — all AI, Operators, Variables & Multi-Robot blocks!',
          ''
        );
      }
    };
    try {
      const savedMode = localStorage.getItem(PALETTE_MODE_STORAGE_KEY);
      if (savedMode === 'starter' || savedMode === 'pro') {
        applyPaletteMode(savedMode, false);
      }
    } catch (_err) {}
    if (elBtnModeStarter) elBtnModeStarter.addEventListener('click', () => applyPaletteMode('starter'));
    if (elBtnModePro) elBtnModePro.addEventListener('click', () => applyPaletteMode('pro'));

    elBtnCodeView.addEventListener('click', () => {
      const open = elCodeDrawer.hidden;
      elCodeDrawer.hidden = !open;
      elBtnCodeView.classList.toggle('active', open);
      if (open) updateLiveCodePreview();
    });
    elBtnCloseCode.addEventListener('click', () => {
      elCodeDrawer.hidden = true;
      elBtnCodeView.classList.remove('active');
    });
    elBtnCopyCode.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(elCodePreview.dataset.rawCode || elCodePreview.textContent || '');
        elBtnCopyCode.textContent = 'Copied!';
        setTimeout(() => { elBtnCopyCode.textContent = 'Copy'; }, 1200);
      } catch (_err) {}
    });
  }

  function setupCameraRecovery() {
    elCameraImg.addEventListener('error', () => {
      setTimeout(() => {
        elCameraImg.src = `/stream/cam1.mjpg?t=${Date.now()}`;
      }, 1500);
    });
    elCameraImg2.addEventListener('error', () => {
      if (elWrapCam2.hidden) return;
      setTimeout(() => {
        if (!elWrapCam2.hidden) {
          elCameraImg2.src = `/stream/cam2.mjpg?t=${Date.now()}`;
        }
      }, 1500);
    });
  }

  // ===== Custom LEGO SPIKE Circular Category Renderer =====
  function registerSpikeCategoryClass() {
    class SpikeCategory extends Blockly.ToolboxCategory {
      createIconDom_() {
        const dot = document.createElement('span');
        dot.className = 'spike-cat-dot';
        dot.style.backgroundColor = this.colour_ || '#389BFF';
        return dot;
      }
      addColourBorder_() {}
    }
    Blockly.registry.register(
      Blockly.registry.Type.TOOLBOX_ITEM,
      Blockly.ToolboxCategory.registrationName,
      SpikeCategory,
      true
    );
  }

  // ===== Initialization =====
  async function init() {
    window.RoverBlocks.register();
    registerSpikeCategoryClass();

    const spikeTheme = Blockly.Theme.defineTheme('legoSpike', {
      base: Blockly.Themes.Zelos,
      componentStyles: {
        workspaceBackgroundColour: '#ffffff',
        toolboxBackgroundColour: '#f8fafd',
        toolboxForegroundColour: '#1e293b',
        flyoutBackgroundColour: '#f4f7fb',
        flyoutForegroundColour: '#1e293b',
        flyoutOpacity: 0.97,
        scrollbarColour: '#cbd5e1',
        insertionMarkerColour: '#389bff',
        insertionMarkerOpacity: 0.35
      },
      fontStyle: {
        family: '"Inter", "Nunito", "Segoe UI", "Ubuntu", sans-serif',
        weight: '700',
        size: 12
      }
    });

    workspace = Blockly.inject('blockly-div', {
      renderer: 'zelos',
      theme: spikeTheme,
      media: 'vendor/media/',
      toolbox: window.RoverBlocks.toolbox,
      grid: { spacing: 24, length: 2, colour: '#d5dfec', snap: true },
      zoom: { controls: true, wheel: true, startScale: 0.88, maxScale: 2.0, minScale: 0.4, scaleSpeed: 1.15 },
      trashcan: true,
      sounds: false,
      move: { scrollbars: true, drag: true, wheel: true }
    });

    await discoverBridgeConfig();

    let restored = false;
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed && parsed.blocks && Array.isArray(parsed.blocks.blocks) && parsed.blocks.blocks.length > 0) {
          Blockly.serialization.workspaces.load(parsed, workspace);
          restored = true;
        }
      }
    } catch (_err) {
      restored = false;
    }

    if (!restored) {
      // If fresh PC / empty browser cache, restore last project from ai-rover-studio/projects/autosave.json!
      try {
        const autoResp = await fetch('/api/projects/autosave', { cache: 'no-store' });
        if (autoResp.ok) {
          const autoJson = await autoResp.json();
          if (autoJson && autoJson.exists && autoJson.workspace && autoJson.workspace.blocks) {
            Blockly.serialization.workspaces.load(autoJson.workspace, workspace);
            restored = true;
          }
        }
      } catch (_err) {}
    }

    if (!restored) {
      loadStarterMission('mission1_stop');
    } else {
      workspace.scrollCenter();
    }

    workspace.addChangeListener((ev) => {
      if (!ev.isUiEvent) {
        saveToLocalStorage();
        updateLiveCodePreview();
      }
    });

    // Toolbar actions
    elBtnRun.addEventListener('click', runProgram);
    elBtnStop.addEventListener('click', () => stopProgram(true));
    elBtnLoadMission.addEventListener('click', () => loadStarterMission(elMissionSelect.value));
    elBtnSave.addEventListener('click', downloadWorkspaceJson);
    elBtnOpen.addEventListener('click', () => elFileInput.click());
    elFileInput.addEventListener('change', async (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        loadWorkspaceState(parsed, file.name);
      } catch (_err) {
        setBanner('Could not open file — please select a valid .json rover program.', 'stopped');
      } finally {
        elFileInput.value = '';
      }
    });

    elBtnClear.addEventListener('click', () => {
      stopProgram(false);
      workspace.clear();
      Blockly.serialization.workspaces.load(
        { blocks: { languageVersion: 0, blocks: [{ type: 'rover_when_play', x: 40, y: 36 }] } },
        workspace
      );
      saveToLocalStorage();
      updateLiveCodePreview();
      setBanner('Workspace cleared — ready for your new mission!', '');
    });

    window.addEventListener('resize', () => {
      Blockly.svgResize(workspace);
    });

    setupControls();
    setupCameraRecovery();
    refreshTeachDataset();
    updateDashboard();
    connectWebSocket();
  }

  window.addEventListener('DOMContentLoaded', init);
})();
