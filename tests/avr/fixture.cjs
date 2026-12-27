// SPDX-License-Identifier: GPL-2.0-only
// Exercise the compiled sketch on an isolated 16 MHz ATmega328P model.
const avr = require("avr8js");
const fs = require("node:fs");
const assert = require("node:assert/strict");

const flash = new Uint16Array(16384);
new Uint8Array(flash.buffer).set(fs.readFileSync(process.argv[2]));
const cpu = new avr.CPU(flash);
const clock = 16000000;
const uart = new avr.AVRUSART(cpu, avr.usart0Config, clock);
for (const n of [0, 1, 2]) new avr.AVRTimer(cpu, avr["timer" + n + "Config"]);
const [b, c, d] = ["B", "C", "D"].map(
  name => new avr.AVRIOPort(cpu, avr["port" + name + "Config"])
);
const adc = new avr.AVRADC(cpu, avr.adcConfig);
let lines = [];
uart.onLineTransmit = line => lines.push(line.trim());

function step(cycles) {
  const end = cpu.cycles + cycles;
  while (cpu.cycles < end) {
    avr.avrInstruction(cpu);
    cpu.tick();
  }
}

function frame(request) {
  lines = [];
  for (const ch of request + "\n") {
    assert(!uart.rxBusy);
    uart.writeByte(ch.charCodeAt(0));
    step(4600);
  }
  step(145000);
  const answers = lines.filter(line => line !== "OPIO1 READY");
  assert.equal(answers.length, 1, request + " got " + lines);
  return answers[0];
}

function send(op, number, value = 0, expected = value) {
  const prefix = ["OPIO1", op, number].join(" ") + " ";
  const reply = frame(prefix + value);
  assert(reply.startsWith(prefix), reply);
  const result = reply.slice(prefix.length);
  assert.match(result, /^\d+$/);
  if (expected !== null) assert.equal(Number(result), expected);
  return Number(result);
}

function pin(n) {
  if (n < 8) return d.pinState(n);
  if (n < 14) return b.pinState(n - 8);
  return c.pinState(n - 14);
}

step(clock * 0.7);
assert(lines.includes("OPIO1 READY"));
assert(Math.abs(uart.baudRate / 57600 - 1) < 0.025);
for (const n of [0, 1, 18, 19, 20, 31, 128]) {
  assert.equal(frame("OPIO1 W " + n + " 1"), "OPIO1 ERROR");
}
for (const request of ["P 8 7", "W 2 2", "W 2 1XXXX", "W 3 1".padEnd(32)]) {
  assert.equal(frame("OPIO1 " + request), "OPIO1 ERROR");
}
for (let n = 2; n <= 17; n++) {
  assert.equal(pin(n), avr.PinState.Input);
  send("W", n, 1);
  assert.equal(pin(n), avr.PinState.High);
  send("R", n, 0, 1);
  send("W", n, 0);
  assert.equal(pin(n), avr.PinState.Low);
  send("R", n, 0, 0);
  send("U", n);
  assert.equal(pin(n), avr.PinState.InputPullUp);
  send("I", n);
  assert.equal(pin(n), avr.PinState.Input);
}
console.log("D2-D13 and A0-A3 input, pull-up and outputs passed");
for (let i = 0; i < 4; i++) {
  adc.channelValues[i] = i + 1;
  const code = send("A", 14 + i, 0, null);
  assert(Math.abs(code - (i + 1) * 1023 / 5) < 2);
}
console.log("ADC samples passed at 1, 2, 3 and 4 V");
for (const n of [3, 5, 6, 9, 10, 11]) {
  for (const value of [48, 100, 199]) {
    send("P", n, value);
    step(140000);
    // Reading PINx must leave the hardware timer connected.
    assert([0, 1].includes(send("R", n, 0, null)));
    let high = 0;
    for (let i = 0; i < 6500; i++) {
      step(199);
      if (pin(n) === avr.PinState.High) high++;
    }
    const duty = high / 6500;
    assert(Math.abs(duty - value / 255) < 0.016, "D" + n + " duty " + duty);
  }
  send("I", n);
  assert.equal(pin(n), avr.PinState.Input);
}
console.log("Six PWM channels passed three duty settings each");
