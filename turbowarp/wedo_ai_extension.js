/**
 * AI-Rover LEGO WeDo 2.0 — Custom Extension for TurboWarp / Scratch 3.0
 *
 * Works 100% locally (offline) over WebSocket ws://127.0.0.1:8765.
 * How to load in TurboWarp Desktop:
 *   1) Click "Add Extension" (bottom-left) -> "Custom Extension"
 *   2) Choose "File" -> select wedo_ai_extension.js
 *      (OR choose "URL" -> http://127.0.0.1:8766/wedo_ai_extension.js)
 *   3) Check "Run without sandbox" -> click "Load"
 */

(function (Scratch) {
  'use strict';

  const WS_URLS = ['ws://127.0.0.1:8765', 'ws://127.0.0.1:8785'];
  const RECONNECT_MS = 1500;

  class WeDoAIRoverExtension {
    constructor() {
      this.ws = null;
      this.wsConnected = false;
      this.urlIndex = 0;
      this.receivedTelemetry = false;
      this.handshakeTimer = null;
      this.reconnectTimer = null;

      // Latest live telemetry from the Python vision brain
      this.state = {
        object: '',
        objects: [],
        qr: '',
        x: 0,
        size: 0,
        wedo_connected: false,
        battery: null,
        left_motor: 0,
        right_motor: 0,
        led: 'blue'
      };

      this._connect();
    }

    _connect() {
      if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
        return;
      }

      const url = WS_URLS[this.urlIndex % WS_URLS.length];
      this.receivedTelemetry = false;

      try {
        this.ws = new WebSocket(url);
      } catch (_err) {
        this.urlIndex = (this.urlIndex + 1) % WS_URLS.length;
        this._scheduleReconnect();
        return;
      }

      this.ws.onopen = () => {
        this.wsConnected = true;
        // If another non-rover service occupies port 8765, switch to fallback port 8785
        if (this.handshakeTimer !== null) clearTimeout(this.handshakeTimer);
        this.handshakeTimer = setTimeout(() => {
          this.handshakeTimer = null;
          if (!this.receivedTelemetry && this.ws) {
            this.urlIndex = (this.urlIndex + 1) % WS_URLS.length;
            try {
              this.ws.close();
            } catch (_err) {
              // ignore
            }
          }
        }, 1500);
      };

      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data && data.type === 'telemetry') {
            this.receivedTelemetry = true;
            if (this.handshakeTimer !== null) {
              clearTimeout(this.handshakeTimer);
              this.handshakeTimer = null;
            }
            this.state.object = typeof data.object === 'string' ? data.object : '';
            this.state.objects = Array.isArray(data.objects) ? data.objects : [];
            this.state.qr = typeof data.qr === 'string' ? data.qr : '';
            this.state.x = Number.isFinite(Number(data.x)) ? Number(data.x) : 0;
            this.state.size = Number.isFinite(Number(data.size)) ? Number(data.size) : 0;
            this.state.wedo_connected = Boolean(data.wedo_connected);
            this.state.battery = data.battery;
            this.state.left_motor = Number(data.left_motor) || 0;
            this.state.right_motor = Number(data.right_motor) || 0;
            this.state.led = typeof data.led === 'string' ? data.led : 'blue';
          }
        } catch (_err) {
          // Ignore malformed telemetry frames
        }
      };

      this.ws.onclose = () => {
        if (this.handshakeTimer !== null) {
          clearTimeout(this.handshakeTimer);
          this.handshakeTimer = null;
        }
        this.wsConnected = false;
        this.state.wedo_connected = false;
        if (!this.receivedTelemetry) {
          this.urlIndex = (this.urlIndex + 1) % WS_URLS.length;
        }
        this._scheduleReconnect();
      };

      this.ws.onerror = () => {
        this.wsConnected = false;
        try {
          if (this.ws) this.ws.close();
        } catch (_err) {
          // ignore
        }
      };
    }

    _scheduleReconnect() {
      if (this.reconnectTimer !== null) return;
      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null;
        this._connect();
      }, RECONNECT_MS);
    }

    _send(payload) {
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        this._connect();
        return;
      }
      try {
        this.ws.send(JSON.stringify(payload));
      } catch (_err) {
        this._scheduleReconnect();
      }
    }

    _clamp(value, min, max) {
      const n = Number(value);
      if (!Number.isFinite(n)) return 0;
      return Math.max(min, Math.min(max, Math.round(n)));
    }

    getInfo() {
      return {
        id: 'wedoAIRover',
        name: 'AI-Rover WeDo',
        color1: '#0097A7',
        color2: '#00838F',
        color3: '#006064',
        blocks: [
          // ===== SENSORS (VISION & CONNECTION) =====
          {
            opcode: 'seesObject',
            blockType: Scratch.BlockType.BOOLEAN,
            text: 'see object [OBJECT]',
            arguments: {
              OBJECT: {
                type: Scratch.ArgumentType.STRING,
                menu: 'objectMenu',
                defaultValue: 'any'
              }
            }
          },
          {
            opcode: 'getMainObject',
            blockType: Scratch.BlockType.REPORTER,
            text: 'main object'
          },
          {
            opcode: 'getQrText',
            blockType: Scratch.BlockType.REPORTER,
            text: 'QR code text'
          },
          {
            opcode: 'getTargetX',
            blockType: Scratch.BlockType.REPORTER,
            text: 'target offset X (-100..100)'
          },
          {
            opcode: 'getTargetSize',
            blockType: Scratch.BlockType.REPORTER,
            text: 'target size (distance 0..100)'
          },
          {
            opcode: 'isRoverConnected',
            blockType: Scratch.BlockType.BOOLEAN,
            text: 'rover connected?'
          },
          '---',
          // ===== ACTIONS (MOTORS & HUB LED) =====
          {
            opcode: 'driveMotors',
            blockType: Scratch.BlockType.COMMAND,
            text: 'drive: left motor [LEFT]% right motor [RIGHT]%',
            arguments: {
              LEFT: {
                type: Scratch.ArgumentType.NUMBER,
                defaultValue: 50
              },
              RIGHT: {
                type: Scratch.ArgumentType.NUMBER,
                defaultValue: 50
              }
            }
          },
          {
            opcode: 'turnDirection',
            blockType: Scratch.BlockType.COMMAND,
            text: 'move [DIR] at speed [SPEED]%',
            arguments: {
              DIR: {
                type: Scratch.ArgumentType.STRING,
                menu: 'directionMenu',
                defaultValue: 'left'
              },
              SPEED: {
                type: Scratch.ArgumentType.NUMBER,
                defaultValue: 60
              }
            }
          },
          {
            opcode: 'stopMotors',
            blockType: Scratch.BlockType.COMMAND,
            text: 'stop motors'
          },
          {
            opcode: 'setHubLed',
            blockType: Scratch.BlockType.COMMAND,
            text: 'set hub LED color [COLOR]',
            arguments: {
              COLOR: {
                type: Scratch.ArgumentType.STRING,
                menu: 'colorMenu',
                defaultValue: 'green'
              }
            }
          }
        ],
        menus: {
          objectMenu: {
            acceptReporters: true,
            items: [
              { text: 'any', value: 'any' },
              { text: 'cat', value: 'cat' },
              { text: 'dog', value: 'dog' },
              { text: 'sports ball', value: 'sports ball' },
              { text: 'person', value: 'person' },
              { text: 'car', value: 'car' },
              { text: 'cup', value: 'cup' },
              { text: 'bottle', value: 'bottle' }
            ]
          },
          directionMenu: {
            acceptReporters: false,
            items: [
              { text: 'left', value: 'left' },
              { text: 'right', value: 'right' },
              { text: 'forward', value: 'forward' },
              { text: 'backward', value: 'backward' }
            ]
          },
          colorMenu: {
            acceptReporters: false,
            items: [
              { text: 'green', value: 'green' },
              { text: 'red', value: 'red' },
              { text: 'blue', value: 'blue' },
              { text: 'yellow', value: 'yellow' },
              { text: 'white', value: 'white' },
              { text: 'off', value: 'off' }
            ]
          }
        }
      };
    }

    // ===== Sensor block implementations =====

    seesObject(args) {
      const target = String(args.OBJECT || '').trim().toLowerCase();
      if (!target || target === 'any') {
        return this.state.object.length > 0 || this.state.objects.length > 0;
      }
      if (this.state.object.toLowerCase() === target) {
        return true;
      }
      return this.state.objects.some((item) => String(item).toLowerCase() === target);
    }

    getMainObject() {
      return this.state.object;
    }

    getQrText() {
      return this.state.qr;
    }

    getTargetX() {
      return this.state.x;
    }

    getTargetSize() {
      return this.state.size;
    }

    isRoverConnected() {
      return this.wsConnected && this.state.wedo_connected;
    }

    // ===== Action block implementations =====

    driveMotors(args) {
      const left = this._clamp(args.LEFT, -100, 100);
      const right = this._clamp(args.RIGHT, -100, 100);
      this._send({ cmd: 'drive', left, right });
    }

    turnDirection(args) {
      const direction = String(args.DIR || 'forward').trim().toLowerCase();
      const speed = this._clamp(args.SPEED, 0, 100);
      this._send({ cmd: 'turn', direction, speed });
    }

    stopMotors() {
      this._send({ cmd: 'stop' });
    }

    setHubLed(args) {
      const color = String(args.COLOR || 'green').trim().toLowerCase();
      this._send({ cmd: 'led', color });
    }
  }

  Scratch.extensions.register(new WeDoAIRoverExtension());
})(Scratch);
