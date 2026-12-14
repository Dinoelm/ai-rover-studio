/**
 * AI-Rover Studio — 6 Ready-to-Run STEM Missions (including Guard Rover & Custom Teachable AI).
 */
(function (global) {
  'use strict';

  const num = (val) => ({ block: { type: 'math_number', fields: { NUM: val } } });
  const txt = (val) => ({ block: { type: 'text', fields: { TEXT: val } } });

  const eqQr = (code) => ({
    block: {
      type: 'logic_compare',
      fields: { OP: 'EQ' },
      inputs: {
        A: { block: { type: 'rover_qr_text' } },
        B: txt(code)
      }
    }
  });

  const cmp = (op, leftBlock, rightVal) => ({
    block: {
      type: 'logic_compare',
      fields: { OP: op },
      inputs: {
        A: { block: leftBlock },
        B: num(rightVal)
      }
    }
  });

  const setLed = (color, next) => ({
    type: 'rover_set_led',
    fields: { COLOR: color },
    ...(next ? { next: { block: next } } : {})
  });

  const playSound = (sound, next) => ({
    type: 'rover_play_sound',
    fields: { SOUND: sound },
    ...(next ? { next: { block: next } } : {})
  });

  const sayText = (text, next) => ({
    type: 'rover_say_text',
    inputs: { TEXT: txt(text) },
    ...(next ? { next: { block: next } } : {})
  });

  const moveDir = (dir, speed, next) => ({
    type: 'rover_move_dir',
    fields: { DIR: dir },
    inputs: { SPEED: num(speed) },
    ...(next ? { next: { block: next } } : {})
  });

  const moveFor = (dir, speed, sec, next) => ({
    type: 'rover_move_for',
    fields: { DIR: dir },
    inputs: { SPEED: num(speed), SECONDS: num(sec) },
    ...(next ? { next: { block: next } } : {})
  });

  const stopMotors = (next) => ({
    type: 'rover_stop_motors',
    ...(next ? { next: { block: next } } : {})
  });

  const driveTank = (leftInput, rightInput, next) => ({
    type: 'rover_drive_tank',
    inputs: { LEFT: leftInput, RIGHT: rightInput },
    ...(next ? { next: { block: next } } : {})
  });

  const waitSec = (sec, next) => ({
    type: 'rover_wait_sec',
    inputs: { SECONDS: num(sec) },
    ...(next ? { next: { block: next } } : {})
  });

  const wrapProgram = (firstBlock) => ({
    blocks: {
      languageVersion: 0,
      blocks: [
        {
          type: 'rover_when_play',
          x: 40,
          y: 36,
          next: { block: firstBlock }
        }
      ]
    }
  });

  // Mission 1: Drive forward until STOP QR sign appears, then brake + alarm + red LED
  const mission1_stop = wrapProgram(
    setLed('green',
      moveDir('forward', 50, {
        type: 'rover_wait_until',
        inputs: { COND: eqQr('STOP') },
        next: {
          block: stopMotors(
            setLed('red',
              playSound('horn',
                sayText('Stop sign detected!')
              )
            )
          )
        }
      })
    )
  );

  // Mission 2: Full QR Road-Sign Track (STOP / LEFT / RIGHT / TURBO / FORWARD)
  const mission2_qr_track = wrapProgram({
    type: 'rover_forever',
    inputs: {
      DO: {
        block: {
          type: 'rover_if_else',
          inputs: {
            COND: eqQr('STOP'),
            DO: { block: stopMotors(setLed('red', playSound('beep'))) },
            ELSE: {
              block: {
                type: 'rover_if_else',
                inputs: {
                  COND: eqQr('LEFT'),
                  DO: {
                    block: setLed('yellow',
                      moveDir('left', 55,
                        waitSec(0.6,
                          moveDir('forward', 50)
                        )
                      )
                    )
                  },
                  ELSE: {
                    block: {
                      type: 'rover_if_else',
                      inputs: {
                        COND: eqQr('RIGHT'),
                        DO: {
                          block: setLed('yellow',
                            moveDir('right', 55,
                              waitSec(0.6,
                                moveDir('forward', 50)
                              )
                            )
                          )
                        },
                        ELSE: {
                          block: {
                            type: 'rover_if_else',
                            inputs: {
                              COND: eqQr('TURBO'),
                              DO: {
                                block: setLed('blue', playSound('laser', moveDir('forward', 80)))
                              },
                              ELSE: {
                                block: {
                                  type: 'rover_if',
                                  inputs: {
                                    COND: eqQr('FORWARD'),
                                    DO: {
                                      block: setLed('green', moveDir('forward', 50))
                                    }
                                  }
                                }
                              }
                            }
                          }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  });

  // Mission 3: Smart Autopilot — 3-zone steering chasing a sports ball (or switch dropdown to your custom AI!)
  const mission3_autopilot = wrapProgram({
    type: 'rover_forever',
    inputs: {
      DO: {
        block: {
          type: 'rover_if_else',
          inputs: {
            COND: {
              block: { type: 'rover_see_object', fields: { OBJECT: 'sports ball' } }
            },
            DO: {
              block: setLed('green', {
                type: 'rover_if_else',
                inputs: {
                  COND: cmp('GT', { type: 'rover_target_size' }, 40),
                  DO: { block: stopMotors(playSound('victory')) },
                  ELSE: {
                    block: {
                      type: 'rover_if_else',
                      inputs: {
                        COND: cmp('LT', { type: 'rover_target_x' }, -15),
                        DO: { block: driveTank(num(25), num(60)) },
                        ELSE: {
                          block: {
                            type: 'rover_if_else',
                            inputs: {
                              COND: cmp('GT', { type: 'rover_target_x' }, 15),
                              DO: { block: driveTank(num(60), num(25)) },
                              ELSE: { block: driveTank(num(55), num(55)) }
                            }
                          }
                        }
                      }
                    }
                  }
                }
              })
            },
            ELSE: {
              block: stopMotors(setLed('blue'))
            }
          }
        }
      }
    }
  });

  // Mission 3 PRO: Smooth Proportional Steering (P-Controller: 50 + X*0.4 / 50 - X*0.4)
  const steerTerm = () => ({
    block: {
      type: 'math_arithmetic',
      fields: { OP: 'MULTIPLY' },
      inputs: {
        A: { block: { type: 'rover_target_x' } },
        B: num(0.4)
      }
    }
  });

  const mission3_pro = wrapProgram({
    type: 'rover_forever',
    inputs: {
      DO: {
        block: {
          type: 'rover_if_else',
          inputs: {
            COND: {
              block: { type: 'rover_see_object', fields: { OBJECT: 'sports ball' } }
            },
            DO: {
              block: setLed('green', {
                type: 'rover_if_else',
                inputs: {
                  COND: cmp('GT', { type: 'rover_target_size' }, 40),
                  DO: { block: stopMotors() },
                  ELSE: {
                    block: driveTank(
                      {
                        block: {
                          type: 'math_arithmetic',
                          fields: { OP: 'ADD' },
                          inputs: { A: num(50), B: steerTerm() }
                        }
                      },
                      {
                        block: {
                          type: 'math_arithmetic',
                          fields: { OP: 'MINUS' },
                          inputs: { A: num(50), B: steerTerm() }
                        }
                      }
                    )
                  }
                }
              })
            },
            ELSE: {
              block: stopMotors(setLed('blue'))
            }
          }
        }
      }
    }
  });

  // Mission 4: Guard Rover — stays alert; if it spots an intruder ("person"), sounds alarm, flashes red & spins!
  const mission4_guard = wrapProgram(
    setLed('blue',
      sayText('Guard mode activated.', {
        type: 'rover_forever',
        inputs: {
          DO: {
            block: {
              type: 'rover_if_else',
              inputs: {
                COND: { block: { type: 'rover_see_object', fields: { OBJECT: 'person' } } },
                DO: {
                  block: setLed('red',
                    playSound('alarm',
                      sayText('Intruder alert!',
                        moveFor('left', 65, 0.5,
                          moveFor('right', 65, 0.5)
                        )
                      )
                    )
                  )
                },
                ELSE: {
                  block: setLed('blue', stopMotors())
                }
              }
            }
          }
        }
      })
    )
  );

  // Mission 5: Friend or Foe — uses student-trained objects (swap dropdowns after using Teach AI!)
  const mission5_teach_ai = wrapProgram({
    type: 'rover_forever',
    inputs: {
      DO: {
        block: {
          type: 'rover_if_else',
          inputs: {
            COND: { block: { type: 'rover_see_object', fields: { OBJECT: 'cat' } } },
            DO: {
              block: setLed('green',
                playSound('victory',
                  sayText('Hello friend!',
                    moveFor('forward', 50, 0.7)
                  )
                )
              )
            },
            ELSE: {
              block: {
                type: 'rover_if_else',
                inputs: {
                  COND: { block: { type: 'rover_see_object', fields: { OBJECT: 'cup' } } },
                  DO: {
                    block: setLed('red',
                      playSound('alarm',
                        moveFor('backward', 55, 0.7)
                      )
                    )
                  },
                  ELSE: {
                    block: stopMotors(setLed('blue'))
                  }
                }
              }
            }
          }
        }
      }
    }
  });

  // Mission 6: Dual-Camera Relay (Cam 1 triggers Female + Ta-daa, Cam 2 triggers Rajesh + Siren!)
  const mission6_dual_cam = {
    blocks: {
      languageVersion: 0,
      blocks: [
        {
          type: 'rover_when_see_object',
          x: 40,
          y: 36,
          fields: { CAM: 'cam1', OBJECT: 'cup' },
          next: {
            block: setLed('green',
              playSound('tada', {
                type: 'rover_say_voice',
                fields: { VOICE: 'female' },
                inputs: { TEXT: txt('Camera One spotted the target!') }
              })
            )
          }
        },
        {
          type: 'rover_when_see_object',
          x: 40,
          y: 230,
          fields: { CAM: 'cam2', OBJECT: 'cup' },
          next: {
            block: setLed('yellow',
              playSound('siren', {
                type: 'rover_say_voice',
                fields: { VOICE: 'rajesh' },
                inputs: { TEXT: txt('Aha! Now Camera Two sees it, my friend!') }
              })
            )
          }
        }
      ]
    }
  };

  // Mission 7: Room Mess Inspector (Auto-Photo with Date & Time + Fail Trombone + Cartoon Bunny!)
  const mission7_mess_inspector = {
    blocks: {
      languageVersion: 0,
      blocks: [
        {
          type: 'rover_when_see_object',
          x: 40,
          y: 36,
          fields: { CAM: 'cam1', OBJECT: 'cup' },
          next: {
            block: setLed('red', {
              type: 'rover_take_photo',
              fields: { CAM: 'cam1' },
              inputs: { LABEL: txt('caught_mess') },
              next: {
                block: playSound('sad_trombone', {
                  type: 'rover_say_voice',
                  fields: { VOICE: 'bunny' },
                  inputs: { TEXT: txt("Eh, what's up doc? Caught your mess on camera! Penalty time!") }
                })
              }
            })
          }
        }
      ]
    }
  };

  global.RoverMissions = {
    mission1_stop,
    mission2_qr_track,
    mission3_autopilot,
    mission3_pro,
    mission4_guard,
    mission5_teach_ai,
    mission6_dual_cam,
    mission7_mess_inspector
  };
})(window);
