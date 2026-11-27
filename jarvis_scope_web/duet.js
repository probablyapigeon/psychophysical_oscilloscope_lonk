"use strict";

const duetNotes = [];
const duetColors = ["#83efa4", "#9bdfff"];
let musicCursor = 0;
let recentMusic = [];
let lastMelody = null;
let musicPolling = false;

function renderPhrase(event) {
  const color = duetColors[event.voice];
  const chord = event.kind === "room";
  const duration = chord ? 1.65 : 0.62;
  const delay = event.delay || 0;
  const baseTime = performance.now();
  event.notes.forEach((midi, index) => {
    const startTime = baseTime + 1000 * (delay + (chord ? 0 : index * 0.18));
    const bend = event.bend * (event.voice ? -1 : 1);
    duetNotes.push({
      id: nextId++, midi, color, voice: null, release: false,
      foreground: ["viewer", "recall", "preview"].includes(event.kind),
      startTime, endTime: startTime + duration * 1000, voiceIndex: event.voice,
      points: [{t: 0, bend: 0}, {t: 0.45, bend}, {t: 1, bend: bend * 0.25}],
    });
  });
  while (duetNotes.length > 64) stop(duetNotes.shift());
  const detail = event.label ? ` · ${event.label}` : "";
  $("duet-status").textContent = `${event.agent} · ${event.kind}${detail} · ${event.room || "Between rooms"}`;
}

window.stopDuet = () => {
  duetNotes.forEach(stop);
  duetNotes.length = 0;
};

window.startDuet = () => {
  if (lastMelody) {
    renderPhrase(lastMelody);
    return;
  }
  const opening = new Map(recentMusic.filter(event => ["room", "pulse"].includes(event.kind))
    .map(event => [event.voice, event]));
  opening.forEach(renderPhrase);
};

$("audition").addEventListener("click", async () => {
  if (!playing) {
    await toggle(false);
    if (!playing) return;
  }
  renderPhrase(lastMelody || {agent: "Audio check", voice: 0, kind: "preview",
    notes: [64, 67, 72], bend: 0.65});
});

window.drawDuet = now => {
  for (let i = duetNotes.length - 1; i >= 0; i--) {
    const note = duetNotes[i];
    const duration = note.endTime - note.startTime;
    const progress = (now - note.startTime) / duration;
    if (progress >= 1 && !note.release) {
      stop(note);
      note.release = true;
    }
    if (now - note.endTime > 7500) {
      duetNotes.splice(i, 1);
      continue;
    }
    if (playing && progress >= 0 && progress < 1) {
      const midi = pitch(note, progress);
      if (!note.voice) {
        start(note, midi, note.voiceIndex ? "glass" : "warm", note.voiceIndex ? 0.43 : -0.43,
          note.foreground ? 0.19 : 0.085);
      }
      for (const {node} of note.voice.osc) {
        node.frequency.setTargetAtTime(frequency(midi), audio.ac.currentTime, 0.018);
      }
    }
    ctx.strokeStyle = note.color;
    ctx.lineWidth = progress >= 0 && progress < 1 ? 3 : 1.5;
    ctx.beginPath();
    for (let step = 0; step <= 24; step++) {
      const t = step / 24;
      const age = now - (note.startTime + t * duration);
      const x = fromTime(0.83 - age / 10000);
      const y = fromMidi(pitch(note, t));
      if (step === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
};

async function pollDuet() {
  if (musicPolling) return;
  musicPolling = true;
  try {
    const response = await fetch("/music", {cache: "no-store"});
    if (!response.ok) throw new Error("offline");
    const events = await response.json();
    if (!events.length) return;
    lastMelody = events.findLast(event => ["viewer", "recall"].includes(event.kind)) || lastMelody;
    if (playing && musicCursor) {
      events.filter(event => event.id > musicCursor).slice(-8).forEach(renderPhrase);
    }
    recentMusic = events;
    musicCursor = events.at(-1).id;
    if (!playing) $("duet-status").textContent = "Connected. Start audio to hear the Lonks.";
  } catch {
    $("duet-status").textContent = "Duo connection offline.";
  } finally {
    musicPolling = false;
  }
}

pollDuet();
setInterval(pollDuet, 220);
