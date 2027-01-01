// The events of one run, in order. A saved run has them all; a live run gets more as they happen.

export class Feed {
  constructor(events = [], ended = true) {
    this.events = events;
    this.ended = ended;
    this.problem = null;             // why a live run stopped early
    this.waiting = [];
  }

  push(event) { this.events.push(event); this.wake(); }
  end(problem = null) { Object.assign(this, { ended: true, problem }); this.wake(); }
  wake() { this.waiting.splice(0).forEach(go => go()); }

  /** Every event of one step, waiting for the ones that haven't happened yet. */
  async *of(step, round = 1) {
    for (let i = 0; ; i++) {
      while (i >= this.events.length) {
        if (this.ended) return;
        await new Promise(go => this.waiting.push(go));
      }
      const event = this.events[i];
      if (event.step !== step || event.round !== round) continue;
      yield event;
      if (event.state === "done") return;
    }
  }

  /** What a step found, or null if the run ended without it. */
  async done(step, round = 1) {
    for await (const event of this.of(step, round)) if (event.state === "done") return event.data;
    return null;
  }

  /** Has this step got going, or, with a state, has it got that far? */
  has(step, round = 1, state = null) { return this.events.some(e => e.step === step && e.round === round && (!state || e.state === state)); }
}
