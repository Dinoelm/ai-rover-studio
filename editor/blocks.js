/**
 * AI-Rover Studio — Visual Block Definitions & Async JS Generator.
 *
 * Categories:
 *   Motors (#389BFF), Light (#9966FF), Sound (#CF63CF), AI Vision (#00B5D8),
 *   Events (#FFBF00), Control (#FFAB19), Operators (#40BF4A), Variables (#FF8C1A)
 */
(function (global) {
  'use strict';

  const BASE_OBJECT_OPTIONS = [
    ['any', 'any'],
    ['sports ball', 'sports ball'],
    ['cat', 'cat'],
    ['dog', 'dog'],
    ['person', 'person'],
    ['car', 'car'],
    ['cup', 'cup'],
    ['bottle', 'bottle'],
    ['chair', 'chair']
  ];

  const DIRECTION_OPTIONS = [
    ['forward', 'forward'],
    ['backward', 'backward'],
    ['left', 'left'],
    ['right', 'right']
  ];

  const ROBOT_TARGET_OPTIONS = [
    ['All Robots', 'all'],
    ['Robot 1', 'robot1'],
    ['Robot 2', 'robot2']
  ];

  const COLOR_OPTIONS = [
    ['green', 'green'],
    ['red', 'red'],
    ['blue', 'blue'],
    ['yellow', 'yellow'],
    ['purple', 'purple'],
    ['cyan', 'cyan'],
    ['orange', 'orange'],
    ['pink', 'pink'],
    ['white', 'white'],
    ['off', 'off']
  ];

  const DETECT_COLOR_OPTIONS = [
    ['red', 'red'],
    ['orange', 'orange'],
    ['yellow', 'yellow'],
    ['green', 'green'],
    ['cyan', 'cyan'],
    ['blue', 'blue'],
    ['purple', 'purple'],
    ['pink', 'pink'],
    ['white', 'white'],
    ['black', 'black']
  ];

  const COLOR_SRC_OPTIONS = [
    ['Cam 1', 'cam1'],
    ['Cam 2', 'cam2'],
    ['Hub Sensor', 'hub']
  ];

  const TILT_DIR_OPTIONS = [
    ['any tilt', 'any'],
    ['forward', 'forward'],
    ['backward', 'backward'],
    ['left', 'left'],
    ['right', 'right'],
    ['flat', 'flat']
  ];

  const BUZZER_NOTE_OPTIONS = [
    ['C4 (262 Hz)', '262'],
    ['D4 (294 Hz)', '294'],
    ['E4 (330 Hz)', '330'],
    ['F4 (349 Hz)', '349'],
    ['G4 (392 Hz)', '392'],
    ['A4 (440 Hz)', '440'],
    ['B4 (494 Hz)', '494'],
    ['C5 (523 Hz)', '523'],
    ['E5 (659 Hz)', '659'],
    ['G5 (784 Hz)', '784'],
    ['C6 (1047 Hz)', '1047']
  ];

  const BASE_SOUND_OPTIONS = [
    ['ta-daa! (victory)', 'tada'],
    ['victory fanfare', 'victory'],
    ['level up', 'level_up'],
    ['owl hoot 🦉', 'owl'],
    ['mega fart 💨', 'fart'],
    ['giant burp 🤢', 'burp'],
    ['silly laugh 😂', 'laugh'],
    ['chipmunk giggle 🤭', 'giggle'],
    ['cartoon cry 😭', 'cry'],
    ['boing! 🦘', 'boing'],
    ['duck quack 🦆', 'duck_quack'],
    ['sad trombone 🎺', 'sad_trombone'],
    ['slide whistle 🎢', 'slide_whistle'],
    ['cartoon bonk 🔨', 'bonk'],
    ['camera shutter 📸', 'shutter'],
    ['police siren', 'siren'],
    ['red alert', 'red_alert'],
    ['danger buzzer', 'danger'],
    ['alarm', 'alarm'],
    ['horn', 'horn'],
    ['laser', 'laser'],
    ['robot chirp', 'chirp'],
    ['beep', 'beep']
  ];

  const VOICE_OPTIONS = [
    ['Default', 'default'],
    ['Female (Jenny)', 'female'],
    ['Male (Guy)', 'male'],
    ['Rajesh (Indian)', 'rajesh'],
    ['Old Wizard (Fairy-Tale)', 'wizard'],
    ['Sparkle Fairy (Fairy-Tale)', 'fairy'],
    ['Cheeky Bunny (Cartoon)', 'bunny'],
    ['Quacky Duck (Cartoon)', 'duck'],
    ['Silly Goblin (Cartoon)', 'goblin']
  ];

  const CAM_ANY_OPTIONS = [
    ['Cam 1', 'cam1'],
    ['Cam 2', 'cam2'],
    ['Any Cam', 'any']
  ];

  const CAM_SELECT_OPTIONS = [
    ['Cam 1', 'cam1'],
    ['Cam 2', 'cam2']
  ];

  // Dynamic lists of student-trained AI classes, custom sounds, and detected Hub Port peripherals
  let customClasses = [];
  let customSounds = [];
  let hubPorts = {}; // e.g. { "1": "color_distance", "2": "tilt" }

  function setCustomClasses(names) {
    if (!Array.isArray(names)) return;
    customClasses = names
      .map((n) => String(n || '').trim())
      .filter((n) => n.length > 0 && n !== 'background');
  }

  function setCustomSounds(names) {
    if (!Array.isArray(names)) return;
    customSounds = names
      .map((n) => String(n || '').trim())
      .filter((n) => n.length > 0);
  }

  function setHubPorts(portsObj) {
    hubPorts = (portsObj && typeof portsObj === 'object') ? { ...portsObj } : {};
  }

  function _portPrettyName(dev) {
    const d = String(dev || '').toLowerCase();
    if (d === 'color') return '🎨 Color Sensor';
    if (d === 'color_distance') return '🎨 Color+Dist Sensor';
    if (d === 'distance') return '📏 Distance Sensor';
    if (d === 'tilt') return '📐 Tilt Sensor';
    if (d === 'motor') return '⚙️ Motor';
    if (d === 'force') return '🔘 Touch/Force';
    return d ? `🔌 ${d}` : '';
  }

  function getDynamicColorSourceOptions(includeAny = true) {
    const opts = [
      ['📷 Cam 1', 'cam1'],
      ['📷 Cam 2', 'cam2']
    ];
    if (includeAny) opts.push(['📷 Any Cam', 'any']);
    opts.push(['── Hub Peripherals ──', 'hub']);
    let addedPort = false;
    for (const pNum of ['1', '2']) {
      const dev = String(hubPorts[pNum] || '').toLowerCase();
      if (dev) {
        opts.push([`🔌 P${pNum}: ${_portPrettyName(dev)}`, `port${pNum}`]);
        addedPort = true;
      }
    }
    if (!addedPort) {
      opts.push(['🎨 Hub Color Sensor', 'hub']);
    } else {
      opts.push(['🎨 Any Hub Sensor', 'hub']);
    }
    return opts;
  }

  function getDynamicPeripheralOptions() {
    const opts = [];
    for (const pNum of ['1', '2']) {
      const dev = String(hubPorts[pNum] || '').toLowerCase();
      if (dev) {
        opts.push([`🔌 Port ${pNum}: ${_portPrettyName(dev)}`, `port${pNum}`]);
      }
    }
    opts.push(['── All Hub Sensors ──', 'any_hub']);
    opts.push(['📏 Hub Distance Sensor', 'distance']);
    opts.push(['📐 Hub Tilt Sensor', 'tilt']);
    opts.push(['🎨 Hub Color Sensor', 'color']);
    opts.push(['🟢 Hub Green Button', 'button']);
    return opts;
  }

  const PERIPHERAL_EVENT_CONDITIONS = [
    ['detects any change / trigger', 'any'],
    ['distance < 5 (close)', 'dist_lt_5'],
    ['distance < 3 (very close)', 'dist_lt_3'],
    ['tilted forward', 'tilt_forward'],
    ['tilted backward', 'tilt_backward'],
    ['tilted left', 'tilt_left'],
    ['tilted right', 'tilt_right'],
    ['tilted (any direction)', 'tilt_any'],
    ['sees color white', 'color_white'],
    ['sees color red', 'color_red'],
    ['sees color green', 'color_green'],
    ['sees color blue', 'color_blue'],
    ['sees color yellow', 'color_yellow'],
    ['sees color black', 'color_black'],
    ['button pressed', 'hub_button']
  ];

  function getDynamicSoundOptions() {
    const list = [];
    for (const s of customSounds) {
      list.push([`🎙 ${s}`, `custom:${s}`]);
    }
    for (const pair of BASE_SOUND_OPTIONS) {
      list.push(pair);
    }
    return list;
  }

  const KEY_OPTIONS = [
    ['space', 'space'],
    ['up arrow', 'arrowup'],
    ['down arrow', 'arrowdown'],
    ['left arrow', 'arrowleft'],
    ['right arrow', 'arrowright'],
    ['W', 'w'], ['A', 'a'], ['S', 's'], ['D', 'd'],
    ['8', '8'], ['4', '4'], ['6', '6'], ['2', '2'], ['5', '5'],
    ['0', '0'], ['1', '1'], ['3', '3'], ['7', '7'], ['9', '9'],
    ['E', 'e'], ['Q', 'q'], ['R', 'r'], ['F', 'f'], ['H', 'h'],
    ['Z', 'z'], ['X', 'x'], ['C', 'c'], ['B', 'b'], ['G', 'g'],
    ['I', 'i'], ['J', 'j'], ['K', 'k'], ['L', 'l'], ['M', 'm'],
    ['N', 'n'], ['O', 'o'], ['P', 'p'], ['T', 't'], ['U', 'u'],
    ['V', 'v'], ['Y', 'y'],
    ['any', 'any']
  ];

  const GAMEPAD_BTN_OPTIONS = [
    ['A', 'a'],
    ['B', 'b'],
    ['X', 'x'],
    ['Y', 'y'],
    ['LB', 'lb'],
    ['RB', 'rb'],
    ['LT', 'lt_btn'],
    ['RT', 'rt_btn'],
    ['Start', 'start'],
    ['Back', 'back'],
    ['Xbox / Guide', 'guide'],
    ['L-Stick Click', 'ls'],
    ['R-Stick Click', 'rs'],
    ['D-Up', 'dpad_up'],
    ['D-Down', 'dpad_down'],
    ['D-Left', 'dpad_left'],
    ['D-Right', 'dpad_right'],
    ['L-Stick ↑', 'ls_up'],
    ['L-Stick ↓', 'ls_down'],
    ['L-Stick ←', 'ls_left'],
    ['L-Stick →', 'ls_right'],
    ['R-Stick ↑', 'rs_up'],
    ['R-Stick ↓', 'rs_down'],
    ['R-Stick ←', 'rs_left'],
    ['R-Stick →', 'rs_right']
  ];

  const GAMEPAD_AXIS_OPTIONS = [
    ['left stick X', 'lx'],
    ['left stick Y', 'ly'],
    ['right stick X', 'rx'],
    ['right stick Y', 'ry'],
    ['left trigger', 'lt'],
    ['right trigger', 'rt']
  ];

  function getDynamicObjectOptions() {
    const list = [['any', 'any']];
    for (const cls of customClasses) {
      list.push([`★ ${cls}`, cls]);
    }
    for (const pair of BASE_OBJECT_OPTIONS) {
      if (pair[1] === 'any') continue;
      if (!customClasses.includes(pair[1])) {
        list.push(pair);
      }
    }
    return list;
  }

  function registerRoverBlocks() {
    const jsGen = Blockly.JavaScript;
    const Order = jsGen.ORDER_ATOMIC !== undefined ? {
      ATOMIC: jsGen.ORDER_ATOMIC,
      NONE: jsGen.ORDER_NONE,
      FUNCTION_CALL: jsGen.ORDER_FUNCTION_CALL
    } : { ATOMIC: 0, NONE: 99, FUNCTION_CALL: 2 };

    // Helper: wrap every generated statement with live block highlighting + cooperative stop check
    const wrapStep = (block, code) =>
      `ctx.highlight(${JSON.stringify(block.id)});\nctx.checkStop();\n${code}\n`;

    // =========================================================================
    // EVENTS (LEGO SPIKE Yellow #FFBF00)
    // =========================================================================
    Blockly.Blocks['rover_when_play'] = {
      init: function () {
        this.appendDummyInput().appendField('when ▶ RUN clicked');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Starts your rover program when you press the yellow Play button.');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_play'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_see_object'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM')
          .appendField('sees object')
          .appendField(new Blockly.FieldDropdown(getDynamicObjectOptions), 'OBJECT');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs automatically whenever Cam 1, Cam 2, or Any Cam spots this object!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_see_object'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_object_conf'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM')
          .appendField('sees')
          .appendField(new Blockly.FieldDropdown(getDynamicObjectOptions), 'OBJECT')
          .appendField('confidence >')
          .appendField(new Blockly.FieldNumber(20, 1, 99, 1), 'PCT')
          .appendField('%');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs automatically whenever a saved Teach AI or YOLO object crosses your chosen % confidence (e.g. > 20%)!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_object_conf'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_qr'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM')
          .appendField('reads QR')
          .appendField(new Blockly.FieldTextInput('STOP'), 'QR');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs automatically whenever Cam 1, Cam 2, or Any Cam reads this QR sign!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_qr'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_distance_lt'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when WeDo distance <')
          .appendField(new Blockly.FieldNumber(5, 1, 10, 1), 'DIST');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs automatically whenever an obstacle gets closer than this WeDo distance (0..10)!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_distance_lt'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_tilt'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when WeDo tilted')
          .appendField(new Blockly.FieldDropdown(TILT_DIR_OPTIONS), 'DIR');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs whenever the LEGO WeDo 2.0 Tilt Sensor tilts in this direction!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_tilt'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_color'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when')
          .appendField(new Blockly.FieldDropdown(() => getDynamicColorSourceOptions(true)), 'SRC')
          .appendField('sees color')
          .appendField(new Blockly.FieldDropdown(DETECT_COLOR_OPTIONS), 'COLOR');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs whenever a Camera OR an auto-detected Hub Port peripheral sensor detects this color!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_color'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_hub_peripheral'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when hub')
          .appendField(new Blockly.FieldDropdown(getDynamicPeripheralOptions), 'PERIPH')
          .appendField('->')
          .appendField(new Blockly.FieldDropdown(PERIPHERAL_EVENT_CONDITIONS), 'COND');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Flexible Hub Peripheral Event: reacts to any attached Port 1 / Port 2 Tilt, Color, or Distance sensor!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_hub_peripheral'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_hub_button'] = {
      init: function () {
        this.appendDummyInput().appendField('when WeDo hub button pressed');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs whenever you press the physical green button on the WeDo 2.0 SmartHub!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_hub_button'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_key'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when key')
          .appendField(new Blockly.FieldDropdown(KEY_OPTIONS), 'KEY')
          .appendField('pressed');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs whenever you press this keyboard key while the program is running!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_key'] = function () {
      return '';
    };

    Blockly.Blocks['rover_when_gamepad_btn'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('when gamepad')
          .appendField(new Blockly.FieldDropdown(GAMEPAD_BTN_OPTIONS), 'BTN')
          .appendField('pressed');
        this.setNextStatement(true, null);
        this.setColour('#FFBF00');
        this.setTooltip('Runs whenever you press this button on your Xbox / USB gamepad!');
        this.hat = 'cap';
      }
    };
    jsGen.forBlock['rover_when_gamepad_btn'] = function () {
      return '';
    };

    // =========================================================================
    // MOTORS (LEGO SPIKE Blue #389BFF)
    // =========================================================================
    Blockly.Blocks['rover_select_robot'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('control')
          .appendField(new Blockly.FieldDropdown(ROBOT_TARGET_OPTIONS), 'TARGET');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Choose whether following motor & LED blocks control All Robots, Robot 1, or Robot 2!');
      }
    };
    jsGen.forBlock['rover_select_robot'] = function (block) {
      const target = JSON.stringify(block.getFieldValue('TARGET') || 'all');
      return wrapStep(block, `ctx.setTargetRobot(${target});`);
    };

    Blockly.Blocks['rover_drive_tank'] = {
      init: function () {
        this.appendValueInput('LEFT')
          .setCheck('Number')
          .appendField('drive: left motor');
        this.appendValueInput('RIGHT')
          .setCheck('Number')
          .appendField('%  right motor');
        this.appendDummyInput().appendField('%');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Set left and right motor power from -100% to +100%.');
      }
    };
    jsGen.forBlock['rover_drive_tank'] = function (block, generator) {
      const left = generator.valueToCode(block, 'LEFT', Order.NONE) || '50';
      const right = generator.valueToCode(block, 'RIGHT', Order.NONE) || '50';
      return wrapStep(block, `ctx.drive(${left}, ${right});`);
    };

    Blockly.Blocks['rover_move_dir'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('move')
          .appendField(new Blockly.FieldDropdown(DIRECTION_OPTIONS), 'DIR');
        this.appendValueInput('SPEED')
          .setCheck('Number')
          .appendField('at speed');
        this.appendDummyInput().appendField('%');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Start moving in the chosen direction until stopped.');
      }
    };
    jsGen.forBlock['rover_move_dir'] = function (block, generator) {
      const dir = JSON.stringify(block.getFieldValue('DIR'));
      const speed = generator.valueToCode(block, 'SPEED', Order.NONE) || '55';
      return wrapStep(block, `ctx.turn(${dir}, ${speed});`);
    };

    Blockly.Blocks['rover_move_for'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('move')
          .appendField(new Blockly.FieldDropdown(DIRECTION_OPTIONS), 'DIR');
        this.appendValueInput('SPEED')
          .setCheck('Number')
          .appendField('at');
        this.appendValueInput('SECONDS')
          .setCheck('Number')
          .appendField('% for');
        this.appendDummyInput().appendField('sec');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Move in a direction for a number of seconds, then stop.');
      }
    };
    jsGen.forBlock['rover_move_for'] = function (block, generator) {
      const dir = JSON.stringify(block.getFieldValue('DIR'));
      const speed = generator.valueToCode(block, 'SPEED', Order.NONE) || '55';
      const sec = generator.valueToCode(block, 'SECONDS', Order.NONE) || '0.6';
      return wrapStep(block, `ctx.turn(${dir}, ${speed});\nawait ctx.wait(${sec});\nctx.stopMotors();`);
    };

    Blockly.Blocks['rover_stop_motors'] = {
      init: function () {
        this.appendDummyInput().appendField('stop motors');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Smoothly stop the rover motors.');
      }
    };
    jsGen.forBlock['rover_stop_motors'] = function (block) {
      return wrapStep(block, 'ctx.stopMotors();');
    };

    Blockly.Blocks['rover_motor_port'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('run motor Port')
          .appendField(new Blockly.FieldDropdown([['A', 'A'], ['B', 'B']]), 'PORT');
        this.appendValueInput('POWER')
          .setCheck('Number')
          .appendField('at');
        this.appendDummyInput().appendField('%');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Spin ONLY Port A or Port B independently (great when Port B has a Tilt or Color sensor!).');
      }
    };
    jsGen.forBlock['rover_motor_port'] = function (block, generator) {
      const port = JSON.stringify(block.getFieldValue('PORT') || 'A');
      const pwr = generator.valueToCode(block, 'POWER', Order.NONE) || '50';
      return wrapStep(block, `ctx.runPortMotor(${port}, ${pwr});`);
    };

    Blockly.Blocks['rover_stop_port'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('stop motor Port')
          .appendField(new Blockly.FieldDropdown([['A', 'A'], ['B', 'B']]), 'PORT');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#389BFF');
        this.setTooltip('Stop ONLY Port A or Port B independently.');
      }
    };
    jsGen.forBlock['rover_stop_port'] = function (block) {
      const port = JSON.stringify(block.getFieldValue('PORT') || 'A');
      return wrapStep(block, `ctx.runPortMotor(${port}, 0);`);
    };

    // =========================================================================
    // LIGHT (LEGO SPIKE Purple #9966FF)
    // =========================================================================
    Blockly.Blocks['rover_set_led'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('set hub LED color')
          .appendField(new Blockly.FieldDropdown(COLOR_OPTIONS), 'COLOR');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#9966FF');
        this.setTooltip('Change the RGB light color on the LEGO WeDo 2.0 SmartHub.');
      }
    };
    jsGen.forBlock['rover_set_led'] = function (block) {
      const color = JSON.stringify(block.getFieldValue('COLOR'));
      return wrapStep(block, `ctx.setLed(${color});`);
    };

    // =========================================================================
    // SOUND (LEGO SPIKE / Scratch Magenta #CF63CF)
    // =========================================================================
    Blockly.Blocks['rover_play_sound'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('play sound')
          .appendField(new Blockly.FieldDropdown(getDynamicSoundOptions), 'SOUND');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#CF63CF');
        this.setTooltip('Play a built-in rover sound (siren, ta-daa, alarm) or your own recorded sound!');
      }
    };
    jsGen.forBlock['rover_play_sound'] = function (block) {
      const snd = JSON.stringify(block.getFieldValue('SOUND'));
      return wrapStep(block, `ctx.playSound(${snd});`);
    };

    Blockly.Blocks['rover_hub_buzzer'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('play WeDo hub note')
          .appendField(new Blockly.FieldDropdown(BUZZER_NOTE_OPTIONS), 'FREQ');
        this.appendValueInput('SEC')
          .setCheck('Number')
          .appendField('for');
        this.appendDummyInput().appendField('sec');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#CF63CF');
        this.setTooltip('Play a musical tone directly from the LEGO WeDo 2.0 SmartHub built-in piezo buzzer!');
      }
    };
    jsGen.forBlock['rover_hub_buzzer'] = function (block, generator) {
      const freq = Number(block.getFieldValue('FREQ') || 440);
      const sec = generator.valueToCode(block, 'SEC', Order.NONE) || '0.3';
      return wrapStep(block, `ctx.playHubBuzzer(${freq}, ${sec});\nawait ctx.wait(${sec});`);
    };

    Blockly.Blocks['rover_set_voice'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('set voice to')
          .appendField(new Blockly.FieldDropdown(VOICE_OPTIONS), 'VOICE');
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#CF63CF');
        this.setTooltip('Choose the rover speaking voice: Default, Female, or Rajesh (Indian accent)!');
      }
    };
    jsGen.forBlock['rover_set_voice'] = function (block) {
      const v = JSON.stringify(block.getFieldValue('VOICE'));
      return wrapStep(block, `ctx.setVoice(${v});`);
    };

    Blockly.Blocks['rover_say_text'] = {
      init: function () {
        this.appendValueInput('TEXT')
          .setCheck(null)
          .appendField('say');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#CF63CF');
        this.setTooltip('Make your rover speak text or any AI Vision value using the selected voice!');
      }
    };
    jsGen.forBlock['rover_say_text'] = function (block, generator) {
      const txt = generator.valueToCode(block, 'TEXT', Order.NONE) || '"Hello!"';
      return wrapStep(block, `ctx.say(${txt});`);
    };

    Blockly.Blocks['rover_say_voice'] = {
      init: function () {
        this.appendValueInput('TEXT')
          .setCheck(null)
          .appendField('say');
        this.appendDummyInput()
          .appendField('with voice')
          .appendField(new Blockly.FieldDropdown(VOICE_OPTIONS), 'VOICE');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#CF63CF');
        this.setTooltip('Speak a phrase directly as Default, Female, or Rajesh (Indian accent)!');
      }
    };
    jsGen.forBlock['rover_say_voice'] = function (block, generator) {
      const txt = generator.valueToCode(block, 'TEXT', Order.NONE) || '"Hello my friend!"';
      const v = JSON.stringify(block.getFieldValue('VOICE'));
      return wrapStep(block, `ctx.say(${txt}, ${v});`);
    };

    // =========================================================================
    // AI VISION SENSORS (Cyan / Teal #00B5D8 — supports Cam 1 & Cam 2!)
    // =========================================================================
    Blockly.Blocks['rover_see_object'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('see object')
          .appendField(new Blockly.FieldDropdown(getDynamicObjectOptions), 'OBJECT')
          .appendField('on')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True if the selected camera currently sees the chosen YOLO or Custom AI object.');
      }
    };
    jsGen.forBlock['rover_see_object'] = function (block) {
      const obj = JSON.stringify(block.getFieldValue('OBJECT'));
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.seesObject(${obj}, ${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_see_object_conf'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('see')
          .appendField(new Blockly.FieldDropdown(getDynamicObjectOptions), 'OBJECT')
          .appendField('on')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM')
          .appendField('confidence >')
          .appendField(new Blockly.FieldNumber(20, 1, 99, 1), 'PCT')
          .appendField('%');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True if the saved Teach AI or YOLO object confidence is greater than your chosen % (e.g. > 20%).');
      }
    };
    jsGen.forBlock['rover_see_object_conf'] = function (block) {
      const obj = JSON.stringify(block.getFieldValue('OBJECT'));
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      const pct = Number(block.getFieldValue('PCT') || 20);
      return [`ctx.seesObjectConf(${obj}, ${cam}, ${pct})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_object_confidence'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('confidence of')
          .appendField(new Blockly.FieldDropdown(getDynamicObjectOptions), 'OBJECT')
          .appendField('on')
          .appendField(new Blockly.FieldDropdown(CAM_ANY_OPTIONS), 'CAM')
          .appendField('(%)');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('Live AI confidence percentage (0..100%) for a custom or YOLO object on Cam 1, Cam 2, or Any Cam.');
      }
    };
    jsGen.forBlock['rover_object_confidence'] = function (block) {
      const obj = JSON.stringify(block.getFieldValue('OBJECT'));
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.getConfidence(${obj}, ${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_main_object'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('main object on')
          .appendField(new Blockly.FieldDropdown(CAM_SELECT_OPTIONS), 'CAM');
        this.setOutput(true, 'String');
        this.setColour('#00B5D8');
        this.setTooltip('Name of the primary object currently visible on Cam 1 or Cam 2.');
      }
    };
    jsGen.forBlock['rover_main_object'] = function (block) {
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.getMainObject(${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_qr_text'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('QR code on')
          .appendField(new Blockly.FieldDropdown(CAM_SELECT_OPTIONS), 'CAM');
        this.setOutput(true, 'String');
        this.setColour('#00B5D8');
        this.setTooltip('Decoded text from a visible QR road sign on Cam 1 or Cam 2.');
      }
    };
    jsGen.forBlock['rover_qr_text'] = function (block) {
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.getQrText(${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_target_x'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('target X (-100..100) on')
          .appendField(new Blockly.FieldDropdown(CAM_SELECT_OPTIONS), 'CAM');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('-100 = far left, 0 = dead center, +100 = far right.');
      }
    };
    jsGen.forBlock['rover_target_x'] = function (block) {
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.getTargetX(${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_target_size'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('target size (0..100) on')
          .appendField(new Blockly.FieldDropdown(CAM_SELECT_OPTIONS), 'CAM');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('Target width as a percentage of the camera frame (larger = closer).');
      }
    };
    jsGen.forBlock['rover_target_size'] = function (block) {
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      return [`ctx.getTargetSize(${cam})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_connected'] = {
      init: function () {
        this.appendDummyInput().appendField('rover connected?');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True when the LEGO WeDo 2.0 SmartHub is connected over Bluetooth.');
      }
    };
    jsGen.forBlock['rover_connected'] = function () {
      return ['ctx.isRoverConnected()', Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_key_pressed'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('key')
          .appendField(new Blockly.FieldDropdown(KEY_OPTIONS), 'KEY')
          .appendField('pressed?');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True while this keyboard key is held down!');
      }
    };
    jsGen.forBlock['rover_key_pressed'] = function (block) {
      const k = JSON.stringify(block.getFieldValue('KEY') || 'space');
      return [`ctx.isKeyPressed(${k})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_gamepad_btn_pressed'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('gamepad')
          .appendField(new Blockly.FieldDropdown(GAMEPAD_BTN_OPTIONS), 'BTN')
          .appendField('pressed?');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True while this button is held on your Xbox / USB gamepad.');
      }
    };
    jsGen.forBlock['rover_gamepad_btn_pressed'] = function (block) {
      const b = JSON.stringify(block.getFieldValue('BTN') || 'a');
      return [`ctx.isGamepadButton(${b})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_gamepad_axis'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('gamepad')
          .appendField(new Blockly.FieldDropdown(GAMEPAD_AXIS_OPTIONS), 'AXIS');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('Stick value (-100..100) or trigger value (0..100) from your Xbox / USB gamepad.');
      }
    };
    jsGen.forBlock['rover_gamepad_axis'] = function (block) {
      const ax = JSON.stringify(block.getFieldValue('AXIS') || 'ly');
      return [`ctx.getGamepadAxis(${ax})`, Order.FUNCTION_CALL];
    };

    // --- LEGO WeDo 2.0 Hardware Sensors & Color Detection ---
    Blockly.Blocks['rover_wedo_distance'] = {
      init: function () {
        this.appendDummyInput().appendField('WeDo distance (0..10)');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('Distance from LEGO WeDo 2.0 Motion/Distance Sensor (0 = very close, 10 = far/clear).');
      }
    };
    jsGen.forBlock['rover_wedo_distance'] = function () {
      return ['ctx.getWeDoDistance()', Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_wedo_tilt_dir'] = {
      init: function () {
        this.appendDummyInput().appendField('WeDo tilt direction');
        this.setOutput(true, 'String');
        this.setColour('#00B5D8');
        this.setTooltip('Direction from LEGO WeDo 2.0 Tilt Sensor: flat, forward, backward, left, or right.');
      }
    };
    jsGen.forBlock['rover_wedo_tilt_dir'] = function () {
      return ['ctx.getWeDoTiltDir()', Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_wedo_tilt_angle'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('WeDo tilt')
          .appendField(new Blockly.FieldDropdown([['X', 'x'], ['Y', 'y']]), 'AXIS')
          .appendField('angle');
        this.setOutput(true, 'Number');
        this.setColour('#00B5D8');
        this.setTooltip('Tilt angle (-45 to +45 degrees) from the LEGO WeDo 2.0 Tilt Sensor.');
      }
    };
    jsGen.forBlock['rover_wedo_tilt_angle'] = function (block) {
      const ax = JSON.stringify(block.getFieldValue('AXIS') || 'x');
      return [`ctx.getWeDoTiltAngle(${ax})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_hub_button'] = {
      init: function () {
        this.appendDummyInput().appendField('WeDo hub button pressed?');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True while the physical green button on the LEGO WeDo 2.0 SmartHub is pressed.');
      }
    };
    jsGen.forBlock['rover_hub_button'] = function () {
      return ['ctx.isHubButtonPressed()', Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_detected_color'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('color on')
          .appendField(new Blockly.FieldDropdown(() => getDynamicColorSourceOptions(false)), 'SRC');
        this.setOutput(true, 'String');
        this.setColour('#00B5D8');
        this.setTooltip('Dominant color name (red, green, blue, yellow, orange, purple, white, black) at camera or hub port sensor.');
      }
    };
    jsGen.forBlock['rover_detected_color'] = function (block) {
      const src = JSON.stringify(block.getFieldValue('SRC') || 'cam1');
      return [`ctx.getDetectedColor(${src})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_sees_color'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('sees color')
          .appendField(new Blockly.FieldDropdown(DETECT_COLOR_OPTIONS), 'COLOR')
          .appendField('on')
          .appendField(new Blockly.FieldDropdown(() => getDynamicColorSourceOptions(true)), 'SRC')
          .appendField('?');
        this.setOutput(true, 'Boolean');
        this.setColour('#00B5D8');
        this.setTooltip('True when the chosen color is detected by a camera crosshair or hardware hub port color sensor.');
      }
    };
    jsGen.forBlock['rover_sees_color'] = function (block) {
      const col = JSON.stringify(block.getFieldValue('COLOR') || 'red');
      const src = JSON.stringify(block.getFieldValue('SRC') || 'cam1');
      return [`ctx.seesColor(${col}, ${src})`, Order.FUNCTION_CALL];
    };

    Blockly.Blocks['rover_take_photo'] = {
      init: function () {
        this.appendDummyInput()
          .appendField('take photo on')
          .appendField(new Blockly.FieldDropdown(CAM_SELECT_OPTIONS), 'CAM')
          .appendField('label');
        this.appendValueInput('LABEL').setCheck(null);
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#00B5D8');
        this.setTooltip('Saves a date & time stamped photo into ai-rover-studio/photos/ (with anti-spam cooldown)!');
      }
    };
    jsGen.forBlock['rover_take_photo'] = function (block, generator) {
      const cam = JSON.stringify(block.getFieldValue('CAM') || 'cam1');
      const lbl = generator.valueToCode(block, 'LABEL', Order.NONE) || '"caught_mess"';
      return wrapStep(block, `await ctx.takePhoto(${cam}, ${lbl});`);
    };

    // =========================================================================
    // CONTROL (LEGO SPIKE Orange #FFAB19)
    // =========================================================================
    Blockly.Blocks['rover_wait_sec'] = {
      init: function () {
        this.appendValueInput('SECONDS')
          .setCheck('Number')
          .appendField('wait');
        this.appendDummyInput().appendField('seconds');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Pause this script for the specified number of seconds.');
      }
    };
    jsGen.forBlock['rover_wait_sec'] = function (block, generator) {
      const sec = generator.valueToCode(block, 'SECONDS', Order.NONE) || '1';
      return wrapStep(block, `await ctx.wait(${sec});`);
    };

    Blockly.Blocks['rover_forever'] = {
      init: function () {
        this.appendDummyInput().appendField('forever');
        this.appendStatementInput('DO').setCheck(null);
        this.setPreviousStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Repeat the blocks inside until you press STOP.');
      }
    };
    jsGen.forBlock['rover_forever'] = function (block, generator) {
      const body = generator.statementToCode(block, 'DO');
      return wrapStep(block, `while (!ctx.stopped) {\n${body}\n  await ctx.tick();\n}`);
    };

    Blockly.Blocks['rover_repeat'] = {
      init: function () {
        this.appendValueInput('TIMES')
          .setCheck('Number')
          .appendField('repeat');
        this.appendDummyInput().appendField('times');
        this.appendStatementInput('DO').setCheck(null);
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Repeat the blocks inside a fixed number of times.');
      }
    };
    jsGen.forBlock['rover_repeat'] = function (block, generator) {
      const times = generator.valueToCode(block, 'TIMES', Order.NONE) || '4';
      const body = generator.statementToCode(block, 'DO');
      return wrapStep(
        block,
        `for (let _i = 0; _i < Math.max(0, Math.round(Number(${times}) || 0)); _i++) {\n  ctx.checkStop();\n${body}\n  await ctx.tick();\n}`
      );
    };

    Blockly.Blocks['rover_wait_until'] = {
      init: function () {
        this.appendValueInput('COND')
          .setCheck('Boolean')
          .appendField('wait until');
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Wait until the condition becomes true.');
      }
    };
    jsGen.forBlock['rover_wait_until'] = function (block, generator) {
      const cond = generator.valueToCode(block, 'COND', Order.NONE) || 'false';
      return wrapStep(block, `while (!(${cond})) {\n  await ctx.tick();\n}`);
    };

    Blockly.Blocks['rover_if'] = {
      init: function () {
        this.appendValueInput('COND')
          .setCheck('Boolean')
          .appendField('if');
        this.appendDummyInput().appendField('then');
        this.appendStatementInput('DO').setCheck(null);
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Run the blocks inside if the condition is true.');
      }
    };
    jsGen.forBlock['rover_if'] = function (block, generator) {
      const cond = generator.valueToCode(block, 'COND', Order.NONE) || 'false';
      const body = generator.statementToCode(block, 'DO');
      return wrapStep(block, `if (${cond}) {\n${body}\n}`);
    };

    Blockly.Blocks['rover_if_else'] = {
      init: function () {
        this.appendValueInput('COND')
          .setCheck('Boolean')
          .appendField('if');
        this.appendDummyInput().appendField('then');
        this.appendStatementInput('DO').setCheck(null);
        this.appendDummyInput().appendField('else');
        this.appendStatementInput('ELSE').setCheck(null);
        this.setInputsInline(true);
        this.setPreviousStatement(true, null);
        this.setNextStatement(true, null);
        this.setColour('#FFAB19');
        this.setTooltip('Run the first group if true, otherwise run the else group.');
      }
    };
    jsGen.forBlock['rover_if_else'] = function (block, generator) {
      const cond = generator.valueToCode(block, 'COND', Order.NONE) || 'false';
      const bodyDo = generator.statementToCode(block, 'DO');
      const bodyElse = generator.statementToCode(block, 'ELSE');
      return wrapStep(block, `if (${cond}) {\n${bodyDo}\n} else {\n${bodyElse}\n}`);
    };
  }

  // Authentic LEGO SPIKE Word Blocks category layout
  const ROVER_TOOLBOX = {
    kind: 'categoryToolbox',
    contents: [
      {
        kind: 'category',
        name: 'Motors',
        colour: '#389BFF',
        contents: [
          { kind: 'block', type: 'rover_select_robot' },
          {
            kind: 'block',
            type: 'rover_move_dir',
            inputs: { SPEED: { shadow: { type: 'math_number', fields: { NUM: 55 } } } }
          },
          {
            kind: 'block',
            type: 'rover_move_for',
            inputs: {
              SPEED: { shadow: { type: 'math_number', fields: { NUM: 55 } } },
              SECONDS: { shadow: { type: 'math_number', fields: { NUM: 0.6 } } }
            }
          },
          {
            kind: 'block',
            type: 'rover_drive_tank',
            inputs: {
              LEFT: { shadow: { type: 'math_number', fields: { NUM: 50 } } },
              RIGHT: { shadow: { type: 'math_number', fields: { NUM: 50 } } }
            }
          },
          {
            kind: 'block',
            type: 'rover_motor_port',
            inputs: { POWER: { shadow: { type: 'math_number', fields: { NUM: 60 } } } }
          },
          { kind: 'block', type: 'rover_stop_port' },
          { kind: 'block', type: 'rover_stop_motors' },
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          }
        ]
      },
      {
        kind: 'category',
        name: 'Light',
        colour: '#9966FF',
        contents: [
          { kind: 'block', type: 'rover_set_led' }
        ]
      },
      {
        kind: 'category',
        name: 'Sound',
        colour: '#CF63CF',
        contents: [
          { kind: 'block', type: 'rover_play_sound' },
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          },
          {
            kind: 'block',
            type: 'rover_hub_buzzer',
            inputs: { SEC: { shadow: { type: 'math_number', fields: { NUM: 0.3 } } } }
          },
          { kind: 'block', type: 'rover_set_voice' },
          {
            kind: 'block',
            type: 'rover_say_text',
            inputs: { TEXT: { shadow: { type: 'text', fields: { TEXT: 'Target acquired!' } } } }
          },
          {
            kind: 'block',
            type: 'rover_say_voice',
            fields: { VOICE: 'rajesh' },
            inputs: { TEXT: { shadow: { type: 'text', fields: { TEXT: 'Hello my friend, I am Rajesh!' } } } }
          }
        ]
      },
      {
        kind: 'category',
        name: 'AI Vision',
        colour: '#00B5D8',
        contents: [
          { kind: 'block', type: 'rover_see_object' },
          { kind: 'block', type: 'rover_see_object_conf' },
          {
            kind: 'block',
            type: 'rover_take_photo',
            inputs: { LABEL: { shadow: { type: 'text', fields: { TEXT: 'caught_mess' } } } }
          },
          { kind: 'block', type: 'rover_object_confidence' },
          { kind: 'block', type: 'rover_main_object' },
          { kind: 'block', type: 'rover_qr_text' },
          { kind: 'block', type: 'rover_target_x' },
          { kind: 'block', type: 'rover_target_size' },
          { kind: 'block', type: 'rover_sees_color' },
          { kind: 'block', type: 'rover_detected_color' },
          { kind: 'block', type: 'rover_wedo_distance' },
          { kind: 'block', type: 'rover_wedo_tilt_dir' },
          { kind: 'block', type: 'rover_wedo_tilt_angle' },
          { kind: 'block', type: 'rover_hub_button' },
          { kind: 'block', type: 'rover_connected' },
          { kind: 'block', type: 'rover_key_pressed' },
          { kind: 'block', type: 'rover_gamepad_btn_pressed' },
          { kind: 'block', type: 'rover_gamepad_axis' }
        ]
      },
      {
        kind: 'category',
        name: 'Events',
        colour: '#FFBF00',
        contents: [
          { kind: 'block', type: 'rover_when_play' },
          { kind: 'block', type: 'rover_when_gamepad_btn' },
          { kind: 'block', type: 'rover_when_key' },
          { kind: 'label', text: '── Camera AI Events ──' },
          { kind: 'block', type: 'rover_when_see_object' },
          { kind: 'block', type: 'rover_when_object_conf' },
          { kind: 'block', type: 'rover_when_qr' },
          { kind: 'block', type: 'rover_when_color' },
          { kind: 'label', text: '── Hub Port Peripherals ──' },
          { kind: 'block', type: 'rover_when_hub_peripheral' },
          { kind: 'block', type: 'rover_when_distance_lt' },
          { kind: 'block', type: 'rover_when_tilt' },
          { kind: 'block', type: 'rover_when_hub_button' }
        ]
      },
      {
        kind: 'category',
        name: 'Control',
        colour: '#FFAB19',
        contents: [
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          },
          { kind: 'block', type: 'rover_forever' },
          {
            kind: 'block',
            type: 'rover_repeat',
            inputs: { TIMES: { shadow: { type: 'math_number', fields: { NUM: 4 } } } }
          },
          { kind: 'block', type: 'rover_wait_until' },
          { kind: 'block', type: 'rover_if' },
          { kind: 'block', type: 'rover_if_else' }
        ]
      },
      {
        kind: 'category',
        name: 'Operators',
        colour: '#40BF4A',
        contents: [
          {
            kind: 'block',
            type: 'logic_compare',
            fields: { OP: 'EQ' },
            inputs: {
              A: { shadow: { type: 'text', fields: { TEXT: '' } } },
              B: { shadow: { type: 'text', fields: { TEXT: 'STOP' } } }
            }
          },
          {
            kind: 'block',
            type: 'logic_compare',
            fields: { OP: 'GT' },
            inputs: {
              A: { shadow: { type: 'math_number', fields: { NUM: 0 } } },
              B: { shadow: { type: 'math_number', fields: { NUM: 40 } } }
            }
          },
          {
            kind: 'block',
            type: 'logic_compare',
            fields: { OP: 'LT' },
            inputs: {
              A: { shadow: { type: 'math_number', fields: { NUM: 0 } } },
              B: { shadow: { type: 'math_number', fields: { NUM: -15 } } }
            }
          },
          {
            kind: 'block',
            type: 'math_arithmetic',
            fields: { OP: 'ADD' },
            inputs: {
              A: { shadow: { type: 'math_number', fields: { NUM: 50 } } },
              B: { shadow: { type: 'math_number', fields: { NUM: 10 } } }
            }
          },
          {
            kind: 'block',
            type: 'math_arithmetic',
            fields: { OP: 'MINUS' },
            inputs: {
              A: { shadow: { type: 'math_number', fields: { NUM: 50 } } },
              B: { shadow: { type: 'math_number', fields: { NUM: 10 } } }
            }
          },
          {
            kind: 'block',
            type: 'math_arithmetic',
            fields: { OP: 'MULTIPLY' },
            inputs: {
              A: { shadow: { type: 'math_number', fields: { NUM: 1 } } },
              B: { shadow: { type: 'math_number', fields: { NUM: 0.4 } } }
            }
          },
          { kind: 'block', type: 'logic_operation' },
          { kind: 'block', type: 'logic_negate' },
          { kind: 'block', type: 'math_number', fields: { NUM: 50 } },
          { kind: 'block', type: 'text', fields: { TEXT: 'STOP' } }
        ]
      },
      {
        kind: 'category',
        name: 'Variables',
        colour: '#FF8C1A',
        custom: 'VARIABLE'
      }
    ]
  };

  // Simplified Starter palette (hides advanced math/variables until switched to Pro!)
  const ROVER_STARTER_TOOLBOX = {
    kind: 'categoryToolbox',
    contents: [
      {
        kind: 'category',
        name: 'Motors',
        colour: '#389BFF',
        contents: [
          {
            kind: 'block',
            type: 'rover_move_dir',
            inputs: { SPEED: { shadow: { type: 'math_number', fields: { NUM: 55 } } } }
          },
          {
            kind: 'block',
            type: 'rover_move_for',
            inputs: {
              SPEED: { shadow: { type: 'math_number', fields: { NUM: 55 } } },
              SECONDS: { shadow: { type: 'math_number', fields: { NUM: 0.6 } } }
            }
          },
          {
            kind: 'block',
            type: 'rover_motor_port',
            inputs: { POWER: { shadow: { type: 'math_number', fields: { NUM: 60 } } } }
          },
          { kind: 'block', type: 'rover_stop_port' },
          { kind: 'block', type: 'rover_stop_motors' },
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          }
        ]
      },
      {
        kind: 'category',
        name: 'Light',
        colour: '#9966FF',
        contents: [{ kind: 'block', type: 'rover_set_led' }]
      },
      {
        kind: 'category',
        name: 'Sound',
        colour: '#CF63CF',
        contents: [
          { kind: 'block', type: 'rover_play_sound' },
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          },
          {
            kind: 'block',
            type: 'rover_say_text',
            inputs: { TEXT: { shadow: { type: 'text', fields: { TEXT: 'Target acquired!' } } } }
          },
          { kind: 'block', type: 'rover_set_voice' }
        ]
      },
      {
        kind: 'category',
        name: 'AI Vision',
        colour: '#00B5D8',
        contents: [
          { kind: 'block', type: 'rover_see_object' },
          { kind: 'block', type: 'rover_see_object_conf' },
          {
            kind: 'block',
            type: 'rover_take_photo',
            inputs: { LABEL: { shadow: { type: 'text', fields: { TEXT: 'caught_mess' } } } }
          },
          { kind: 'block', type: 'rover_sees_color' },
          { kind: 'block', type: 'rover_wedo_distance' },
          { kind: 'block', type: 'rover_wedo_tilt_dir' },
          { kind: 'block', type: 'rover_hub_button' }
        ]
      },
      {
        kind: 'category',
        name: 'Events',
        colour: '#FFBF00',
        contents: [
          { kind: 'block', type: 'rover_when_play' },
          { kind: 'block', type: 'rover_when_gamepad_btn' },
          { kind: 'block', type: 'rover_when_key' },
          { kind: 'label', text: '── Camera AI Events ──' },
          { kind: 'block', type: 'rover_when_see_object' },
          { kind: 'block', type: 'rover_when_object_conf' },
          { kind: 'block', type: 'rover_when_qr' },
          { kind: 'block', type: 'rover_when_color' },
          { kind: 'label', text: '── Hub Port Peripherals ──' },
          { kind: 'block', type: 'rover_when_hub_peripheral' },
          { kind: 'block', type: 'rover_when_distance_lt' },
          { kind: 'block', type: 'rover_when_tilt' },
          { kind: 'block', type: 'rover_when_hub_button' }
        ]
      },
      {
        kind: 'category',
        name: 'Control',
        colour: '#FFAB19',
        contents: [
          {
            kind: 'block',
            type: 'rover_wait_sec',
            inputs: { SECONDS: { shadow: { type: 'math_number', fields: { NUM: 1 } } } }
          },
          { kind: 'block', type: 'rover_forever' },
          {
            kind: 'block',
            type: 'rover_repeat',
            inputs: { TIMES: { shadow: { type: 'math_number', fields: { NUM: 4 } } } }
          },
          { kind: 'block', type: 'rover_wait_until' },
          { kind: 'block', type: 'rover_if' },
          { kind: 'block', type: 'rover_if_else' }
        ]
      }
    ]
  };

  function getToolbox(level) {
    return String(level || 'pro').toLowerCase() === 'starter' ? ROVER_STARTER_TOOLBOX : ROVER_TOOLBOX;
  }

  global.RoverBlocks = {
    register: registerRoverBlocks,
    setCustomClasses: setCustomClasses,
    setCustomSounds: setCustomSounds,
    setHubPorts: setHubPorts,
    getDynamicSoundOptions: getDynamicSoundOptions,
    getToolbox: getToolbox,
    toolbox: ROVER_TOOLBOX
  };
})(window);
